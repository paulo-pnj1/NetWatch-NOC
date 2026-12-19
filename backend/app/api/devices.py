from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import case, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import AdminDep, SessionDep, UserDep, now
from app.models import Container, Device, Incident, Metric, MonitoredService, NetworkInterface
from app.models.enums import (
    SEVERITY_ORDER, DataSource, DeviceStatus, DeviceType, IncidentStatus, MetricName,
)
from app.schemas.device import (
    ContainerRead, DeviceCreate, DevicePage, DeviceRead, DeviceUpdate, InterfaceRead, ServiceCreate, ServiceRead,
)
from app.services import audit
from app.services.events import publish

router = APIRouter(prefix="/devices", tags=["devices"])

LATEST = {
    MetricName.CPU_PERCENT: "cpu_percent", MetricName.RAM_PERCENT: "ram_percent",
    MetricName.DISK_PERCENT: "disk_percent", MetricName.LATENCY_MS: "latency_ms",
    MetricName.PACKET_LOSS_PERCENT: "packet_loss_percent", MetricName.UPTIME_SECONDS: "uptime_seconds",
}
FRESH = timedelta(minutes=5)
DUPLICATE = "A device with this name or IP address already exists for this data source"


def find_device(session: Session, device_id: int) -> Device:
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    return device


def worst_severities(session: Session, device_ids: list[int]) -> dict[int, str]:
    rank = case(*[(Incident.severity == s, i) for i, s in enumerate(SEVERITY_ORDER)], else_=99)
    rows = session.execute(
        select(Incident.device_id, Incident.severity)
        .where(Incident.device_id.in_(device_ids), Incident.status != IncidentStatus.RESOLVED)
        .distinct(Incident.device_id)
        .order_by(Incident.device_id, rank)
    )
    return {device_id: severity for device_id, severity in rows}


def to_read(session: Session, devices: list[Device]) -> list[DeviceRead]:
    """Attach the latest measurements and the worst open incident to each device."""
    ids = [d.id for d in devices]
    latest = session.execute(
        select(Metric.device_id, Metric.name, Metric.value)
        .where(Metric.device_id.in_(ids), Metric.name.in_(list(LATEST)), Metric.collected_at >= now() - FRESH)
        .distinct(Metric.device_id, Metric.name)
        .order_by(Metric.device_id, Metric.name, Metric.collected_at.desc())
    )
    values: dict[int, dict] = {}
    for device_id, name, value in latest:
        values.setdefault(device_id, {})[LATEST[name]] = value
    severities = worst_severities(session, ids)
    return [
        DeviceRead.model_validate(d).model_copy(
            update={**values.get(d.id, {}), "worst_severity": severities.get(d.id)}
        )
        for d in devices
    ]


def commit_or_conflict(session: Session, detail: str, commit: bool = True) -> None:
    """Flush (and by default commit); unique and foreign key violations become 409 responses."""
    try:
        session.commit() if commit else session.flush()
    except IntegrityError as error:
        session.rollback()
        if getattr(error.orig, "sqlstate", None) not in ("23505", "23503"):  # unique / foreign key
            raise
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from error


