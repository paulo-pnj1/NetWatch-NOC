import asyncio
import logging
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.collector.checks import docker_api, icmp, snmp, ssh, tcp, zabbix
from app.collector.results import CheckOutcome, persist
from app.core.config import Settings
from app.db.session import get_engine
from app.models import Device, Metric, MonitoredService, Setting
from app.models.enums import CheckType, DataSource, MetricName
from app.services import simulator
from app.services.engine import NewAlert, evaluate_device
from app.services.events import publish
from app.services.notifications import notify_new_alerts

logger = logging.getLogger(__name__)
HEARTBEAT_KEY = "collector_last_cycle"


@dataclass(frozen=True)
class Target:
    """Plain data copied from a device so it can be used in a worker thread."""

    id: int
    ip: str
    checks: tuple[str, ...]
    config: dict
    services: tuple[tuple[str, int], ...]


@dataclass
class Context:
    settings: Settings
    tracker: snmp.RateTracker = field(default_factory=snmp.RateTracker)


def _pending(message: str) -> dict:
    return {"ok": False, "pending": True, "message": f"Pending configuration: {message}"}


def _failed(error: Exception) -> dict:
    return {"ok": False, "message": str(error)[:200]}


def check_device(target: Target, ctx: Context) -> CheckOutcome:
    """Run every configured real check for one device. Runs in a worker thread."""
    s = ctx.settings
    outcome = CheckOutcome(icmp_ok=False)
    try:
        ping = icmp.ping(target.ip, s.ping_count)
    except RuntimeError as error:
        outcome.check_status["icmp"] = _failed(error)
        return outcome
    outcome.icmp_ok = ping.reachable
    outcome.metrics[MetricName.PACKET_LOSS_PERCENT] = ping.loss_percent
    if ping.avg_ms is not None:
        outcome.metrics[MetricName.LATENCY_MS] = ping.avg_ms
    outcome.check_status["icmp"] = {"ok": ping.reachable, "message": f"{ping.received}/{ping.sent} replies"}
    if not ping.reachable:
        return outcome  # nothing else can work on a host that does not answer

    for name, port in target.services:
        outcome.services[name] = tcp.tcp_check(target.ip, port)

    cfg = target.config
    for check in target.checks:
        try:
            if check == CheckType.SNMP:
                if not s.snmp_community:
                    outcome.check_status["snmp"] = _pending("SNMP_COMMUNITY is not set")
                    continue
                reading = snmp.collect(target.ip, cfg.get("snmp_port", 161), s.snmp_community.get_secret_value(),
                                       ctx.tracker, target.id)
                outcome.interfaces = reading.interfaces
                _add_interface_metrics(outcome)
                if reading.uptime_seconds is not None:
                    outcome.metrics[MetricName.UPTIME_SECONDS] = reading.uptime_seconds
                outcome.check_status["snmp"] = {"ok": True, "message": f"{len(reading.interfaces)} interfaces"}
            elif check == CheckType.SSH:
                key_ok = bool(s.ssh_key_file) and _readable(s.ssh_key_file)
                if not key_ok:
                    outcome.check_status["ssh"] = _pending(f"SSH key not found at {s.ssh_key_file}")
                    continue
                reading = ssh.collect(
                    target.ip, cfg.get("ssh_port", 22), cfg.get("ssh_username", "netwatch"), s.ssh_key_file,
                    s.ssh_known_hosts, s.ssh_key_passphrase.get_secret_value() if s.ssh_key_passphrase else None,
                    ctx.tracker, target.id,
                )
                for metric, value in (
                    (MetricName.CPU_PERCENT, reading.cpu_percent), (MetricName.RAM_PERCENT, reading.ram_percent),
                    (MetricName.DISK_PERCENT, reading.disk_percent), (MetricName.UPTIME_SECONDS, reading.uptime_seconds),
                ):
                    if value is not None:
                        outcome.metrics[metric] = value
                if outcome.interfaces is None:  # SNMP data wins when both are configured
                    outcome.interfaces = reading.interfaces
                    _add_interface_metrics(outcome)
                outcome.check_status["ssh"] = {"ok": True, "message": "Metrics collected"}
            elif check == CheckType.DOCKER:
                url = cfg.get("docker_url")
                if not url:
                    outcome.check_status["docker"] = _pending("docker_url is not set for this device")
                    continue
                containers = docker_api.collect(url)
                outcome.containers = containers
                outcome.metrics[MetricName.CONTAINERS_TOTAL] = float(len(containers))
                outcome.metrics[MetricName.CONTAINERS_RUNNING] = float(sum(c.state == "running" for c in containers))
                outcome.check_status["docker"] = {"ok": True, "message": f"{len(containers)} containers"}
            elif check == CheckType.ZABBIX:
                if not (s.zabbix_url and s.zabbix_token):
                    outcome.check_status["zabbix"] = _pending("ZABBIX_URL and ZABBIX_TOKEN are not set")
                    continue
                values = zabbix.collect(s.zabbix_url, s.zabbix_token.get_secret_value(), target.ip, cfg.get("zabbix_disk_key"))
                outcome.metrics.update(values)
                outcome.check_status["zabbix"] = {"ok": bool(values), "message": f"{len(values)} values"}
        except (RuntimeError, ValueError) as error:
            outcome.check_status[str(check)] = _failed(error)
    return outcome


