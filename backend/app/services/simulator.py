"""Demonstration environment. Everything produced here is stored with data_source='simulated'."""

import random
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector.results import CheckOutcome, ContainerReading, InterfaceReading, persist
from app.models import Device, DeviceLink, MonitoredService
from app.models.enums import (
    DataSource,
    DeviceStatus,
    DeviceType,
    MetricName,
    ServiceStatus,
    SimulatedFault,
)

FAULT_DESCRIPTIONS = {
    SimulatedFault.DOWN: "Device stops answering (server unavailable)",
    SimulatedFault.CPU_HIGH: "CPU utilization rises above 90%",
    SimulatedFault.RAM_HIGH: "RAM utilization rises above 90%",
    SimulatedFault.DISK_HIGH: "Disk usage rises above 90%",
    SimulatedFault.HIGH_LATENCY: "Network latency rises above the threshold",
    SimulatedFault.PACKET_LOSS: "Packets are being lost",
    SimulatedFault.SERVICE_DOWN: "The first monitored service stops responding",
}


@dataclass(frozen=True)
class SimDevice:
    name: str
    ip: str
    type: DeviceType
    os: str
    location: str
    services: tuple[tuple[str, int], ...] = ()
    uplink: str | None = None


@dataclass
class Layout:
    devices: list[SimDevice] = field(default_factory=list)


DEMO = [
    SimDevice("edge-fw-01", "192.0.2.1", DeviceType.FIREWALL, "FortiOS (simulated)", "Luanda DC", (), None),
    SimDevice("core-rtr-01", "192.0.2.2", DeviceType.ROUTER, "Cisco IOS XE (simulated)", "Luanda DC", (), "edge-fw-01"),
    SimDevice("core-rtr-02", "192.0.2.3", DeviceType.ROUTER, "Cisco IOS XE (simulated)", "Luanda DC", (), "edge-fw-01"),
    SimDevice("dist-sw-01", "192.0.2.10", DeviceType.SWITCH, "Cisco NX-OS (simulated)", "Luanda DC", (), "core-rtr-01"),
    SimDevice("dist-sw-02", "192.0.2.11", DeviceType.SWITCH, "Cisco NX-OS (simulated)", "Luanda DC", (), "core-rtr-02"),
    SimDevice("access-sw-01", "192.0.2.12", DeviceType.SWITCH, "Aruba OS (simulated)", "Office floor 1", (), "dist-sw-01"),
    SimDevice("web-srv-01", "192.0.2.20", DeviceType.LINUX_SERVER, "Ubuntu 24.04 (simulated)", "Luanda DC",
              (("nginx", 443), ("ssh", 22)), "dist-sw-01"),
    SimDevice("db-srv-01", "192.0.2.21", DeviceType.LINUX_SERVER, "Debian 12 (simulated)", "Luanda DC",
              (("postgresql", 5432), ("ssh", 22)), "dist-sw-01"),
    SimDevice("docker-01", "192.0.2.22", DeviceType.DOCKER_HOST, "Ubuntu 24.04 (simulated)", "Luanda DC",
              (("docker-api", 2375),), "dist-sw-02"),
    SimDevice("ad-srv-01", "192.0.2.30", DeviceType.WINDOWS_SERVER, "Windows Server 2022 (simulated)", "Luanda DC",
              (("ldap", 389), ("dns", 53)), "dist-sw-02"),
    SimDevice("file-srv-01", "192.0.2.31", DeviceType.WINDOWS_SERVER, "Windows Server 2022 (simulated)", "Luanda DC",
              (("smb", 445),), "dist-sw-02"),
    SimDevice("ws-office-01", "192.0.2.50", DeviceType.WORKSTATION, "Windows 11 (simulated)", "Office floor 1", (), "access-sw-01"),
    SimDevice("ws-office-02", "192.0.2.51", DeviceType.WORKSTATION, "Windows 11 (simulated)", "Office floor 1", (), "access-sw-01"),
    SimDevice("ws-noc-01", "192.0.2.52", DeviceType.WORKSTATION, "Ubuntu 24.04 (simulated)", "NOC", (), "access-sw-01"),
]


def seed(session: Session) -> dict[str, int]:
    """Create the demo environment. Safe to run again: existing items are kept."""
    existing = {d.name: d for d in session.scalars(select(Device).where(Device.data_source == DataSource.SIMULATED))}
    created = {"devices": 0, "services": 0, "links": 0}
    for sim in DEMO:
        if sim.name not in existing:
            device = Device(
                name=sim.name, ip_address=sim.ip, device_type=sim.type, operating_system=sim.os,
                location=sim.location, data_source=DataSource.SIMULATED,
            )
            session.add(device)
            existing[sim.name] = device
            created["devices"] += 1
    session.flush()
    for sim in DEMO:
        device = existing[sim.name]
        have = set(session.scalars(select(MonitoredService.name).where(MonitoredService.device_id == device.id)))
        for service, port in sim.services:
            if service not in have:
                session.add(MonitoredService(device_id=device.id, data_source=DataSource.SIMULATED, name=service, port=port))
                created["services"] += 1
        if sim.uplink:
            a, b = sorted((device.id, existing[sim.uplink].id))
            if session.scalar(select(DeviceLink.id).where(DeviceLink.a_device_id == a, DeviceLink.b_device_id == b)) is None:
                session.add(DeviceLink(a_device_id=a, b_device_id=b, data_source=DataSource.SIMULATED, label="uplink"))
                created["links"] += 1
    session.flush()
    moment = datetime.now(timezone.utc)
    for sim in DEMO:  # give new devices a first measurement so the demo does not start empty
        device = existing[sim.name]
        if device.last_checked_at is None:
            tick(session, device, moment)
    session.flush()
    return created


