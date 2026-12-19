from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete

from app.api.deps import AdminDep, SessionDep, UserDep, now
from app.models import Alert, Device, Incident
from app.models.enums import DataSource, SimulatedFault
from app.services import audit, simulator
from app.services.engine import evaluate_device
from app.services.events import publish
from app.services.notifications import notify_new_alerts

router = APIRouter(prefix="/simulation", tags=["simulation"])


class FaultRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fault: SimulatedFault | None  # null clears the fault


@router.get("/faults")
def faults(_: UserDep) -> list[dict]:
    return [{"fault": f.value, "description": d} for f, d in simulator.FAULT_DESCRIPTIONS.items()]


@router.post("/seed")
def seed_demo(request: Request, admin: AdminDep, session: SessionDep) -> dict:
    """Create the simulated demonstration environment. Everything it creates is labelled simulated."""
    created = simulator.seed(session)
    audit.record(session, "simulation.seed", admin, request, details=created)
    publish(session, "devices")
    session.commit()
    return created


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def reset_demo(request: Request, admin: AdminDep, session: SessionDep) -> None:
    """Remove all simulated devices together with their incidents and alerts. Real data is untouched."""
    session.execute(delete(Alert).where(Alert.data_source == DataSource.SIMULATED))
    session.execute(delete(Incident).where(Incident.data_source == DataSource.SIMULATED))
    session.execute(delete(Device).where(Device.data_source == DataSource.SIMULATED))
    audit.record(session, "simulation.reset", admin, request)
    publish(session, "devices")
    publish(session, "incidents")
    session.commit()


@router.post("/devices/{device_id}/fault")
def set_fault(
    device_id: int, payload: FaultRequest, request: Request, user: UserDep, session: SessionDep,
    background: BackgroundTasks,
) -> dict:
    device = session.get(Device, device_id)
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    if device.data_source != DataSource.SIMULATED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Faults can only be injected into simulated devices")
    device.simulated_fault = payload.fault
    moment = now()
    simulator.tick(session, device, moment)  # apply the effect immediately instead of waiting for a cycle
    session.flush()
    new_alerts = evaluate_device(session, device, moment)
    audit.record(session, "simulation.fault", user, request, "device", device.id,
                 {"fault": payload.fault.value if payload.fault else None})
    publish(session, "devices")
    session.commit()
    if new_alerts:
        background.add_task(notify_new_alerts, new_alerts)
    return {"device_id": device.id, "fault": payload.fault, "status": device.status, "alerts_created": len(new_alerts)}
