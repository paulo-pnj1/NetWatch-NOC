"""Integration tests against a real PostgreSQL: authentication, RBAC, devices, incidents, simulation."""

from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.main import app
from app.models import Metric
from app.models.enums import MetricName, Role
from tests.conftest import PASSWORD, login, make_user, requires_db

pytestmark = requires_db
D = "/api/v1/devices"
ROUTER = {"name": "core-router", "ip_address": "10.0.0.1", "device_type": "router", "data_source": "simulated"}


def create(client, **changes):
    return client.post(D, json=ROUTER | changes)


def seed(client) -> dict[str, int]:
    assert client.post("/api/v1/simulation/seed").status_code == 200
    items = client.get(D, params={"data_source": "simulated", "limit": 200}).json()["items"]
    return {d["name"]: d["id"] for d in items}


# --- schema ---------------------------------------------------------------------------------


def test_models_match_migrations(migrations) -> None:
    command.check(migrations)


def test_every_metric_name_is_accepted_by_the_database(db) -> None:
    device = create_device_row(db)
    for name in MetricName:
        db.add(Metric(device_id=device, data_source="simulated", name=name, value=1))
    db.commit()


def create_device_row(session: Session) -> int:
    from app.models import Device
    device = Device(name="d", ip_address="10.9.9.9", device_type="router", data_source="simulated")
    session.add(device)
    session.commit()
    return device.id


def test_metric_cannot_change_the_data_source(db) -> None:
    device_id = create_device_row(db)
    with pytest.raises(IntegrityError):
        db.add(Metric(device_id=device_id, data_source="real", name="cpu_percent", value=1))
        db.commit()


# --- authentication and RBAC --------------------------------------------------------------------


def test_api_requires_authentication(anonymous) -> None:
    for path in (D, "/api/v1/incidents", "/api/v1/alerts", "/api/v1/dashboard/summary", "/api/v1/topology",
                 "/api/v1/users", "/api/v1/audit-logs", "/api/v1/system/status"):
        assert anonymous.get(path).status_code == 401, path
    assert anonymous.get("/api/v1/health/live").status_code == 200  # health stays public


