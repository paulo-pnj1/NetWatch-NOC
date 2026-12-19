from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamped, string_enum
from app.models.enums import (
    AlertStatus,
    DataSource,
    DeviceStatus,
    DeviceType,
    IncidentStatus,
    MetricName,
    Role,
    ServiceStatus,
    Severity,
    SimulatedFault,
)


def device_reference(ondelete: str, column: str = "device_id") -> ForeignKeyConstraint:
    """Reference a device and require the same data source as that device."""
    return ForeignKeyConstraint(
        [column, "data_source"], ["devices.id", "devices.data_source"], ondelete=ondelete
    )


class Device(Timestamped, Base):
    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("id", "data_source"),
        UniqueConstraint("name", "data_source"),
        UniqueConstraint("ip_address", "data_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    ip_address: Mapped[Any] = mapped_column(INET)
    device_type: Mapped[DeviceType] = mapped_column(string_enum(DeviceType))
    operating_system: Mapped[str | None] = mapped_column(String(100))
    location: Mapped[str | None] = mapped_column(String(100))
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    monitoring_enabled: Mapped[bool] = mapped_column(server_default=true())
    status: Mapped[DeviceStatus] = mapped_column(
        string_enum(DeviceStatus), server_default=DeviceStatus.UNKNOWN.value
    )
    last_checked_at: Mapped[datetime | None]
    # Optional checks beyond ICMP, e.g. ["snmp", "ssh"].
    checks: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    # Non-secret check settings (ports, user name, Docker URL). Secrets live in environment variables.
    check_config: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Per-check outcome of the last cycle: {"ssh": {"ok": false, "message": "..."}}
    check_status: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    consecutive_failures: Mapped[int] = mapped_column(server_default="0")
    simulated_fault: Mapped[SimulatedFault | None] = mapped_column(string_enum(SimulatedFault))


class Metric(Base):
    __tablename__ = "metrics"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    name: Mapped[MetricName] = mapped_column(string_enum(MetricName))
    value: Mapped[float]
    collected_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        device_reference("CASCADE"),
        Index(None, "device_id", "name", "collected_at"),
        Index(None, "collected_at"),
    )


class DeviceLink(Base):
    """A physical or logical connection between two devices of the same data source."""

    __tablename__ = "device_links"
    __table_args__ = (
        device_reference("CASCADE", "a_device_id"),
        device_reference("CASCADE", "b_device_id"),
        UniqueConstraint("a_device_id", "b_device_id"),
        CheckConstraint("a_device_id < b_device_id", name="ordered_pair"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    a_device_id: Mapped[int]
    b_device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    label: Mapped[str | None] = mapped_column(String(100))


class MonitoredService(Base):
    __tablename__ = "monitored_services"
    __table_args__ = (device_reference("CASCADE"), UniqueConstraint("device_id", "name"))

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    name: Mapped[str] = mapped_column(String(100))
    port: Mapped[int]
    status: Mapped[ServiceStatus] = mapped_column(
        string_enum(ServiceStatus), server_default=ServiceStatus.UNKNOWN.value
    )
    last_checked_at: Mapped[datetime | None]


class NetworkInterface(Base):
    __tablename__ = "network_interfaces"
    __table_args__ = (device_reference("CASCADE"), UniqueConstraint("device_id", "if_index"))

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    if_index: Mapped[int]
    name: Mapped[str] = mapped_column(String(100))
    oper_status: Mapped[str] = mapped_column(String(16))
    speed_mbps: Mapped[float | None]
    in_bps: Mapped[float | None]
    out_bps: Mapped[float | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Container(Base):
    __tablename__ = "containers"
    __table_args__ = (device_reference("CASCADE"), UniqueConstraint("device_id", "container_id"))

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    container_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    image: Mapped[str] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(32))
    status_text: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Incident(Timestamped, Base):
    __tablename__ = "incidents"
    # RESTRICT keeps incident history from disappearing with its device.
    __table_args__ = (
        device_reference("RESTRICT"),
        Index(None, "status", "severity"),
        # At most one unresolved incident per device and rule.
        Index(
            "uq_incidents_open_rule",
            "device_id",
            "rule",
            unique=True,
            postgresql_where=text("status <> 'resolved' AND rule IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    rule: Mapped[str | None] = mapped_column(String(50))  # null for manually created incidents
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[Severity] = mapped_column(string_enum(Severity))
    status: Mapped[IncidentStatus] = mapped_column(
        string_enum(IncidentStatus), server_default=IncidentStatus.OPEN.value
    )
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    opened_at: Mapped[datetime] = mapped_column(server_default=func.now())
    acknowledged_at: Mapped[datetime | None]
    acknowledged_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None]
    resolved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Alert(Timestamped, Base):
    __tablename__ = "alerts"
    __table_args__ = (device_reference("RESTRICT"), Index(None, "status", "severity"))

    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int]
    data_source: Mapped[DataSource] = mapped_column(string_enum(DataSource))
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"))
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[Severity] = mapped_column(string_enum(Severity))
    status: Mapped[AlertStatus] = mapped_column(
        string_enum(AlertStatus), server_default=AlertStatus.ACTIVE.value
    )
    acknowledged_at: Mapped[datetime | None]
    acknowledged_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None]
    resolved_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class User(Timestamped, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(string_enum(Role))
    is_active: Mapped[bool] = mapped_column(server_default=true())
    failed_attempts: Mapped[int] = mapped_column(server_default="0")
    locked_until: Mapped[datetime | None]


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    username: Mapped[str | None] = mapped_column(String(64))  # kept even if the user is deleted
    action: Mapped[str] = mapped_column(String(100))
    target_type: Mapped[str | None] = mapped_column(String(50))
    target_id: Mapped[int | None]
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
