"""Linux server metrics over SSH. The remote command is a fixed script: nothing user-supplied reaches it."""

from dataclasses import dataclass, field

import paramiko

from app.collector.checks.snmp import RateTracker
from app.collector.results import InterfaceReading

REMOTE_SCRIPT = r"""
export LC_ALL=C
echo "cpu_a=$(head -1 /proc/stat)"
sleep 1
echo "cpu_b=$(head -1 /proc/stat)"
grep -E '^(MemTotal|MemAvailable):' /proc/meminfo
echo "uptime=$(cut -d' ' -f1 /proc/uptime)"
df -Pl -x tmpfs -x devtmpfs -x squashfs -x overlay 2>/dev/null | tail -n +2 | while read fs blocks used avail cap mount; do echo "disk=$cap $mount"; done
for path in /sys/class/net/*; do
  name=$(basename "$path"); [ "$name" = lo ] && continue
  echo "net=$name $(cat "$path/operstate" 2>/dev/null) $(cat "$path/speed" 2>/dev/null || echo -1) $(cat "$path/statistics/rx_bytes" 2>/dev/null) $(cat "$path/statistics/tx_bytes" 2>/dev/null)"
done
"""


@dataclass
class SshReading:
    cpu_percent: float | None = None
    ram_percent: float | None = None
    disk_percent: float | None = None
    uptime_seconds: float | None = None
    interfaces: list[InterfaceReading] = field(default_factory=list)


def _cpu_times(line: str) -> tuple[float, float]:
    fields = [float(x) for x in line.split()[1:9]]  # user nice system idle iowait irq softirq steal
    idle = fields[3] + fields[4]
    return idle, sum(fields)


def parse_output(output: str, tracker: RateTracker, device_id: int, now: float | None = None) -> SshReading:
    reading = SshReading()
    cpu_a = cpu_b = None
    mem: dict[str, float] = {}
    disks: list[float] = []
    for line in output.splitlines():
        key, _, value = line.partition("=")
        try:
            if key == "cpu_a":
                cpu_a = _cpu_times(value)
            elif key == "cpu_b":
                cpu_b = _cpu_times(value)
            elif key == "uptime":
                reading.uptime_seconds = float(value)
            elif key == "disk":
                disks.append(float(value.split()[0].rstrip("%")))
            elif key == "net":
                name, state, speed, rx, tx = value.split()[:5]
                index = len(reading.interfaces) + 1
                reading.interfaces.append(InterfaceReading(
                    index, name, state,
                    float(speed) if speed.lstrip("-").isdigit() and int(speed) > 0 else None,
                    tracker.rate((device_id, name, "rx"), int(rx), now),
                    tracker.rate((device_id, name, "tx"), int(tx), now),
                ))
            elif line.startswith(("MemTotal:", "MemAvailable:")):
                mem[line.split(":")[0]] = float(line.split()[1])
        except (ValueError, IndexError):
            continue  # one malformed line must not discard the rest
    if cpu_a and cpu_b and cpu_b[1] > cpu_a[1]:
        busy = 1 - (cpu_b[0] - cpu_a[0]) / (cpu_b[1] - cpu_a[1])
        reading.cpu_percent = round(max(0.0, min(100.0, busy * 100)), 1)
    if mem.get("MemTotal") and "MemAvailable" in mem:
        reading.ram_percent = round(100 * (1 - mem["MemAvailable"] / mem["MemTotal"]), 1)
    if disks:
        reading.disk_percent = max(disks)
    return reading


def collect(
    host: str, port: int, username: str, key_file: str, known_hosts: str, passphrase: str | None,
    tracker: RateTracker, device_id: int,
) -> SshReading:
    client = paramiko.SSHClient()
    try:
        client.load_host_keys(known_hosts)
    except OSError as error:
        raise RuntimeError(f"known_hosts file not readable ({known_hosts}); host keys cannot be verified") from error
    client.set_missing_host_key_policy(paramiko.RejectPolicy())  # never trust an unknown host key
    try:
        client.connect(
            host, port=port, username=username, key_filename=key_file, passphrase=passphrase,
            look_for_keys=False, allow_agent=False, timeout=5, banner_timeout=5, auth_timeout=5,
        )
        stdin, stdout, _ = client.exec_command("sh -s", timeout=20)
        stdin.write(REMOTE_SCRIPT)
        stdin.channel.shutdown_write()
        output = stdout.read().decode("utf-8", "replace")
    except paramiko.SSHException as error:
        raise RuntimeError(f"SSH error: {type(error).__name__}: {str(error)[:120]}") from error
    except OSError as error:
        raise RuntimeError(f"SSH connection failed: {type(error).__name__}") from error
    finally:
        client.close()
    return parse_output(output, tracker, device_id)
