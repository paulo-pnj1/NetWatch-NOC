"""Collector cycle, status hysteresis, notifications, bootstrap and WebSocket events (real PostgreSQL)."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector import runner
from app.collector.checks.icmp import PingResult
from app.collector.results import CheckOutcome, persist
from app.core.config import Settings, get_settings
from app.main import app
from app.models import Device, Incident, Metric, MonitoredService, Setting, User
from app.models.enums import DeviceStatus, IncidentStatus, MetricName
from app.services import notifications
from app.services.bootstrap import ensure_first_administrator
from app.services.engine import NewAlert, evaluate_device
from tests.conftest import requires_db

pytestmark = requires_db


def real_device(db: Session, **extra) -> Device:
    device = Device(name="srv-1", ip_address="10.0.0.5", device_type="linux_server", data_source="real", **extra)
    db.add(device)
    db.commit()
    return device


def step(db: Session, device: Device, ok: bool, **metrics) -> None:
    now = datetime.now(timezone.utc)
    persist(db, device, CheckOutcome(icmp_ok=ok, metrics={MetricName(k): v for k, v in metrics.items()}), now, failure_threshold=2)
    db.flush()
    evaluate_device(db, device, now)
    db.commit()


def open_rules(db: Session) -> set[str]:
    return set(db.scalars(select(Incident.rule).where(Incident.status != IncidentStatus.RESOLVED)))


def test_device_goes_offline_only_after_consecutive_failures(db) -> None:
    device = real_device(db)
    step(db, device, True)
    assert device.status == DeviceStatus.ONLINE
    step(db, device, False)
    assert device.status == DeviceStatus.ONLINE and open_rules(db) == set()  # one lost check is not an outage
    step(db, device, False)
    assert device.status == DeviceStatus.OFFLINE and open_rules(db) == {"device_down"}
    step(db, device, False)
    assert db.scalar(select(Incident.id).where(Incident.rule == "device_down").limit(2).offset(1)) is None  # no duplicate
    step(db, device, True)
    assert device.status == DeviceStatus.ONLINE and open_rules(db) == set()
    assert db.scalar(select(Incident.resolution_notes)).startswith("Resolved automatically")


def test_other_incidents_survive_an_outage_and_clear_afterwards(db) -> None:
    device = real_device(db)
    step(db, device, True, cpu_percent=95.0)
    assert open_rules(db) == {"cpu_high"}
    step(db, device, False)
    step(db, device, False)
    assert open_rules(db) == {"cpu_high", "device_down"}  # the cpu incident is not closed by stale data
    step(db, device, True, cpu_percent=20.0)
    assert open_rules(db) == set()


def test_failed_icmp_still_records_availability(db) -> None:
    device = real_device(db)
    step(db, device, False)
    value = db.scalar(select(Metric.value).where(Metric.device_id == device.id, Metric.name == MetricName.ICMP_UP))
    assert value == 0.0


def test_check_device_collects_icmp_and_services(monkeypatch) -> None:
    ctx = runner.Context(Settings(db_password="x", jwt_secret="s" * 40))
    monkeypatch.setattr(runner.icmp, "ping", lambda ip, count: PingResult(3, 3, 0.0, 12.5))
    monkeypatch.setattr(runner.tcp, "tcp_check", lambda host, port: port == 443)
    target = runner.Target(1, "10.0.0.5", ("snmp", "ssh", "docker", "zabbix"), {}, (("web", 443), ("db", 5432)))
    outcome = runner.check_device(target, ctx)
    assert outcome.icmp_ok and outcome.metrics[MetricName.LATENCY_MS] == 12.5
    assert outcome.services == {"web": True, "db": False}
    # unconfigured integrations are reported as pending, not as failures or fake data
    for check in ("snmp", "ssh", "docker", "zabbix"):
        assert outcome.check_status[check]["pending"] is True
        assert outcome.check_status[check]["message"].startswith("Pending configuration")
    assert MetricName.CPU_PERCENT not in outcome.metrics


def test_check_device_unreachable_skips_other_checks(monkeypatch) -> None:
    ctx = runner.Context(Settings(db_password="x", jwt_secret="s" * 40))
    monkeypatch.setattr(runner.icmp, "ping", lambda ip, count: PingResult(3, 0, 100.0, None))
    monkeypatch.setattr(runner.tcp, "tcp_check", lambda *a: pytest.fail("must not run"))
    outcome = runner.check_device(runner.Target(1, "10.0.0.5", ("ssh",), {}, (("web", 443),)), ctx)
    assert not outcome.icmp_ok and outcome.services == {} and outcome.metrics[MetricName.PACKET_LOSS_PERCENT] == 100.0


def test_missing_ping_binary_is_a_check_error_not_an_outage(monkeypatch) -> None:
    def broken(ip, count):
        raise RuntimeError("ping failed: Operation not permitted")
    monkeypatch.setattr(runner.icmp, "ping", broken)
    ctx = runner.Context(Settings(db_password="x", jwt_secret="s" * 40))
    outcome = runner.check_device(runner.Target(1, "10.0.0.5", (), {}, ()), ctx)
    assert outcome.check_status["icmp"]["ok"] is False and "Operation not permitted" in outcome.check_status["icmp"]["message"]


def test_full_cycle_with_real_and_simulated_devices(db, admin, monkeypatch) -> None:
    admin.post("/api/v1/simulation/seed")
    real = real_device(db)
    db.add(MonitoredService(device_id=real.id, data_source="real", name="web", port=443))
    db.commit()
    monkeypatch.setattr(runner.icmp, "ping", lambda ip, count: PingResult(3, 3, 0.0, 4.0))
    monkeypatch.setattr(runner.tcp, "tcp_check", lambda host, port: False)  # the service is down
    ctx = runner.Context(get_settings())

    async def cycle():
        with ThreadPoolExecutor(2) as pool:
            await runner.run_cycle(ctx, pool)

    asyncio.run(cycle())
    db.expire_all()
    device = db.get(Device, real.id)
    assert device.status == DeviceStatus.ONLINE and device.last_checked_at is not None
    assert open_rules(db) == {"service_down:web"}
    sources = set(db.scalars(select(Metric.data_source).distinct()))
    assert {s.value for s in sources} == {"real", "simulated"}
    real_names = set(db.scalars(select(Metric.name).where(Metric.data_source == "real")))
    assert real_names == {MetricName.ICMP_UP, MetricName.LATENCY_MS, MetricName.PACKET_LOSS_PERCENT}  # nothing invented
    assert db.get(Setting, runner.HEARTBEAT_KEY) is not None
    assert admin.get("/api/v1/system/status").json()["collector"]["status"] == "running"


def test_prune_removes_only_old_metrics(db) -> None:
    device = real_device(db)
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    db.add_all([Metric(device_id=device.id, data_source="real", name="cpu_percent", value=1, collected_at=old),
                Metric(device_id=device.id, data_source="real", name="cpu_percent", value=2)])
    db.commit()
    assert runner.prune(7) == 1
    assert db.scalar(select(Metric.value)) == 2


# --- notifications ----------------------------------------------------------------------------


def test_telegram_and_email_delivery(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "noc@example.test")
    monkeypatch.setenv("SMTP_TO", "ops@example.test")
    monkeypatch.setenv("NOTIFY_SIMULATED", "true")
    get_settings.cache_clear()
    sent = {}

    def fake_post(url, json, timeout):
        sent["telegram"] = (url, json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    class FakeSMTP:
        def __init__(self, host, port, timeout): sent["smtp_host"] = host
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def starttls(self): sent["starttls"] = True
        def login(self, *a): pass
        def send_message(self, message): sent["email"] = message

    monkeypatch.setattr(notifications.httpx, "post", fake_post)
    monkeypatch.setattr(notifications.smtplib, "SMTP", FakeSMTP)
    try:
        notifications.notify_new_alerts([NewAlert(1, 1, "web-srv-01", "simulated", "critical", "Down", "No reply")])
    finally:
        get_settings.cache_clear()
    url, body = sent["telegram"]
    assert url == "https://api.telegram.org/bot123:abc/sendMessage" and body["chat_id"] == "42"
    assert body["text"].startswith("[SIMULATED] [CRITICAL]")
    assert sent["starttls"] and sent["email"]["To"] == "ops@example.test"
    assert sent["email"]["Subject"].startswith("[SIMULATED]")


def test_delivery_failure_never_raises(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    get_settings.cache_clear()
    monkeypatch.setattr(notifications.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("boom")))
    try:
        assert notifications.send_message("s", "b")["telegram"] == "failed: ConnectError"
    finally:
        get_settings.cache_clear()


# --- bootstrap ----------------------------------------------------------------------------------


def test_first_administrator_is_created_once(db, monkeypatch) -> None:
    ensure_first_administrator(db)  # no ADMIN_PASSWORD: nothing is created
    assert db.scalar(select(User.id)) is None
    monkeypatch.setenv("ADMIN_PASSWORD", "a sufficiently long password")
    get_settings.cache_clear()
    try:
        ensure_first_administrator(db)
        ensure_first_administrator(db)
    finally:
        get_settings.cache_clear()
    users = db.scalars(select(User)).all()
    assert [(u.username, u.role.value) for u in users] == [("admin", "administrator")]


# --- WebSocket ----------------------------------------------------------------------------------


def test_websocket_requires_a_session_and_a_trusted_origin(anonymous) -> None:
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with anonymous.websocket_connect("/ws/events"):
            pass


def test_websocket_pushes_events_to_authenticated_clients(db, admin) -> None:
    from starlette.websockets import WebSocketDisconnect
    admin.post("/api/v1/simulation/seed")
    device_id = admin.get("/api/v1/devices").json()["items"][0]["id"]
    cookie = admin.cookies.get("nw_session")
    with TestClient(app) as client:  # runs the lifespan, which starts the LISTEN task
        with pytest.raises(WebSocketDisconnect):  # foreign origin
            with client.websocket_connect("/ws/events", headers={"origin": "https://evil.example", "cookie": f"nw_session={cookie}"}):
                pass
        with client.websocket_connect("/ws/events", headers={"cookie": f"nw_session={cookie}"}) as ws:
            import time
            time.sleep(0.5)  # let the listener subscribe
            admin.post(f"/api/v1/simulation/devices/{device_id}/fault", json={"fault": "down"})
            types = {ws.receive_json()["type"] for _ in range(2)}
    assert types <= {"devices", "incidents"} and types