def _readable(path: str) -> bool:
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False


def _add_interface_metrics(outcome: CheckOutcome) -> None:
    rates_in = [i.in_bps for i in outcome.interfaces or [] if i.in_bps is not None]
    rates_out = [i.out_bps for i in outcome.interfaces or [] if i.out_bps is not None]
    if rates_in:
        outcome.metrics[MetricName.TRAFFIC_IN_BPS] = sum(rates_in)
    if rates_out:
        outcome.metrics[MetricName.TRAFFIC_OUT_BPS] = sum(rates_out)
    capacity = sum((i.speed_mbps or 0) * 1e6 for i in outcome.interfaces or [] if i.oper_status == "up")
    if capacity and (rates_in or rates_out):
        busiest = max(sum(rates_in), sum(rates_out))
        outcome.metrics[MetricName.BANDWIDTH_PERCENT] = min(100.0, busiest / capacity * 100)


def _targets(session: Session) -> tuple[list[int], dict[int, Target]]:
    devices = session.scalars(select(Device).where(Device.monitoring_enabled.is_(True)).order_by(Device.id)).all()
    services: dict[int, list[tuple[str, int]]] = {}
    for device_id, name, port in session.execute(select(MonitoredService.device_id, MonitoredService.name, MonitoredService.port)):
        services.setdefault(device_id, []).append((name, port))
    ids, real = [], {}
    for d in devices:
        ids.append(d.id)
        if d.data_source == DataSource.REAL:
            real[d.id] = Target(d.id, str(d.ip_address), tuple(d.checks), dict(d.check_config), tuple(services.get(d.id, [])))
    return ids, real


async def run_cycle(ctx: Context, pool: ThreadPoolExecutor, rng: random.Random | None = None) -> None:
    loop = asyncio.get_running_loop()
    with Session(get_engine()) as session:
        ids, targets = _targets(session)
    outcomes = await asyncio.gather(
        *(loop.run_in_executor(pool, check_device, t, ctx) for t in targets.values()), return_exceptions=True
    )
    results = dict(zip(targets, outcomes))

    new_alerts: list[NewAlert] = []
    now = datetime.now(timezone.utc)
    for device_id in ids:
        try:
            with Session(get_engine()) as session:
                device = session.get(Device, device_id)
                if device is None or not device.monitoring_enabled:
                    continue
                if device.data_source == DataSource.SIMULATED:
                    simulator.tick(session, device, now, rng)
                else:
                    outcome = results[device_id]
                    if isinstance(outcome, BaseException):
                        logger.error("Check crashed for device %s: %s", device_id, type(outcome).__name__)
                        continue
                    persist(session, device, outcome, now, ctx.settings.failure_threshold)
                session.flush()
                new_alerts += evaluate_device(session, device, now)
                publish(session, "devices")
                session.commit()
        except Exception:
            logger.exception("Cycle failed for device %s", device_id)
    with Session(get_engine()) as session:
        _heartbeat(session, time.time())
        session.commit()
    if new_alerts:
        await loop.run_in_executor(pool, notify_new_alerts, new_alerts)


def _heartbeat(session: Session, epoch: float) -> None:
    row = session.get(Setting, HEARTBEAT_KEY)
    if row is None:
        session.add(Setting(key=HEARTBEAT_KEY, value=epoch))
    else:
        row.value = epoch


def prune(retention_days: int) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    with Session(get_engine()) as session:
        deleted = session.execute(delete(Metric).where(Metric.collected_at < cutoff)).rowcount
        session.commit()
    return deleted
