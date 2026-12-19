from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.api.deps import SessionDep, UserDep, now
from app.models import Alert, Device, Incident, User
from app.models.enums import AlertStatus, DataSource, IncidentStatus, Severity
from app.services import audit
from app.services.engine import NewAlert, resolve_incident
from app.services.events import publish
from app.services.notifications import notify_new_alerts

router = APIRouter(tags=["incidents and alerts"])
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)]


class IncidentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: int
    title: Title
    description: Notes
    severity: Severity


class IncidentResolve(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resolution_notes: Notes


class IncidentRead(BaseModel):
    id: int
    device_id: int
    device_name: str
    data_source: DataSource
    rule: str | None
    title: str
    description: str
    severity: Severity
    status: IncidentStatus
    resolution_notes: str | None
    opened_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None
    resolved_by: str | None


class IncidentPage(BaseModel):
    total: int
    items: list[IncidentRead]


class AlertRead(BaseModel):
    id: int
    device_id: int
    device_name: str
    data_source: DataSource
    incident_id: int | None
    message: str
    severity: Severity
    status: AlertStatus
    created_at: datetime
    acknowledged_at: datetime | None
    acknowledged_by: str | None
    resolved_at: datetime | None
    resolved_by: str | None


class AlertPage(BaseModel):
    total: int
    items: list[AlertRead]


def _incident_query():
    ack, res = aliased(User), aliased(User)
    query = (
        select(Incident, Device.name, ack.username, res.username)
        .join(Device, Device.id == Incident.device_id)
        .outerjoin(ack, ack.id == Incident.acknowledged_by_id)
        .outerjoin(res, res.id == Incident.resolved_by_id)
    )
    return query


def _to_incident(row) -> IncidentRead:
    i, device_name, ack, res = row
    return IncidentRead(
        id=i.id, device_id=i.device_id, device_name=device_name, data_source=i.data_source, rule=i.rule,
        title=i.title, description=i.description, severity=i.severity, status=i.status,
        resolution_notes=i.resolution_notes, opened_at=i.opened_at, acknowledged_at=i.acknowledged_at,
        acknowledged_by=ack, resolved_at=i.resolved_at, resolved_by=res,
    )


def _alert_query():
    ack, res = aliased(User), aliased(User)
    return (
        select(Alert, Device.name, ack.username, res.username)
        .join(Device, Device.id == Alert.device_id)
        .outerjoin(ack, ack.id == Alert.acknowledged_by_id)
        .outerjoin(res, res.id == Alert.resolved_by_id)
    )


def _to_alert(row) -> AlertRead:
    a, device_name, ack, res = row
    return AlertRead(
        id=a.id, device_id=a.device_id, device_name=device_name, data_source=a.data_source,
        incident_id=a.incident_id, message=a.message, severity=a.severity, status=a.status,
        created_at=a.created_at, acknowledged_at=a.acknowledged_at, acknowledged_by=ack,
        resolved_at=a.resolved_at, resolved_by=res,
    )


def _get_incident(session: Session, incident_id: int) -> Incident:
    incident = session.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
    return incident


def _reload(session: Session, incident_id: int) -> IncidentRead:
    return _to_incident(session.execute(_incident_query().where(Incident.id == incident_id)).one())


@router.get("/incidents", response_model=IncidentPage)
def list_incidents(
    _: UserDep, session: SessionDep,
    incident_status: Annotated[list[IncidentStatus] | None, Query(alias="status")] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    data_source: DataSource | None = None,
    device_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IncidentPage:
    filters = []
    if incident_status:
        filters.append(Incident.status.in_(incident_status))
    if severity:
        filters.append(Incident.severity.in_(severity))
    if data_source:
        filters.append(Incident.data_source == data_source)
    if device_id:
        filters.append(Incident.device_id == device_id)
    total = session.scalar(select(func.count()).select_from(Incident).where(*filters))
    rows = session.execute(
        _incident_query().where(*filters).order_by(Incident.opened_at.desc(), Incident.id.desc()).limit(limit).offset(offset)
    ).all()
    return IncidentPage(total=total or 0, items=[_to_incident(r) for r in rows])


@router.get("/incidents/{incident_id}", response_model=IncidentRead)
def get_incident(incident_id: int, _: UserDep, session: SessionDep) -> IncidentRead:
    _get_incident(session, incident_id)
    return _reload(session, incident_id)


@router.post("/incidents", response_model=IncidentRead, status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreate, request: Request, user: UserDep, session: SessionDep, background: BackgroundTasks
) -> IncidentRead:
    device = session.get(Device, payload.device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    incident = Incident(
        device_id=device.id, data_source=device.data_source, title=payload.title,
        description=payload.description, severity=payload.severity,
    )
    session.add(incident)
    session.flush()
    alert = Alert(device_id=device.id, data_source=device.data_source, incident_id=incident.id,
                  message=payload.title, severity=payload.severity)
    session.add(alert)
    session.flush()
    audit.record(session, "incident.create", user, request, "incident", incident.id, {"manual": True})
    publish(session, "incidents")
    new = NewAlert(alert.id, incident.id, device.name, device.data_source.value,
                   payload.severity.value, payload.title, payload.description)
    session.commit()
    background.add_task(notify_new_alerts, [new])
    return _reload(session, incident.id)


@router.post("/incidents/{incident_id}/acknowledge", response_model=IncidentRead)
def acknowledge_incident(incident_id: int, request: Request, user: UserDep, session: SessionDep) -> IncidentRead:
    incident = _get_incident(session, incident_id)
    if incident.status != IncidentStatus.OPEN:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Incident is already {incident.status.value}")
    moment = now()
    incident.status = IncidentStatus.ACKNOWLEDGED
    incident.acknowledged_at, incident.acknowledged_by_id = moment, user.id
    for alert in session.scalars(select(Alert).where(Alert.incident_id == incident.id, Alert.status == AlertStatus.ACTIVE)):
        alert.status, alert.acknowledged_at, alert.acknowledged_by_id = AlertStatus.ACKNOWLEDGED, moment, user.id
    audit.record(session, "incident.acknowledge", user, request, "incident", incident.id)
    publish(session, "incidents")
    session.commit()
    return _reload(session, incident.id)


@router.post("/incidents/{incident_id}/resolve", response_model=IncidentRead)
def resolve(incident_id: int, payload: IncidentResolve, request: Request, user: UserDep, session: SessionDep) -> IncidentRead:
    incident = _get_incident(session, incident_id)
    if incident.status == IncidentStatus.RESOLVED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Incident is already resolved")
    if incident.acknowledged_at is None:
        incident.acknowledged_at, incident.acknowledged_by_id = now(), user.id
    resolve_incident(session, incident, payload.resolution_notes, user.id, now())
    audit.record(session, "incident.resolve", user, request, "incident", incident.id)
    publish(session, "incidents")
    session.commit()
    return _reload(session, incident.id)


@router.get("/alerts", response_model=AlertPage)
def list_alerts(
    _: UserDep, session: SessionDep,
    alert_status: Annotated[list[AlertStatus] | None, Query(alias="status")] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    data_source: DataSource | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AlertPage:
    filters = []
    if alert_status:
        filters.append(Alert.status.in_(alert_status))
    if severity:
        filters.append(Alert.severity.in_(severity))
    if data_source:
        filters.append(Alert.data_source == data_source)
    total = session.scalar(select(func.count()).select_from(Alert).where(*filters))
    rows = session.execute(
        _alert_query().where(*filters).order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit).offset(offset)
    ).all()
    return AlertPage(total=total or 0, items=[_to_alert(r) for r in rows])


def _change_alert(session: Session, alert_id: int, new_status: AlertStatus, user: User, request: Request) -> AlertRead:
    alert = session.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found")
    allowed = {AlertStatus.ACKNOWLEDGED: {AlertStatus.ACTIVE}, AlertStatus.RESOLVED: {AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED}}
    if alert.status not in allowed[new_status]:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Alert is already {alert.status.value}")
    moment = now()
    alert.status = new_status
    if new_status == AlertStatus.ACKNOWLEDGED:
        alert.acknowledged_at, alert.acknowledged_by_id = moment, user.id
        action = "alert.acknowledge"
    else:
        alert.resolved_at, alert.resolved_by_id = moment, user.id
        action = "alert.resolve"
    audit.record(session, action, user, request, "alert", alert.id)
    publish(session, "alerts")
    session.commit()
    return _to_alert(session.execute(_alert_query().where(Alert.id == alert_id)).one())


@router.post("/alerts/{alert_id}/acknowledge", response_model=AlertRead)
def acknowledge_alert(alert_id: int, request: Request, user: UserDep, session: SessionDep) -> AlertRead:
    return _change_alert(session, alert_id, AlertStatus.ACKNOWLEDGED, user, request)


@router.post("/alerts/{alert_id}/resolve", response_model=AlertRead)
def resolve_alert(alert_id: int, request: Request, user: UserDep, session: SessionDep) -> AlertRead:
    return _change_alert(session, alert_id, AlertStatus.RESOLVED, user, request)
