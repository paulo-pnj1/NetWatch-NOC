from app.models.enums import DeviceStatus, MetricName, ServiceStatus, Severity
from app.services.engine import DeviceState, evaluate
from app.services.notifications import format_alert, should_notify
from app.services.engine import NewAlert
from app.core.config import Settings
from app.services.thresholds import Thresholds

LIMITS = Thresholds(cpu_percent=90, ram_percent=90, disk_percent=90, latency_ms=150, packet_loss_percent=5)


def state(**metrics) -> DeviceState:
    return DeviceState("srv", DeviceStatus.ONLINE, {MetricName(k): v for k, v in metrics.items()})


def test_healthy_device_has_no_conditions() -> None:
    conditions, scope = evaluate(state(cpu_percent=20, ram_percent=40, disk_percent=50, latency_ms=3, packet_loss_percent=0), LIMITS)
    assert conditions == {} and "cpu_high" in scope


def test_each_threshold_rule() -> None:
    conditions, _ = evaluate(state(cpu_percent=91, ram_percent=95, disk_percent=99, latency_ms=151, packet_loss_percent=6), LIMITS)
    assert set(conditions) == {"cpu_high", "ram_high", "disk_high", "latency_high", "packet_loss_high"}
    assert conditions["cpu_high"].severity == Severity.HIGH
    assert conditions["disk_high"].severity == Severity.CRITICAL
    assert conditions["latency_high"].severity == Severity.MEDIUM


def test_thresholds_are_exclusive() -> None:
    assert evaluate(state(cpu_percent=90, latency_ms=150, packet_loss_percent=5), LIMITS)[0] == {}


def test_configurable_thresholds_apply() -> None:
    strict = Thresholds(50, 90, 90, 20, 1)
    conditions, _ = evaluate(state(cpu_percent=60, latency_ms=30, packet_loss_percent=2), strict)
    assert set(conditions) == {"cpu_high", "latency_high", "packet_loss_high"}


def test_offline_device_only_reports_device_down() -> None:
    offline = DeviceState("srv", DeviceStatus.OFFLINE, {MetricName.CPU_PERCENT: 99.0})
    conditions, scope = evaluate(offline, LIMITS)
    assert set(conditions) == {"device_down"} and scope == {"device_down"}
    assert conditions["device_down"].severity == Severity.CRITICAL


def test_service_down() -> None:
    online = DeviceState("srv", DeviceStatus.ONLINE, {}, {"nginx": ServiceStatus.DOWN, "ssh": ServiceStatus.UP, "db": ServiceStatus.UNKNOWN})
    conditions, scope = evaluate(online, LIMITS)
    assert set(conditions) == {"service_down:nginx"} and "service_down:ssh" in scope


def test_notification_policy() -> None:
    settings = Settings(db_password="x", jwt_secret="s" * 40)
    alert = lambda sev, src: NewAlert(1, 1, "srv", src, sev, "Title", "Desc")  # noqa: E731
    assert should_notify(alert("critical", "real"), settings)
    assert should_notify(alert("high", "real"), settings)
    assert not should_notify(alert("medium", "real"), settings)
    assert not should_notify(alert("critical", "simulated"), settings)  # simulated stays quiet by default
    assert format_alert(alert("critical", "simulated"))[0].startswith("[SIMULATED] [CRITICAL]")