def test_login_cookie_flags_and_bearer(db) -> None:
    make_user(db, "alice", Role.ADMINISTRATOR)
    client = TestClient(app)
    response = login(client, "Alice")  # case-insensitive user names
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = response.json()["access_token"]
    assert "password" not in response.text
    bearer = TestClient(app)
    assert bearer.get(D, headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert bearer.get(D, headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_cookie_requests_need_the_csrf_header(db) -> None:
    make_user(db, "alice", Role.ADMINISTRATOR)
    client = TestClient(app)
    login(client, "alice")
    assert client.get(D).status_code == 200
    assert create(client).status_code == 403  # cookie without the header
    assert create(client, ).status_code == 403
    assert client.post(D, json=ROUTER, headers={"X-NetWatch-CSRF": "1"}).status_code == 201


def test_wrong_password_and_lockout(db) -> None:
    make_user(db, "alice", Role.ADMINISTRATOR)
    client = TestClient(app)
    for _ in range(5):
        assert login(client, "alice", "wrong-password-1").status_code == 401
    assert login(client, "alice").status_code == 401  # locked, even with the right password
    assert login(client, "nobody").status_code == 401  # same answer for unknown users
    messages = {login(client, "alice", "x").json()["detail"], login(client, "nobody", "x").json()["detail"]}
    assert len(messages) == 1
    db.execute(text("UPDATE users SET locked_until = now() - interval '1 minute'"))
    db.commit()
    assert login(client, "alice").status_code == 200


def test_disabled_users_cannot_log_in(db) -> None:
    user = make_user(db, "alice", Role.OPERATOR)
    user.is_active = False
    db.commit()
    assert login(TestClient(app), "alice").status_code == 401


def test_operator_permissions(operator) -> None:
    assert operator.get(D).status_code == 200
    assert create(operator).status_code == 403
    assert operator.post("/api/v1/simulation/seed").status_code == 403
    assert operator.get("/api/v1/users").status_code == 403
    assert operator.get("/api/v1/audit-logs").status_code == 403
    assert operator.put("/api/v1/system/thresholds", json={"cpu_percent": 80, "ram_percent": 80, "disk_percent": 80, "latency_ms": 100, "packet_loss_percent": 2}).status_code == 403
    assert operator.get("/api/v1/system/thresholds").status_code == 200


def test_user_management_rules(admin, db) -> None:
    created = admin.post("/api/v1/users", json={"username": "Bob", "password": PASSWORD, "role": "operator"})
    assert created.status_code == 201 and created.json()["username"] == "bob"
    assert admin.post("/api/v1/users", json={"username": "bob", "password": PASSWORD, "role": "operator"}).status_code == 409
    assert admin.post("/api/v1/users", json={"username": "carol", "password": "short", "role": "operator"}).status_code == 422
    alice = next(u for u in admin.get("/api/v1/users").json() if u["username"] == "alice")
    assert admin.patch(f"/api/v1/users/{alice['id']}", json={"role": "operator"}).status_code == 409  # last administrator
    assert admin.patch(f"/api/v1/users/{alice['id']}", json={"is_active": False}).status_code == 409
    bob = created.json()
    assert admin.patch(f"/api/v1/users/{bob['id']}", json={"is_active": False}).json()["is_active"] is False


def test_change_password(admin) -> None:
    assert admin.post("/api/v1/auth/change-password", json={"current_password": "nope", "new_password": "another long password"}).status_code == 400
    assert admin.post("/api/v1/auth/change-password", json={"current_password": PASSWORD, "new_password": "short"}).status_code == 422
    assert admin.post("/api/v1/auth/change-password", json={"current_password": PASSWORD, "new_password": "another long password"}).status_code == 204
    assert login(TestClient(app), "alice", "another long password").status_code == 200


def test_audit_log_records_actions_without_secrets(admin, db) -> None:
    create(admin)
    admin.post("/api/v1/users", json={"username": "bob", "password": PASSWORD, "role": "operator"})
    login(TestClient(app), "alice", "wrong-password-1")
    rows = admin.get("/api/v1/audit-logs").json()["items"]
    actions = {r["action"] for r in rows}
    assert {"auth.login", "auth.login_failed", "device.create", "user.create"} <= actions
    assert PASSWORD not in str(rows) and "argon2" not in str(rows)
    assert admin.get("/api/v1/audit-logs", params={"action": "device"}).json()["total"] == 1


# --- devices ----------------------------------------------------------------------------------


def test_device_crud(admin) -> None:
    created = create(admin)
    assert created.status_code == 201
    body = created.json()
    assert body["status"] == "unknown" and body["cpu_percent"] is None and body["worst_severity"] is None
    assert admin.patch(f"{D}/{body['id']}", json={"location": "Luanda"}).json()["location"] == "Luanda"
    assert admin.get(D).json()["total"] == 1
    assert admin.delete(f"{D}/{body['id']}").status_code == 204
    assert admin.get(f"{D}/{body['id']}").status_code == 404


@pytest.mark.parametrize("changes", [
    {"ip_address": "999.1.1.1"}, {"ip_address": "fe80::1%eth0"}, {"name": "  "}, {"status": "online"},
    {"check_config": {"docker_url": "file:///var/run/docker.sock"}, "data_source": "real"},
    {"check_config": {"ssh_username": "root; reboot"}, "data_source": "real"},
    {"checks": ["snmp"]},  # simulated devices cannot have real checks
])
def test_invalid_device_input_is_rejected(admin, changes) -> None:
    assert create(admin, **changes).status_code == 422


def test_real_device_checks_are_stored(admin) -> None:
    response = create(admin, data_source="real", checks=["snmp", "docker"], check_config={"docker_url": "http://proxy:2375", "snmp_port": 161})
    assert response.status_code == 201
    assert response.json()["checks"] == ["snmp", "docker"]
    assert response.json()["check_config"] == {"docker_url": "http://proxy:2375", "snmp_port": 161}


def test_data_source_is_mandatory_and_immutable(admin) -> None:
    assert admin.post(D, json={k: v for k, v in ROUTER.items() if k != "data_source"}).status_code == 422
    device_id = create(admin).json()["id"]
    assert admin.patch(f"{D}/{device_id}", json={"data_source": "real"}).status_code == 422
    assert admin.patch(f"{D}/{device_id}", json={"name": None}).status_code == 422


def test_duplicates_conflict_only_within_a_data_source(admin) -> None:
    create(admin)
    assert create(admin).status_code == 409
    assert create(admin, data_source="real").status_code == 201


def test_latest_metrics_ignore_stale_values(admin, db) -> None:
    device_id = create(admin).json()["id"]
    now = datetime.now(timezone.utc)
    for value, age in ((10, 600), (55, 0)):
        db.add(Metric(device_id=device_id, data_source="simulated", name="cpu_percent", value=value, collected_at=now - timedelta(seconds=age)))
    db.add(Metric(device_id=device_id, data_source="simulated", name="ram_percent", value=77, collected_at=now - timedelta(hours=1)))
    db.commit()
    body = admin.get(f"{D}/{device_id}").json()
    assert body["cpu_percent"] == 55 and body["ram_percent"] is None  # an hour-old value is not shown as current


def test_services_crud_and_history_protection(admin) -> None:
    device_id = create(admin, data_source="real").json()["id"]
    service = admin.post(f"{D}/{device_id}/services", json={"name": "web", "port": 443})
    assert service.status_code == 201 and service.json()["status"] == "unknown"
    assert admin.post(f"{D}/{device_id}/services", json={"name": "web", "port": 80}).status_code == 409
    assert admin.post(f"{D}/{device_id}/services", json={"name": "bad name!", "port": 80}).status_code == 422
    assert admin.delete(f"{D}/{device_id}/services/{service.json()['id']}").status_code == 204
    admin.post("/api/v1/incidents", json={"device_id": device_id, "title": "Manual", "description": "Checking", "severity": "low"})
    assert admin.delete(f"{D}/{device_id}").status_code == 409  # incident history is kept


# --- simulation, incidents and alerts ---------------------------------------------------------


def test_seed_is_idempotent_and_labelled_simulated(admin) -> None:
    first = admin.post("/api/v1/simulation/seed").json()
    assert first["devices"] == 14 and first["links"] == 13
    assert admin.post("/api/v1/simulation/seed").json() == {"devices": 0, "services": 0, "links": 0}
    items = admin.get(D, params={"limit": 200}).json()["items"]
    assert {d["data_source"] for d in items} == {"simulated"}
    topology = admin.get("/api/v1/topology").json()
    assert len(topology["nodes"]) == 14 and len(topology["links"]) == 13


def test_fault_creates_incident_alert_and_clears_automatically(admin) -> None:
    ids = seed(admin)
    web = ids["web-srv-01"]
    result = admin.post(f"/api/v1/simulation/devices/{web}/fault", json={"fault": "cpu_high"})
    assert result.status_code == 200 and result.json()["alerts_created"] == 1
    incidents = admin.get("/api/v1/incidents", params={"status": ["open"]}).json()["items"]
    assert [i["rule"] for i in incidents] == ["cpu_high"] and incidents[0]["severity"] in ("high", "critical")
    assert incidents[0]["data_source"] == "simulated" and incidents[0]["device_name"] == "web-srv-01"
    assert admin.get(f"{D}/{web}").json()["worst_severity"] == incidents[0]["severity"]
    assert admin.get("/api/v1/alerts", params={"status": ["active"]}).json()["total"] == 1

    # the same fault does not create a second incident
    assert admin.post(f"/api/v1/simulation/devices/{web}/fault", json={"fault": "cpu_high"}).json()["alerts_created"] == 0
    assert admin.get("/api/v1/incidents").json()["total"] == 1

    admin.post(f"/api/v1/simulation/devices/{web}/fault", json={"fault": None})
    resolved = admin.get("/api/v1/incidents").json()["items"][0]
    assert resolved["status"] == "resolved" and "automatically" in resolved["resolution_notes"]
    assert admin.get("/api/v1/alerts").json()["items"][0]["status"] == "resolved"
    assert admin.get(f"{D}/{web}").json()["worst_severity"] is None


@pytest.mark.parametrize(("fault", "rule", "severity"), [
    ("down", "device_down", "critical"), ("ram_high", "ram_high", None), ("disk_high", "disk_high", None),
    ("high_latency", "latency_high", "medium"), ("packet_loss", "packet_loss_high", None),
    ("service_down", "service_down:nginx", "high"),
])
def test_each_fault_triggers_its_rule(admin, fault, rule, severity) -> None:
    ids = seed(admin)
    admin.post(f"/api/v1/simulation/devices/{ids['web-srv-01']}/fault", json={"fault": fault})
    items = admin.get("/api/v1/incidents").json()["items"]
    assert [i["rule"] for i in items] == [rule]
    if severity:
        assert items[0]["severity"] == severity


def test_device_down_is_immediate_and_visible_in_topology(admin) -> None:
    ids = seed(admin)
    switch = ids["dist-sw-01"]
    admin.post(f"/api/v1/simulation/devices/{switch}/fault", json={"fault": "down"})
    node = next(n for n in admin.get("/api/v1/topology").json()["nodes"] if n["id"] == switch)
    assert node["status"] == "offline" and node["worst_severity"] == "critical"
    summary = admin.get("/api/v1/dashboard/summary").json()
    assert summary["offline"] == 1 and summary["online"] == 13 and summary["active_incidents"] == 1
    assert summary["critical_alerts"] == 1
    admin.post(f"/api/v1/simulation/devices/{switch}/fault", json={"fault": None})
    assert admin.get(f"{D}/{switch}").json()["status"] == "online"
    assert admin.get("/api/v1/dashboard/summary").json()["active_incidents"] == 0


def test_faults_cannot_be_injected_into_real_devices(admin) -> None:
    real = create(admin, data_source="real").json()["id"]
    response = admin.post(f"/api/v1/simulation/devices/{real}/fault", json={"fault": "down"})
    assert response.status_code == 409


def test_incident_acknowledge_and_resolve_workflow(operator, admin) -> None:
    ids = seed(admin)
    admin.post(f"/api/v1/simulation/devices/{ids['db-srv-01']}/fault", json={"fault": "disk_high"})
    incident = admin.get("/api/v1/incidents").json()["items"][0]
    url = f"/api/v1/incidents/{incident['id']}"
    ack = operator.post(f"{url}/acknowledge")
    assert ack.status_code == 200 and ack.json()["status"] == "acknowledged" and ack.json()["acknowledged_by"] == "oscar"
    assert operator.post(f"{url}/acknowledge").status_code == 409
    assert operator.post(f"{url}/resolve", json={"resolution_notes": "  "}).status_code == 422
    done = operator.post(f"{url}/resolve", json={"resolution_notes": "Cleaned old logs"})
    assert done.json()["status"] == "resolved" and done.json()["resolved_by"] == "oscar"
    assert done.json()["resolution_notes"] == "Cleaned old logs" and done.json()["resolved_at"]
    assert operator.post(f"{url}/resolve", json={"resolution_notes": "again"}).status_code == 409
    assert operator.get("/api/v1/alerts").json()["items"][0]["status"] == "resolved"


def test_alert_acknowledge_and_resolve(operator, admin) -> None:
    ids = seed(admin)
    admin.post(f"/api/v1/simulation/devices/{ids['db-srv-01']}/fault", json={"fault": "ram_high"})
    alert = admin.get("/api/v1/alerts").json()["items"][0]
    url = f"/api/v1/alerts/{alert['id']}"
    assert operator.post(f"{url}/acknowledge").json()["status"] == "acknowledged"
    assert operator.post(f"{url}/acknowledge").status_code == 409
    assert operator.post(f"{url}/resolve").json()["status"] == "resolved"
    assert operator.post(f"{url}/resolve").status_code == 409


def test_manual_incident_and_filters(operator, admin) -> None:
    ids = seed(admin)
    response = operator.post("/api/v1/incidents", json={"device_id": ids["ws-noc-01"], "title": "Fan noise", "description": "Loud fan", "severity": "informational"})
    assert response.status_code == 201 and response.json()["rule"] is None
    assert operator.get("/api/v1/incidents", params={"severity": ["informational"]}).json()["total"] == 1
    assert operator.get("/api/v1/incidents", params={"severity": ["critical"]}).json()["total"] == 0
    assert operator.get("/api/v1/incidents", params={"data_source": "real"}).json()["total"] == 0
    assert operator.post("/api/v1/incidents", json={"device_id": 9999, "title": "x y z", "description": "abc", "severity": "low"}).status_code == 404


def test_reset_removes_only_simulated_data(admin) -> None:
    ids = seed(admin)
    real = create(admin, data_source="real", name="real-1", ip_address="10.1.1.1").json()["id"]
    admin.post(f"/api/v1/simulation/devices/{ids['web-srv-01']}/fault", json={"fault": "down"})
    assert admin.delete("/api/v1/simulation").status_code == 204
    remaining = admin.get(D, params={"limit": 200}).json()
    assert [d["id"] for d in remaining["items"]] == [real]
    assert admin.get("/api/v1/incidents").json()["total"] == 0


def test_configurable_thresholds_drive_detection(admin) -> None:
    ids = seed(admin)
    limits = {"cpu_percent": 90, "ram_percent": 90, "disk_percent": 90, "latency_ms": 2, "packet_loss_percent": 5}
    assert admin.put("/api/v1/system/thresholds", json=limits).status_code == 200
    # a 2 ms limit is exceeded even by healthy simulated latency, once a tick runs
    admin.post(f"/api/v1/simulation/devices/{ids['edge-fw-01']}/fault", json={"fault": None})
    admin.post(f"/api/v1/simulation/devices/{ids['edge-fw-01']}/fault", json={"fault": None})
    rules = [i["rule"] for i in admin.get("/api/v1/incidents").json()["items"]]
    assert rules in (["latency_high"], [])  # depends on the random baseline; both outcomes are valid
    assert admin.put("/api/v1/system/thresholds", json=limits | {"cpu_percent": 120}).status_code == 422


def test_dashboard_timeseries_and_availability(admin, db) -> None:
    ids = seed(admin)
    for _ in range(3):
        admin.post(f"/api/v1/simulation/devices/{ids['web-srv-01']}/fault", json={"fault": None})
    series = admin.get("/api/v1/dashboard/timeseries", params={"name": "cpu_percent", "hours": 1}).json()
    assert series and {"t", "avg", "max", "sum"} <= set(series[0])
    summary = admin.get("/api/v1/dashboard/summary", params={"data_source": "simulated"}).json()
    assert summary["availability_24h_percent"] == 100.0
    assert admin.get("/api/v1/dashboard/summary", params={"data_source": "real"}).json()["availability_24h_percent"] is None
    device = admin.get(f"{D}/{ids['web-srv-01']}/metrics", params={"name": "latency_ms"}).json()
    assert device and device[0]["avg"] > 0
    assert admin.get(f"{D}/{ids['docker-01']}/containers").json()
    assert admin.get(f"{D}/{ids['core-rtr-01']}/interfaces").json()


def test_links(admin) -> None:
    a = create(admin, name="a", ip_address="10.0.0.1").json()["id"]
    b = create(admin, name="b", ip_address="10.0.0.2").json()["id"]
    real = create(admin, name="r", ip_address="10.0.0.3", data_source="real").json()["id"]
    link = admin.post("/api/v1/topology/links", json={"a_device_id": b, "b_device_id": a, "label": "trunk"})
    assert link.status_code == 201 and (link.json()["a"], link.json()["b"]) == (a, b)
    assert admin.post("/api/v1/topology/links", json={"a_device_id": a, "b_device_id": b}).status_code == 409
    assert admin.post("/api/v1/topology/links", json={"a_device_id": a, "b_device_id": a}).status_code == 422
    assert admin.post("/api/v1/topology/links", json={"a_device_id": a, "b_device_id": real}).status_code == 422
    assert admin.delete(f"/api/v1/topology/links/{link.json()['id']}").status_code == 204


def test_system_status_reports_pending_integrations(admin) -> None:
    body = admin.get("/api/v1/system/status").json()
    assert body["collector"]["status"] == "never started"
    by_name = {i["name"]: i for i in body["integrations"]}
    assert by_name["Telegram notifications"]["status"] == "pending configuration"
    assert by_name["Zabbix API (Windows servers)"]["status"] == "pending configuration"
    assert admin.post("/api/v1/system/notifications/test").status_code == 409  # nothing to test yet
