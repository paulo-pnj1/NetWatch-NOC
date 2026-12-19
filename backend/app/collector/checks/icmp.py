import ipaddress
import re
import subprocess
from dataclasses import dataclass

LOSS = re.compile(r"(\d+) packets transmitted, (\d+) (?:packets )?received.*?([\d.]+)% packet loss")
RTT = re.compile(r"= [\d.]+/([\d.]+)/[\d.]+")


@dataclass(frozen=True)
class PingResult:
    sent: int
    received: int
    loss_percent: float
    avg_ms: float | None

    @property
    def reachable(self) -> bool:
        return self.received > 0


def parse_ping(output: str) -> PingResult | None:
    loss = LOSS.search(output)
    if not loss:
        return None
    rtt = RTT.search(output)
    return PingResult(int(loss[1]), int(loss[2]), float(loss[3]), float(rtt[1]) if rtt else None)


def ping(address: str, count: int = 3, timeout_seconds: int = 1) -> PingResult:
    """Send ICMP echo requests with the system ping (iputils)."""
    ip = ipaddress.ip_address(address)  # validates the value before it reaches the command line
    command = ["ping", "-n", "-q", "-c", str(count), "-W", str(timeout_seconds), "-i", "0.3"]
    if ip.version == 6:
        command.append("-6")
    command += ["--", str(ip)]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=count * (timeout_seconds + 1) + 3, check=False
        )
    except FileNotFoundError as error:
        raise RuntimeError("the 'ping' command is not installed") from error
    except subprocess.TimeoutExpired:
        return PingResult(count, 0, 100.0, None)
    result = parse_ping(completed.stdout)
    if result is None:
        # e.g. "Operation not permitted": missing CAP_NET_RAW. Not the same as an unreachable host.
        raise RuntimeError(f"ping failed: {(completed.stderr or completed.stdout).strip()[:200]}")
    return result
