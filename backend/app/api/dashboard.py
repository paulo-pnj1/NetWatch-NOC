from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminDep, SessionDep, UserDep
from app.api.devices import worst_severities
from app.models import Alert, Device, DeviceLink, Incident
from app.models.enums import (
    AlertStatus, DataSource, DeviceStatus, IncidentStatus, MetricName, Severity,
)
from app.services import audit
from app.services.events import publish

router = APIRouter(tags=["dashboard and topology"])


@router.get("/dashboard/summary")
def summary(_: UserDep, session: SessionDep, data_source: DataSource | None = None) -> dict:
    ds = data_source.value if data_source else None
    by_status = dict(session.execute(
        select(Device.status, func.count()).where(*([Device.data_source == data_source] if data_source else []))
        .where(Device.monitoring_enabled.is_(True)).group_by(Device.status)
    ).all())
    disabled = session.scalar(
        select(func.count()).select_from(Device).where(Device.monitoring_enabled.is_(False), *([Device.data_source == data_source] if data_source else []))
    )
    by_source = dict(session.execute(select(Device.data_source, func.count()).group_by(Device.data_source)).all())
    inc_filter = [Incident.status != IncidentStatus.RESOLVED, *([Incident.data_source == data_source] if data_source else [])]
    by_severity = dict(session.execute(select(Incident.severity, func.count()).where(*inc_filter).group_by(Incident.severity)).all())
    critical_alerts = session.scalar(
        select(func.count()).select_from(Alert).where(
            Alert.severity == Severity.CRITICAL, Alert.status != AlertStatus.RESOLVED,
            *([Alert.data_source == data_source] if data_source else []),
        )
    )
    availability = session.scalar(text(
        "SELECT avg(m.value) * 100 FROM metrics m JOIN devices d ON d.id = m.device_id "
        "WHERE m.name = 'icmp_up' AND m.collected_at >= now() - interval '24 hours' "
        "AND d.monitoring_enabled AND (CAST(:ds AS text) IS NULL OR d.data_source = :ds)"
    ), {"ds": ds})
    online, offline, unknown = (by_status.get(s, 0) for s in (DeviceStatus.ONLINE, DeviceStatus.OFFLINE, DeviceStatus.UNKNOWN))
    return {
        "total_devices": online + offline + unknown + (disabled or 0),
        "online": online, "offline": offline, "unknown": unknown, "monitoring_disabled": disabled or 0,
        "active_incidents": sum(by_severity.values()),
        "incidents_by_severity": {s.value: by_severity.get(s, 0) for s in Severity},
        "critical_alerts": critical_alerts or 0,
        "availability_24h_percent": round(availability, 2) if availability is not None else None,
        "devices_by_data_source": {k.value: v for k, v in by_source.items()},
    }


@router.get("/dashboard/timeseries")
def timeseries(
    _: UserDep, session: SessionDep, name: MetricName,
    hours: Annotated[int, Query(ge=1, le=168)] = 1,
    data_source: DataSource | None = None,
) -> list[dict]:
    """Per-device averages per time bucket, then combined across devices (avg, max and sum)."""
    bucket = max(15, hours * 3600 // 120)
    rows = session.execute(text(
        "WITH per_device AS ("
        " SELECT m.device_id, date_bin(make_interval(secs => :bucket), m.collected_at, TIMESTAMPTZ '2000-01-01') AS ts,"
        "  avg(m.value) AS v FROM metrics m JOIN devices d ON d.id = m.device_id"
        " WHERE m.name = :name AND m.collected_at >= now() - make_interval(hours => :hours)"
        "  AND d.monitoring_enabled AND (CAST(:ds AS text) IS NULL OR d.data_source = :ds)"
        " GROUP BY 1, 2)"
        " SELECT ts, avg(v) AS avg, max(v) AS max, sum(v) AS sum FROM per_device GROUP BY ts ORDER BY ts"
    ), {"bucket": bucket, "name": name.value, "hours": hours, "ds": data_source.value if data_source else None})
    return [{"t": r.ts.isoformat(), "avg": r.avg, "max": r.max, "sum": r.sum} for r in rows]


# --- topology ---------------------------------------------------------------------------------


class LinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    a_device_id: int
    b_device_id: int
    label: str | None = None


@router.get("/topology")
def topology(_: UserDep, session: SessionDep, data_source: DataSource | None = None) -> dict:
    filters = [Device.data_source == data_source] if data_source else []
    devices = session.scalars(select(Device).where(*filters).order_by(Device.name)).all()
    severities = worst_severities(session, [d.id for d in devices])
    links = session.scalars(select(DeviceLink).where(*([DeviceLink.data_source == data_source] if data_source else []))).all()
    return {
        "nodes": [
            {"id": d.id, "name": d.name, "ip_address": str(d.ip_address), "device_type": d.device_type.value,
             "status": d.status.value, "data_source": d.data_source.value, "monitoring_enabled": d.monitoring_enabled,
             "worst_severity": severities[d.id].value if d.id in severities else None}
            for d in devices
        ],
        "links": [{"id": l.id, "a": l.a_device_id, "b": l.b_device_id, "label": l.label} for l in links],
    }


@router.post("/topology/links", status_code=status.HTTP_201_CREATED)
def create_link(payload: LinkCreate, request: Request, admin: AdminDep, session: SessionDep) -> dict:
    if payload.a_device_id == payload.b_device_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A device cannot be linked to itself")
    a, b = session.get(Device, payload.a_device_id), session.get(Device, payload.b_device_id)
    if a is None or b is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    if a.data_source != b.data_source:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Real and simulated devices cannot be linked")
    first, second = sorted((a.id, b.id))
    link = DeviceLink(a_device_id=first, b_device_id=second, data_source=a.data_source, label=payload.label)
    session.add(link)
    try:
        session.flush()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "These devices are already linked") from error
    audit.record(session, "link.create", admin, request, "link", link.id, {"a": first, "b": second})
    publish(session, "topology")
    session.commit()
    return {"id": link.id, "a": first, "b": second, "label": link.label}


@router.delete("/topology/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_link(link_id: int, request: Request, admin: AdminDep, session: SessionDep) -> Response:
    link = session.get(DeviceLink, link_id)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    session.delete(link)
    audit.record(session, "link.delete", admin, request, "link", link_id)
    publish(session, "topology")
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
