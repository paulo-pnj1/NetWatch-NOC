from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Setting

DEFAULTS = {
    "cpu_percent_threshold": 90.0,
    "ram_percent_threshold": 90.0,
    "disk_percent_threshold": 90.0,
    "latency_ms_threshold": 150.0,
    "packet_loss_percent_threshold": 5.0,
}


@dataclass(frozen=True)
class Thresholds:
    cpu_percent: float
    ram_percent: float
    disk_percent: float
    latency_ms: float
    packet_loss_percent: float


def load_thresholds(session: Session) -> Thresholds:
    stored = dict(session.execute(select(Setting.key, Setting.value)).all())
    values = {key: stored.get(key, default) for key, default in DEFAULTS.items()}
    return Thresholds(
        cpu_percent=values["cpu_percent_threshold"],
        ram_percent=values["ram_percent_threshold"],
        disk_percent=values["disk_percent_threshold"],
        latency_ms=values["latency_ms_threshold"],
        packet_loss_percent=values["packet_loss_percent_threshold"],
    )


def save_thresholds(session: Session, values: dict[str, float]) -> None:
    for key, value in values.items():
        if key not in DEFAULTS:
            raise KeyError(key)
        row = session.get(Setting, key)
        if row is None:
            session.add(Setting(key=key, value=value))
        else:
            row.value = value
