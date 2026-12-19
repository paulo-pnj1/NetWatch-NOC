import os
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import AdminDep, SessionDep, UserDep
from app.collector.runner import HEARTBEAT_KEY
from app.core.config import get_settings
from app.models import AuditLog, Device, Setting
from app.services import audit
from app.services.notifications import email_status, send_message, telegram_status
from app.services.thresholds import load_thresholds, save_thresholds

router = APIRouter(tags=["system"])


class ThresholdsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cpu_percent: Annotated[float, Field(gt=0, le=100)]
    ram_percent: Annotated[float, Field(gt=0, le=100)]
    disk_percent: Annotated[float, Field(gt=0, le=100)]
    latency_ms: Annotated[float, Field(gt=0, le=60000)]
    packet_loss_percent: Annotated[float, Field(ge=0, le=100)]


@router.get("/system/thresholds", response_model=ThresholdsBody)
def get_thresholds(_: UserDep, session: SessionDep) -> ThresholdsBody:
    t = load_thresholds(session)
    return ThresholdsBody(cpu_percent=t.cpu_percent, ram_percent=t.ram_percent, disk_percent=t.disk_percent,
                          latency_ms=t.latency_ms, packet_loss_percent=t.packet_loss_percent)


@router.put("/system/thresholds", response_model=ThresholdsBody)
def put_thresholds(payload: ThresholdsBody, request: Request, admin: AdminDep, session: SessionDep) -> ThresholdsBody:
    values = {f"{k}_threshold": v for k, v in payload.model_dump().items()}
    save_thresholds(session, values)
    audit.record(session, "settings.thresholds", admin, request, details=payload.model_dump())
    session.commit()
    return payload


def _entry(name: str, configured: bool, detail: str) -> dict:
    return {"name": name, "status": "configured" if configured else "pending configuration", "detail": detail}


@router.get("/system/status")
def system_status(_: UserDep, session: SessionDep) -> dict:
    s = get_settings()
    interval = s.check_interval_seconds
    beat = session.get(Setting, HEARTBEAT_KEY)
    age = None if beat is None else max(0.0, time.time() - beat.value)
    if age is None:
        collector = {"status": "never started", "detail": "The collector has not completed a cycle yet"}
    elif age > interval * 3 + 30:
        collector = {"status": "stalled", "detail": f"Last cycle {int(age)} s ago"}
    else:
        collector = {"status": "running", "detail": f"Last cycle {int(age)} s ago, every {interval} s"}
    docker_devices = session.scalar(select(func.count()).select_from(Device).where(Device.checks.contains(["docker"])))
    tg, mail = telegram_status(s), email_status(s)
    ssh_ready = os.path.isfile(s.ssh_key_file) and os.path.isfile(s.ssh_known_hosts)
    integrations = [
        _entry("Telegram notifications", tg.configured, tg.detail),
        _entry("Email notifications", mail.configured, mail.detail),
        _entry("SNMP", bool(s.snmp_community), "SNMP v2c community set" if s.snmp_community else "Pending configuration: set SNMP_COMMUNITY"),
        _entry("SSH (Linux servers)", ssh_ready, "Key and known_hosts found" if ssh_ready else
               f"Pending configuration: provide {s.ssh_key_file} and {s.ssh_known_hosts}"),
        _entry("Zabbix API (Windows servers)", bool(s.zabbix_url and s.zabbix_token),
               "URL and token set" if s.zabbix_url and s.zabbix_token else "Pending configuration: set ZABBIX_URL and ZABBIX_TOKEN"),
        _entry("Docker API", bool(docker_devices), f"{docker_devices} device(s) use the Docker check" if docker_devices else
               "No device uses the Docker check yet (set docker_url on a device)"),
    ]
    return {"collector": collector, "integrations": integrations}


@router.post("/system/notifications/test")
def test_notifications(request: Request, admin: AdminDep, session: SessionDep) -> dict:
    s = get_settings()
    if not (telegram_status(s).configured or email_status(s).configured):
        raise HTTPException(status.HTTP_409_CONFLICT, "No notification channel is configured")
    results = send_message("[TEST] NetWatch NOC", "[TEST] NetWatch NOC notification test.\nIf you can read this, delivery works.")
    audit.record(session, "notifications.test", admin, request, details=results)
    session.commit()
    return results


@router.get("/audit-logs")
def audit_logs(
    _: AdminDep, session: SessionDep, action: str | None = None, username: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    filters = []
    if action:
        filters.append(AuditLog.action.startswith(action))
    if username:
        filters.append(AuditLog.username == username.lower())
    total = session.scalar(select(func.count()).select_from(AuditLog).where(*filters))
    rows = session.scalars(select(AuditLog).where(*filters).order_by(AuditLog.id.desc()).limit(limit).offset(offset))
    return {"total": total or 0, "items": [
        {"id": r.id, "created_at": r.created_at.isoformat(), "username": r.username, "action": r.action,
         "target_type": r.target_type, "target_id": r.target_id, "details": r.details, "ip_address": r.ip_address}
        for r in rows
    ]}