def _profile(device: Device) -> dict[str, float]:
    """Stable per-device baseline derived from the device id."""
    rng = random.Random(device.id)
    server = device.device_type in (DeviceType.LINUX_SERVER, DeviceType.WINDOWS_SERVER, DeviceType.DOCKER_HOST)
    return {
        "cpu": rng.uniform(15, 45) if server else rng.uniform(5, 25),
        "ram": rng.uniform(35, 65) if server else rng.uniform(20, 45),
        "disk": rng.uniform(30, 70),
        "latency": rng.uniform(0.8, 6),
        "traffic": rng.uniform(20e6, 300e6) if device.device_type in (
            DeviceType.ROUTER, DeviceType.SWITCH, DeviceType.FIREWALL) else rng.uniform(1e6, 40e6),
    }


def _interfaces(device: Device, rng: random.Random, base_traffic: float, up: bool) -> list[InterfaceReading]:
    if device.device_type in (DeviceType.ROUTER, DeviceType.SWITCH, DeviceType.FIREWALL):
        names = ["GigabitEthernet0/0", "GigabitEthernet0/1", "GigabitEthernet0/2"]
    else:
        names = ["eth0"]
    readings = []
    for index, name in enumerate(names, start=1):
        share = base_traffic / len(names) * rng.uniform(0.6, 1.4)
        readings.append(InterfaceReading(
            index, name, "up" if up else "down", 1000.0,
            share if up else 0.0, share * rng.uniform(0.4, 0.9) if up else 0.0,
        ))
    return readings


def tick(session: Session, device: Device, now: datetime, rng: random.Random | None = None) -> None:
    """Generate one cycle of simulated measurements for a device."""
    rng = rng or random.Random()
    base = _profile(device)
    fault = device.simulated_fault
    services = list(session.scalars(
        select(MonitoredService).where(MonitoredService.device_id == device.id).order_by(MonitoredService.id)
    ))

    if fault == SimulatedFault.DOWN:
        persist(session, device, CheckOutcome(icmp_ok=False, interfaces=[]), now, failure_threshold=1)
        device.status = DeviceStatus.OFFLINE
        for service in services:
            service.status = ServiceStatus.UNKNOWN
        return

    cpu = rng.uniform(94, 99) if fault == SimulatedFault.CPU_HIGH else base["cpu"] + rng.uniform(-6, 6)
    ram = rng.uniform(92, 98) if fault == SimulatedFault.RAM_HIGH else base["ram"] + rng.uniform(-3, 3)
    disk = rng.uniform(92, 97) if fault == SimulatedFault.DISK_HIGH else base["disk"] + rng.uniform(-0.2, 0.2)
    latency = rng.uniform(250, 420) if fault == SimulatedFault.HIGH_LATENCY else base["latency"] + rng.uniform(-0.4, 1.5)
    loss = rng.uniform(20, 40) if fault == SimulatedFault.PACKET_LOSS else 0.0
    traffic_in = max(0.0, base["traffic"] * rng.uniform(0.7, 1.3))
    traffic_out = traffic_in * rng.uniform(0.4, 0.9)
    clamp = lambda v: max(0.0, min(100.0, v))  # noqa: E731

    metrics = {
        MetricName.CPU_PERCENT: clamp(cpu),
        MetricName.RAM_PERCENT: clamp(ram),
        MetricName.DISK_PERCENT: clamp(disk),
        MetricName.LATENCY_MS: max(0.1, latency),
        MetricName.PACKET_LOSS_PERCENT: loss,
        MetricName.TRAFFIC_IN_BPS: traffic_in,
        MetricName.TRAFFIC_OUT_BPS: traffic_out,
        MetricName.BANDWIDTH_PERCENT: clamp((traffic_in + traffic_out) / 1e9 * 100),
        MetricName.UPTIME_SECONDS: (now - device.created_at).total_seconds() + 86400 * 21,
    }
    containers = None
    if device.device_type == DeviceType.DOCKER_HOST:
        names = [("grafana", "grafana/grafana:11"), ("prometheus", "prom/prometheus:v2"),
                 ("redis", "redis:7-alpine"), ("worker", "internal/worker:1.4")]
        containers = [ContainerReading(f"sim{i:08d}", n, img, "running", "Up 3 days") for i, (n, img) in enumerate(names)]
        metrics[MetricName.CONTAINERS_RUNNING] = float(len(containers))
        metrics[MetricName.CONTAINERS_TOTAL] = float(len(containers))

    service_state = {s.name: True for s in services}
    if fault == SimulatedFault.SERVICE_DOWN and services:
        service_state[services[0].name] = False

    persist(
        session, device,
        CheckOutcome(
            icmp_ok=True, metrics=metrics, services=service_state,
            interfaces=_interfaces(device, rng, traffic_in, True), containers=containers,
            check_status={"simulation": {"ok": True, "message": "Simulated measurements"}},
        ),
        now, failure_threshold=1,
    )