@router.get("", response_model=DevicePage)
def list_devices(
    _: UserDep,
    session: SessionDep,
    data_source: DataSource | None = None,
    device_type: DeviceType | None = None,
    device_status: Annotated[DeviceStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DevicePage:
    filters = [
        column == value
        for column, value in (
            (Device.data_source, data_source), (Device.device_type, device_type), (Device.status, device_status),
        )
        if value is not None
    ]
    total = session.scalar(select(func.count()).select_from(Device).where(*filters))
    devices = session.scalars(
        select(Device).where(*filters).order_by(Device.name, Device.id).limit(limit).offset(offset)
    ).all()
    return DevicePage(total=total or 0, items=to_read(session, list(devices)))


@router.post("", response_model=DeviceRead, status_code=status.HTTP_201_CREATED)
def create_device(payload: DeviceCreate, request: Request, admin: AdminDep, session: SessionDep) -> DeviceRead:
    values = payload.model_dump(exclude={"check_config", "ip_address", "checks"})
    values.update(
        ip_address=str(payload.ip_address),
        checks=[c.value for c in payload.checks],
        check_config=payload.check_config.model_dump(exclude_none=True),
    )
    device = Device(**values)
    session.add(device)
    commit_or_conflict(session, DUPLICATE, commit=False)
    audit.record(session, "device.create", admin, request, "device", device.id,
                 {"name": device.name, "data_source": device.data_source.value})
    publish(session, "devices")
    session.commit()
    session.refresh(device)
    return to_read(session, [device])[0]


@router.get("/{device_id}", response_model=DeviceRead)
def get_device(device_id: int, _: UserDep, session: SessionDep) -> DeviceRead:
    return to_read(session, [find_device(session, device_id)])[0]


@router.patch("/{device_id}", response_model=DeviceRead)
def update_device(
    device_id: int, payload: DeviceUpdate, request: Request, admin: AdminDep, session: SessionDep
) -> DeviceRead:
    device = find_device(session, device_id)
    changes = payload.model_dump(exclude_unset=True, exclude={"check_config", "ip_address", "checks"})
    if payload.ip_address is not None:
        changes["ip_address"] = str(payload.ip_address)
    if payload.checks is not None:
        changes["checks"] = [c.value for c in payload.checks]
    if payload.check_config is not None:
        changes["check_config"] = payload.check_config.model_dump(exclude_none=True)
    if device.data_source == DataSource.SIMULATED and (changes.get("checks") or changes.get("check_config")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Simulated devices cannot have real checks")
    for field, value in changes.items():
        setattr(device, field, value)
    commit_or_conflict(session, DUPLICATE, commit=False)
    audit.record(session, "device.update", admin, request, "device", device.id, {"fields": sorted(changes)})
    publish(session, "devices")
    session.commit()
    session.refresh(device)
    return to_read(session, [device])[0]


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(device_id: int, request: Request, admin: AdminDep, session: SessionDep) -> Response:
    device = find_device(session, device_id)
    name = device.name
    session.delete(device)
    commit_or_conflict(session, "Device has incident or alert history; disable monitoring instead", commit=False)
    audit.record(session, "device.delete", admin, request, "device", device_id, {"name": name})
    publish(session, "devices")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- monitored services -------------------------------------------------------------------------


@router.get("/{device_id}/services", response_model=list[ServiceRead])
def list_services(device_id: int, _: UserDep, session: SessionDep) -> list[MonitoredService]:
    find_device(session, device_id)
    return list(session.scalars(select(MonitoredService).where(MonitoredService.device_id == device_id).order_by(MonitoredService.name)))


@router.post("/{device_id}/services", response_model=ServiceRead, status_code=status.HTTP_201_CREATED)
def add_service(device_id: int, payload: ServiceCreate, request: Request, admin: AdminDep, session: SessionDep) -> MonitoredService:
    device = find_device(session, device_id)
    service = MonitoredService(device_id=device.id, data_source=device.data_source, name=payload.name, port=payload.port)
    session.add(service)
    commit_or_conflict(session, "This device already monitors a service with that name", commit=False)
    audit.record(session, "service.create", admin, request, "device", device.id, {"name": payload.name, "port": payload.port})
    session.commit()
    session.refresh(service)
    return service


@router.delete("/{device_id}/services/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_service(device_id: int, service_id: int, request: Request, admin: AdminDep, session: SessionDep) -> Response:
    service = session.get(MonitoredService, service_id)
    if service is None or service.device_id != device_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    session.delete(service)
    audit.record(session, "service.delete", admin, request, "device", device_id, {"name": service.name})
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- collected details --------------------------------------------------------------------------


@router.get("/{device_id}/interfaces", response_model=list[InterfaceRead])
def list_interfaces(device_id: int, _: UserDep, session: SessionDep) -> list[NetworkInterface]:
    find_device(session, device_id)
    return list(session.scalars(select(NetworkInterface).where(NetworkInterface.device_id == device_id).order_by(NetworkInterface.if_index)))


@router.get("/{device_id}/containers", response_model=list[ContainerRead])
def list_containers(device_id: int, _: UserDep, session: SessionDep) -> list[Container]:
    find_device(session, device_id)
    return list(session.scalars(select(Container).where(Container.device_id == device_id).order_by(Container.name)))


@router.get("/{device_id}/metrics")
def device_metrics(
    device_id: int, _: UserDep, session: SessionDep, name: MetricName,
    hours: Annotated[int, Query(ge=1, le=168)] = 1,
) -> list[dict]:
    find_device(session, device_id)
    bucket = max(15, hours * 3600 // 120)
    rows = session.execute(text(
        "SELECT date_bin(make_interval(secs => :bucket), collected_at, TIMESTAMPTZ '2000-01-01') AS ts, "
        "avg(value) AS avg, max(value) AS max FROM metrics "
        "WHERE device_id = :id AND name = :name AND collected_at >= now() - make_interval(hours => :hours) "
        "GROUP BY 1 ORDER BY 1"
    ), {"bucket": bucket, "id": device_id, "name": name.value, "hours": hours})
    return [{"t": r.ts.isoformat(), "avg": r.avg, "max": r.max} for r in rows]
