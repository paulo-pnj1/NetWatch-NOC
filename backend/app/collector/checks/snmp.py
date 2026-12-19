"""SNMP v2c collection through net-snmp command line tools."""

import subprocess
import time
from dataclasses import dataclass, field

from app.collector.results import InterfaceReading

OID_UPTIME = "1.3.6.1.2.1.1.3.0"
OID_IF_DESCR = "1.3.6.1.2.1.2.2.1.2"
OID_IF_OPER = "1.3.6.1.2.1.2.2.1.8"
OID_IF_SPEED = "1.3.6.1.2.1.31.1.1.1.15"  # ifHighSpeed, Mbit/s
OID_IF_IN = "1.3.6.1.2.1.31.1.1.1.6"  # ifHCInOctets
OID_IF_OUT = "1.3.6.1.2.1.31.1.1.1.10"  # ifHCOutOctets

OPER_NAMES = {"1": "up", "2": "down", "3": "testing", "4": "unknown", "5": "dormant",
              "6": "notPresent", "7": "lowerLayerDown"}


def parse_walk(output: str) -> dict[str, str]:
    """Parse `snmpwalk -On -Oq` output into {oid: value}."""
    values: dict[str, str] = {}
    for line in output.splitlines():
        oid, _, value = line.strip().partition(" ")
        if oid.startswith(".") and value:
            values[oid.lstrip(".")] = value.strip().strip('"')
    return values


def table(values: dict[str, str], base: str) -> dict[int, str]:
    prefix = base + "."
    return {int(oid[len(prefix):]): v for oid, v in values.items()
            if oid.startswith(prefix) and oid[len(prefix):].isdigit()}


def normalise_status(value: str) -> str:
    value = value.split("(")[0] if "(" in value else value
    return OPER_NAMES.get(value, value)


class RateTracker:
    """Turns ever-increasing octet counters into bits per second."""

    def __init__(self) -> None:
        self._last: dict[tuple, tuple[float, int]] = {}

    def rate(self, key: tuple, counter: int, now: float | None = None) -> float | None:
        now = time.monotonic() if now is None else now
        previous = self._last.get(key)
        self._last[key] = (now, counter)
        if previous is None:
            return None
        elapsed = now - previous[0]
        delta = counter - previous[1]
        if elapsed <= 0 or delta < 0:  # counter reset or device reboot
            return None
        return delta * 8 / elapsed


@dataclass
class SnmpReading:
    uptime_seconds: float | None
    interfaces: list[InterfaceReading] = field(default_factory=list)


def build_reading(
    uptime_output: str, tables: dict[str, dict[str, str]], tracker: RateTracker, device_id: int,
    now: float | None = None,
) -> SnmpReading:
    uptime = parse_walk(uptime_output).get(OID_UPTIME)
    uptime_seconds = int(uptime) / 100 if uptime and uptime.isdigit() else None
    descr = table(tables["descr"], OID_IF_DESCR)
    oper = table(tables["oper"], OID_IF_OPER)
    speed = table(tables["speed"], OID_IF_SPEED)
    octets_in = table(tables["in"], OID_IF_IN)
    octets_out = table(tables["out"], OID_IF_OUT)
    interfaces = []
    for index in sorted(descr):
        in_bps = tracker.rate((device_id, index, "in"), int(octets_in[index]), now) if index in octets_in and octets_in[index].isdigit() else None
        out_bps = tracker.rate((device_id, index, "out"), int(octets_out[index]), now) if index in octets_out and octets_out[index].isdigit() else None
        mbps = float(speed[index]) if index in speed and speed[index].isdigit() and int(speed[index]) > 0 else None
        interfaces.append(InterfaceReading(index, descr[index], normalise_status(oper.get(index, "unknown")), mbps, in_bps, out_bps))
    return SnmpReading(uptime_seconds, interfaces)


def _run(tool: str, host: str, port: int, community: str, oids: list[str], timeout: int) -> str:
    command = [tool, "-v2c", "-c", community, "-On", "-Oq", "-Ot", "-t", str(timeout), "-r", "1",
               f"udp:{host}:{port}" if ":" not in host else f"udp6:[{host}]:{port}", *oids]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout * 3 + 5, check=False)
    except FileNotFoundError as error:
        raise RuntimeError("net-snmp tools are not installed") from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("SNMP request timed out") from error
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout).strip().splitlines()
        raise RuntimeError(f"SNMP error: {message[-1][:150] if message else 'no response'}")
    return completed.stdout


def collect(host: str, port: int, community: str, tracker: RateTracker, device_id: int, timeout: int = 2) -> SnmpReading:
    uptime = _run("snmpget", host, port, community, [OID_UPTIME], timeout)
    tables = {
        key: _run("snmpwalk", host, port, community, [oid], timeout)
        for key, oid in (("descr", OID_IF_DESCR), ("oper", OID_IF_OPER), ("speed", OID_IF_SPEED),
                         ("in", OID_IF_IN), ("out", OID_IF_OUT))
    }
    return build_reading(uptime, {k: parse_walk(v) for k, v in tables.items()}, tracker, device_id)
