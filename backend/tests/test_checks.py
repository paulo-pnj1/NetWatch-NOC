"""Parsers and clients for real checks, using captured or constructed output (no network)."""

import httpx
import pytest

from app.collector.checks import docker_api, icmp, snmp, ssh, zabbix
from app.models.enums import MetricName

PING_OK = """PING 10.0.0.1 (10.0.0.1) 56(84) bytes of data.

--- 10.0.0.1 ping statistics ---
3 packets transmitted, 3 received, 0% packet loss, time 601ms
rtt min/avg/max/mdev = 0.412/0.520/0.700/0.130 ms
"""
PING_LOSS = "--- x ping statistics ---\n3 packets transmitted, 1 received, 66.6667% packet loss, time 2003ms\nrtt min/avg/max/mdev = 1.0/2.0/3.0/0.5 ms\n"
PING_DOWN = "--- x ping statistics ---\n3 packets transmitted, 0 received, 100% packet loss, time 2050ms\n"


def test_parse_ping() -> None:
    ok = icmp.parse_ping(PING_OK)
    assert (ok.sent, ok.received, ok.loss_percent, ok.avg_ms) == (3, 3, 0.0, 0.52) and ok.reachable
    assert icmp.parse_ping(PING_LOSS).loss_percent == pytest.approx(66.6667)
    down = icmp.parse_ping(PING_DOWN)
    assert not down.reachable and down.avg_ms is None
    assert icmp.parse_ping("ping: socket: Operation not permitted") is None


def test_ping_rejects_non_ip_input() -> None:
    with pytest.raises(ValueError):
        icmp.ping("8.8.8.8; rm -rf /")


UPTIME = ".1.3.6.1.2.1.1.3.0 8640000\n"


def walk(base: str, values: dict[int, str]) -> dict[str, str]:
    return {f"{base}.{i}": v for i, v in values.items()}


def test_snmp_parsing_and_rates() -> None:
    assert snmp.parse_walk('.1.3.6.1.2.1.2.2.1.2.1 "GigabitEthernet 0/1"\n') == {"1.3.6.1.2.1.2.2.1.2.1": "GigabitEthernet 0/1"}
    tracker = snmp.RateTracker()

    def reading(octets_in: int, now: float):
        tables = {
            "descr": walk(snmp.OID_IF_DESCR, {1: "Gi0/1", 2: "Gi0/2"}),
            "oper": walk(snmp.OID_IF_OPER, {1: "up(1)", 2: "2"}),
            "speed": walk(snmp.OID_IF_SPEED, {1: "1000", 2: "0"}),
            "in": walk(snmp.OID_IF_IN, {1: str(octets_in), 2: "0"}),
            "out": walk(snmp.OID_IF_OUT, {1: str(octets_in // 2), 2: "0"}),
        }
        return snmp.build_reading(UPTIME, tables, tracker, 7, now)

    first = reading(1_000_000, now=100.0)
    assert first.uptime_seconds == 86400.0
    assert first.interfaces[0].in_bps is None  # no previous sample yet
    assert [i.oper_status for i in first.interfaces] == ["up", "down"]
    second = reading(2_250_000, now=110.0)
    assert second.interfaces[0].in_bps == pytest.approx(1_000_000.0)  # 1.25 MB in 10 s
    assert second.interfaces[0].speed_mbps == 1000.0 and second.interfaces[1].speed_mbps is None
    assert reading(10, now=120.0).interfaces[0].in_bps is None  # counter reset is ignored, not negative


SSH_OUTPUT = """cpu_a=cpu  100 0 100 700 100 0 0 0
cpu_b=cpu  160 0 140 760 140 0 0 0
MemTotal:       16000000 kB
MemAvailable:    4000000 kB
uptime=123456.78
disk=42% /
disk=91% /data
net=eth0 up 1000 1000 2000
net=wlan0 down -1 0 0
garbage line without equals
"""


def test_ssh_output_parsing() -> None:
    tracker = ssh.RateTracker()
    reading = ssh.parse_output(SSH_OUTPUT, tracker, 1, now=0.0)
    # busy = 1 - (idle delta 100) / (total delta 200) -> 50%
    assert reading.cpu_percent == 50.0
    assert reading.ram_percent == 75.0
    assert reading.disk_percent == 91.0
    assert reading.uptime_seconds == 123456.78
    assert [(i.name, i.oper_status, i.speed_mbps) for i in reading.interfaces] == [("eth0", "up", 1000.0), ("wlan0", "down", None)]


def test_docker_parsing_and_url_validation() -> None:
    payload = [{"Id": "a" * 64, "Names": ["/web"], "Image": "nginx:1", "State": "running", "Status": "Up 2 hours"}]
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    containers = docker_api.collect("http://proxy:2375/", httpx.Client(transport=transport))
    assert (containers[0].container_id, containers[0].name, containers[0].state) == ("a" * 12, "web", "running")
    with pytest.raises(ValueError):
        docker_api.validate_url("file:///var/run/docker.sock")
    failing = httpx.MockTransport(lambda request: httpx.Response(500))
    with pytest.raises(RuntimeError):
        docker_api.collect("http://proxy:2375", httpx.Client(transport=failing))


def test_zabbix_collection_skips_stale_and_missing_values() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer tok"
        method = __import__("json").loads(request.content)["method"]
        if method == "hostinterface.get":
            return httpx.Response(200, json={"result": [{"hostid": "10"}]})
        return httpx.Response(200, json={"result": [
            {"key_": "system.cpu.util", "lastvalue": "12.5", "lastclock": "1000"},
            {"key_": "vm.memory.utilization", "lastvalue": "60", "lastclock": "100"},  # stale
        ]})

    values = zabbix.collect("http://zbx", "tok", "10.0.0.5", client=httpx.Client(transport=httpx.MockTransport(handler)), now=1100.0)
    assert values == {MetricName.CPU_PERCENT: 12.5}


def test_zabbix_unknown_host_is_an_error() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"result": []}))
    with pytest.raises(RuntimeError, match="No Zabbix host"):
        zabbix.collect("http://zbx", "tok", "10.0.0.9", client=httpx.Client(transport=transport))
