"""Telegram and email notifications. Channels without configuration are reported as pending."""

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

import httpx

from app.core.config import Settings, get_settings
from app.models.enums import SEVERITY_ORDER
from app.services.engine import NewAlert

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs contain the bot token


@dataclass(frozen=True)
class ChannelStatus:
    name: str
    configured: bool
    detail: str


def telegram_status(s: Settings) -> ChannelStatus:
    ok = bool(s.telegram_bot_token and s.telegram_chat_id)
    return ChannelStatus("telegram", ok, "Configured" if ok else
                         "Pending configuration: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID")


def email_status(s: Settings) -> ChannelStatus:
    ok = bool(s.smtp_host and s.smtp_from and s.smtp_to)
    return ChannelStatus("email", ok, "Configured" if ok else
                         "Pending configuration: set SMTP_HOST, SMTP_FROM and SMTP_TO")


def format_alert(alert: NewAlert) -> tuple[str, str]:
    label = "[SIMULATED] " if alert.data_source == "simulated" else ""
    subject = f"{label}[{alert.severity.upper()}] {alert.title}"
    body = f"{subject}\n\n{alert.description}\n\nDevice: {alert.device_name}\nData source: {alert.data_source}"
    return subject, body


def _send_telegram(s: Settings, text: str) -> None:
    url = f"https://api.telegram.org/bot{s.telegram_bot_token.get_secret_value()}/sendMessage"
    response = httpx.post(url, json={"chat_id": s.telegram_chat_id, "text": text}, timeout=10)
    response.raise_for_status()


def _send_email(s: Settings, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = s.smtp_from
    message["To"] = s.smtp_to
    message.set_content(body)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
        if s.smtp_starttls:
            smtp.starttls()
        if s.smtp_user and s.smtp_password:
            smtp.login(s.smtp_user, s.smtp_password.get_secret_value())
        smtp.send_message(message)


def send_message(subject: str, body: str) -> dict[str, str]:
    """Send to every configured channel. Returns per-channel results; never raises."""
    s = get_settings()
    results: dict[str, str] = {}
    for status, sender in (
        (telegram_status(s), lambda: _send_telegram(s, body)),
        (email_status(s), lambda: _send_email(s, subject, body)),
    ):
        if not status.configured:
            results[status.name] = "skipped: not configured"
            continue
        try:
            sender()
            results[status.name] = "sent"
        except Exception as error:  # delivery problems must never break monitoring
            logger.warning("%s notification failed: %s", status.name, type(error).__name__)
            results[status.name] = f"failed: {type(error).__name__}"
    return results


def should_notify(alert: NewAlert, s: Settings) -> bool:
    if alert.data_source == "simulated" and not s.notify_simulated:
        return False
    try:
        minimum = SEVERITY_ORDER.index(s.notify_min_severity.lower())
    except ValueError:
        minimum = SEVERITY_ORDER.index("high")
    return SEVERITY_ORDER.index(alert.severity) <= minimum


def notify_new_alerts(alerts: list[NewAlert]) -> None:
    s = get_settings()
    for alert in alerts:
        if should_notify(alert, s):
            subject, body = format_alert(alert)
            send_message(subject, body)
