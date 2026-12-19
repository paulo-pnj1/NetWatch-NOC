"""Incident engine: turns measurements into incidents and alerts.

`evaluate` is a pure function (easy to test). `reconcile` opens incidents for new
conditions and resolves incidents whose condition has cleared.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Alert, Device, Incident, Metric, MonitoredService
from app.models.enums import (
    AlertStatus,
    DeviceStatus,
    IncidentStatus,
    MetricName,
    ServiceStatus,
    Severity,
)
from app.services.events import publish
from app.services.thresholds import Thresholds, load_thresholds

FRESH_SECONDS = 180  # measurements older than this are ignored by the rules
BASE_RULES = {"device_down", "cpu_high", "ram_high", "disk_high", "latency_high", "packet_loss_high"}


@dataclass(frozen=True)
class Condition:
    rule: str
    severity: Severity
    title: str
    description: str


@dataclass
class DeviceState:
    name: str
    status: DeviceStatus
    metrics: dict[MetricName, float] = field(default_factory=dict)
    services: dict[str, ServiceStatus] = field(default_factory=dict)


@dataclass(frozen=True)
class NewAlert:
    """What a notification needs, copied out of the ORM so it can outlive the session."""

    alert_id: int
    incident_id: int
    device_name: str
    data_source: str
    severity: str
    title: str
    description: str


def evaluate(state: DeviceState, limits: Thresholds) -> tuple[dict[str, Condition], set[str]]:
    """Return (active conditions, rules this evaluation is authoritative for)."""
    if state.status == DeviceStatus.OFFLINE:
        condition = Condition(
            "device_down", Severity.CRITICAL, f"{state.name} is unreachable",
            f"{state.name} stopped answering ICMP checks.",
        )
        # Other rules are not evaluated: their measurements are stale while the device is down.
        return {"device_down": condition}, {"device_down"}

    found: dict[str, Condition] = {}
    scope = set(BASE_RULES) | {f"service_down:{name}"[:50] for name in state.services}
    m = state.metrics

    def over(metric: MetricName, limit: float, rule: str, label: str, unit: str, critical_at: float) -> None:
        value = m.get(metric)
        if value is not None and value > limit:
            severity = Severity.CRITICAL if value >= critical_at else Severity.HIGH
            found[rule] = Condition(
                rule, severity, f"{label} on {state.name}",
                f"{label} is {value:.1f}{unit}, above the threshold of {limit:g}{unit}.",
            )

    over(MetricName.CPU_PERCENT, limits.cpu_percent, "cpu_high", "High CPU utilization", "%", 97)
    over(MetricName.RAM_PERCENT, limits.ram_percent, "ram_high", "High RAM utilization", "%", 97)
    over(MetricName.DISK_PERCENT, limits.disk_percent, "disk_high", "High disk usage", "%", 97)
    latency = m.get(MetricName.LATENCY_MS)
    if latency is not None and latency > limits.latency_ms:
        found["latency_high"] = Condition(
            "latency_high", Severity.MEDIUM, f"High latency to {state.name}",
            f"Round-trip latency is {latency:.0f} ms, above the threshold of {limits.latency_ms:g} ms.",
        )
    loss = m.get(MetricName.PACKET_LOSS_PERCENT)
    if loss is not None and loss > limits.packet_loss_percent:
        found["packet_loss_high"] = Condition(
            "packet_loss_high", Severity.CRITICAL if loss >= 50 else Severity.HIGH,
            f"Packet loss to {state.name}",
            f"Packet loss is {loss:.0f}%, above the threshold of {limits.packet_loss_percent:g}%.",
        )
    for name, service_status in state.services.items():
        if service_status == ServiceStatus.DOWN:
            rule = f"service_down:{name}"[:50]
            found[rule] = Condition(
                rule, Severity.HIGH, f"Service {name} not responding on {state.name}",
                f"The monitored service '{name}' on {state.name} is not answering.",
            )
    return found, scope


def load_state(session: Session, device: Device, now: datetime) -> DeviceState:
    cutoff = now - timedelta(seconds=FRESH_SECONDS)
    rows = session.execute(
        select(Metric.name, Metric.value)
        .where(Metric.device_id == device.id, Metric.collected_at >= cutoff)
        .distinct(Metric.name)
        .order_by(Metric.name, Metric.collected_at.desc())
    )
    services = session.execute(
        select(MonitoredService.name, MonitoredService.status).where(
            MonitoredService.device_id == device.id
        )
    )
    return DeviceState(
        name=device.name,
        status=device.status,
        metrics={name: value for name, value in rows},
        services={name: status for name, status in services},
    )


def reconcile(
    session: Session,
    device: Device,
    conditions: dict[str, Condition],
    scope: set[str],
    now: datetime | None = None,
) -> list[NewAlert]:
    now = now or datetime.now(timezone.utc)
    open_incidents = {
        i.rule: i
        for i in session.scalars(
            select(Incident).where(
                Incident.device_id == device.id,
                Incident.rule.is_not(None),
                Incident.status != IncidentStatus.RESOLVED,
            )
        )
    }
    created: list[NewAlert] = []
    changed = False

    for rule, condition in conditions.items():
        if rule in open_incidents:
            continue
        try:
            with session.begin_nested():  # a concurrent writer may open the same incident first
                incident = Incident(
                    device_id=device.id, data_source=device.data_source, rule=rule,
                    title=condition.title, description=condition.description,
                    severity=condition.severity, opened_at=now,
                )
                session.add(incident)
                session.flush()
                alert = Alert(
                    device_id=device.id, data_source=device.data_source, incident_id=incident.id,
                    message=condition.title, severity=condition.severity,
                )
                session.add(alert)
                session.flush()
        except IntegrityError:
            continue
        created.append(NewAlert(
            alert.id, incident.id, device.name, device.data_source.value,
            condition.severity.value, condition.title, condition.description,
        ))
        changed = True

    for rule, incident in open_incidents.items():
        if rule in scope and rule not in conditions:
            resolve_incident(session, incident, "Resolved automatically: the condition cleared.", None, now)
            changed = True

    if changed:
        publish(session, "incidents")
    return created


def resolve_incident(session: Session, incident: Incident, notes: str, user_id: int | None, now: datetime) -> None:
    incident.status = IncidentStatus.RESOLVED
    incident.resolved_at = now
    incident.resolved_by_id = user_id
    incident.resolution_notes = notes
    for alert in session.scalars(
        select(Alert).where(Alert.incident_id == incident.id, Alert.status != AlertStatus.RESOLVED)
    ):
        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = now
        alert.resolved_by_id = user_id


def evaluate_device(session: Session, device: Device, now: datetime | None = None) -> list[NewAlert]:
    """Evaluate one device against the current thresholds and update its incidents."""
    now = now or datetime.now(timezone.utc)
    if not device.monitoring_enabled:
        return []
    conditions, scope = evaluate(load_state(session, device, now), load_thresholds(session))
    return reconcile(session, device, conditions, scope, now)
