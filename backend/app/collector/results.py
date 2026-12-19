"""Check outcomes and their persistence, shared by real checks and the simulator."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Container, Device, Metric, MonitoredService, NetworkInterface
from app.models.enums import DeviceStatus, MetricName, ServiceStatus


@dataclass
class InterfaceReading:
    if_index: int
    name: str
    oper_status: str
    speed_mbps: float | None = None
    in_bps: float | None = None
    out_bps: float | None = None


@dataclass
class ContainerReading:
    container_id: str
    name: str
    image: str
    state: str
    status_text: str


@dataclass
class CheckOutcome:
    icmp_ok: bool
    metrics: dict[MetricName, float] = field(default_factory=dict)
    services: dict[str, bool] = field(default_factory=dict)
    interfaces: list[InterfaceReading] | None = None  # None = not collected this cycle
    containers: list[ContainerReading] | None = None
    check_status: dict[str, dict[str, Any]] = field(default_factory=dict)


def persist(
    session: Session, device: Device, outcome: CheckOutcome, now: datetime, failure_threshold: int
) -> None:
    """Store an outcome and update the device status (offline after N consecutive failures)."""
    metrics = dict(outcome.metrics)
    metrics[MetricName.ICMP_UP] = 1.0 if outcome.icmp_ok else 0.0
    session.add_all(
        Metric(device_id=device.id, data_source=device.data_source, name=name, value=value, collected_at=now)
        for name, value in metrics.items()
    )

    if outcome.icmp_ok:
        device.consecutive_failures = 0
        device.status = DeviceStatus.ONLINE
    else:
        device.consecutive_failures += 1
        if device.consecutive_failures >= failure_threshold:
            device.status = DeviceStatus.OFFLINE
    device.last_checked_at = now
    device.check_status = outcome.check_status

    if outcome.services:
        for service in session.scalars(select(MonitoredService).where(MonitoredService.device_id == device.id)):
            if service.name in outcome.services:
                service.status = ServiceStatus.UP if outcome.services[service.name] else ServiceStatus.DOWN
                service.last_checked_at = now

    if outcome.interfaces is not None:
        session.execute(delete(NetworkInterface).where(NetworkInterface.device_id == device.id))
        session.add_all(
            NetworkInterface(
                device_id=device.id, data_source=device.data_source, if_index=i.if_index, name=i.name,
                oper_status=i.oper_status, speed_mbps=i.speed_mbps, in_bps=i.in_bps, out_bps=i.out_bps,
                updated_at=now,
            )
            for i in outcome.interfaces
        )
    if outcome.containers is not None:
        session.execute(delete(Container).where(Container.device_id == device.id))
        session.add_all(
            Container(
                device_id=device.id, data_source=device.data_source, container_id=c.container_id,
                name=c.name, image=c.image, state=c.state, status_text=c.status_text, updated_at=now,
            )
            for c in outcome.containers
        )
