from enum import StrEnum


class DataSource(StrEnum):
    REAL = "real"
    SIMULATED = "simulated"


class DeviceType(StrEnum):
    ROUTER = "router"
    SWITCH = "switch"
    FIREWALL = "firewall"
    LINUX_SERVER = "linux_server"
    WINDOWS_SERVER = "windows_server"
    DOCKER_HOST = "docker_host"
    WORKSTATION = "workstation"


class DeviceStatus(StrEnum):
    UNKNOWN = "unknown"
    ONLINE = "online"
    OFFLINE = "offline"


class CheckType(StrEnum):
    """Optional checks. ICMP is always performed for every real device."""

    SNMP = "snmp"
    SSH = "ssh"
    DOCKER = "docker"
    ZABBIX = "zabbix"


class SimulatedFault(StrEnum):
    DOWN = "down"
    CPU_HIGH = "cpu_high"
    RAM_HIGH = "ram_high"
    DISK_HIGH = "disk_high"
    HIGH_LATENCY = "high_latency"
    PACKET_LOSS = "packet_loss"
    SERVICE_DOWN = "service_down"


class MetricName(StrEnum):
    CPU_PERCENT = "cpu_percent"
    RAM_PERCENT = "ram_percent"
    DISK_PERCENT = "disk_percent"
    LATENCY_MS = "latency_ms"
    PACKET_LOSS_PERCENT = "packet_loss_percent"
    TRAFFIC_IN_BPS = "traffic_in_bps"
    TRAFFIC_OUT_BPS = "traffic_out_bps"
    BANDWIDTH_PERCENT = "bandwidth_percent"
    UPTIME_SECONDS = "uptime_seconds"
    ICMP_UP = "icmp_up"
    CONTAINERS_RUNNING = "containers_running"
    CONTAINERS_TOTAL = "containers_total"


class ServiceStatus(StrEnum):
    UNKNOWN = "unknown"
    UP = "up"
    DOWN = "down"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFORMATIONAL = "informational"


SEVERITY_ORDER = [s.value for s in Severity]  # most severe first


class IncidentStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class AlertStatus(StrEnum):
    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class Role(StrEnum):
    ADMINISTRATOR = "administrator"
    OPERATOR = "operator"
