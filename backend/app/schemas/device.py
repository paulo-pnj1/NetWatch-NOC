from datetime import datetime
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel, ConfigDict, Field, IPvAnyAddress, StringConstraints, field_validator, model_validator,
)

from app.collector.checks.docker_api import validate_url
from app.models.enums import (
    CheckType, DataSource, DeviceStatus, DeviceType, ServiceStatus, Severity, SimulatedFault,
)

Text100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Port = Annotated[int, Field(ge=1, le=65535)]


def reject_zone_id(value):
    if value is not None and "%" in str(value):
        raise ValueError("IPv6 zone identifiers are not supported")
    return value


class CheckConfig(BaseModel):
    """Non-secret settings for optional checks. Credentials are environment variables."""

    model_config = ConfigDict(extra="forbid")
    ssh_port: Port | None = None
    ssh_username: Annotated[str, StringConstraints(pattern=r"^[a-z_][a-z0-9_-]{0,31}$")] | None = None
    snmp_port: Port | None = None
    docker_url: str | None = None
    zabbix_disk_key: Annotated[str, StringConstraints(max_length=100)] | None = None

    @field_validator("docker_url")
    @classmethod
    def valid_docker_url(cls, value: str | None) -> str | None:
        return validate_url(value) if value else value


class DeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Text100
    ip_address: IPvAnyAddress
    device_type: DeviceType
    operating_system: Text100 | None = None
    location: Text100 | None = None
    data_source: DataSource  # no default: every device must be declared real or simulated
    monitoring_enabled: bool = True
    checks: list[CheckType] = []
    check_config: CheckConfig = CheckConfig()

    _zone = field_validator("ip_address")(reject_zone_id)

    @model_validator(mode="after")
    def simulated_devices_have_no_real_checks(self) -> Self:
        if self.data_source == DataSource.SIMULATED and (self.checks or self.check_config.model_fields_set):
            raise ValueError("Simulated devices cannot have real checks")
        return self


class DeviceUpdate(BaseModel):
    """Partial update. The data source of a device can never be changed."""

    model_config = ConfigDict(extra="forbid")

    name: Text100 | None = None
    ip_address: IPvAnyAddress | None = None
    device_type: DeviceType | None = None
    operating_system: Text100 | None = None
    location: Text100 | None = None
    monitoring_enabled: bool | None = None
    checks: list[CheckType] | None = None
    check_config: CheckConfig | None = None

    _zone = field_validator("ip_address")(reject_zone_id)

    @model_validator(mode="after")
    def required_fields_cannot_be_cleared(self) -> Self:
        for field in ("name", "ip_address", "device_type", "monitoring_enabled", "checks", "check_config"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    ip_address: IPvAnyAddress
    device_type: DeviceType
    operating_system: str | None
    location: str | None
    data_source: DataSource
    monitoring_enabled: bool
    status: DeviceStatus
    last_checked_at: datetime | None
    checks: list[str]
    check_config: dict[str, Any]
    check_status: dict[str, Any]
    simulated_fault: SimulatedFault | None
    # Latest values; null when nothing recent has been measured.
    cpu_percent: float | None = None
    ram_percent: float | None = None
    disk_percent: float | None = None
    latency_ms: float | None = None
    packet_loss_percent: float | None = None
    uptime_seconds: float | None = None
    worst_severity: Severity | None = None  # most severe unresolved incident
    created_at: datetime
    updated_at: datetime


class DevicePage(BaseModel):
    total: int
    items: list[DeviceRead]


class ServiceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9._-]{1,30}$")]
    port: Port


class ServiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    port: int
    status: ServiceStatus
    last_checked_at: datetime | None


class InterfaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    if_index: int
    name: str
    oper_status: str
    speed_mbps: float | None
    in_bps: float | None
    out_bps: float | None
    updated_at: datetime


class ContainerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    container_id: str
    name: str
    image: str
    state: str
    status_text: str
