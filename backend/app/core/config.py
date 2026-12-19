from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    """Runtime configuration, read exclusively from environment variables."""

    # Database
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "netwatch"
    db_user: str = "netwatch"
    db_password: SecretStr

    # Authentication
    jwt_secret: SecretStr
    session_minutes: int = 60
    cookie_secure: bool = False  # set true when served over HTTPS
    allowed_origins: str = ""  # extra WebSocket origins, comma separated
    admin_username: str = "admin"
    admin_password: SecretStr | None = None  # only used to create the first user
    max_login_attempts: int = 5
    lockout_minutes: int = 5

    # Collector
    check_interval_seconds: int = 15
    failure_threshold: int = 2  # consecutive failed ICMP checks before a device is offline
    ping_count: int = 3
    metrics_retention_days: int = 7
    snmp_community: SecretStr | None = None
    ssh_key_file: str = "/run/secrets/ssh_key"
    ssh_key_passphrase: SecretStr | None = None
    ssh_known_hosts: str = "/run/secrets/known_hosts"
    zabbix_url: str | None = None
    zabbix_token: SecretStr | None = None

    # Notifications
    notify_min_severity: str = "high"
    notify_simulated: bool = False
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None
    smtp_to: str | None = None  # comma separated
    smtp_starttls: bool = True

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_is_long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return value

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )

    @property
    def origin_allowlist(self) -> set[str]:
        return {o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
