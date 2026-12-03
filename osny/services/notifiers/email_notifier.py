"""Real SMTP email adapter (never simulates successful delivery when unconfigured)."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Mapping, Any

logger = logging.getLogger(__name__)


@dataclass
class DeliveryResult:
    success: bool
    status: str  # 'sent' or 'failed'
    provider_name: str
    provider_message_id: str | None = None
    error_message: str | None = None


def send_emergency_email(
    *,
    to_email: str | None,
    subject: str,
    text_body: str,
    html_body: str,
    config: Mapping[str, Any],
) -> DeliveryResult:
    """Send an emergency alert email over SMTP. Fails honestly if SMTP is not configured."""
    smtp_host = str(config.get("SMTP_HOST") or "").strip()
    if not smtp_host:
        msg = "Email provider not configured (SMTP_HOST missing). Delivery not simulated."
        logger.warning("Email delivery skipped/failed for %s: %s", to_email, msg)
        return DeliveryResult(
            success=False,
            status="failed",
            provider_name="smtp_unconfigured",
            error_message=msg,
        )

    if not to_email or "@" not in to_email:
        return DeliveryResult(
            success=False,
            status="failed",
            provider_name="smtp",
            error_message="Recipient email address is missing or invalid.",
        )

    smtp_port = int(config.get("SMTP_PORT", 587))
    smtp_username = str(config.get("SMTP_USERNAME") or "").strip()
    smtp_password = str(config.get("SMTP_PASSWORD") or "")
    from_email = str(config.get("SMTP_FROM_EMAIL") or smtp_username or "alerts@osny.nyc").strip()
    use_tls = bool(config.get("SMTP_USE_TLS", True))
    use_ssl = bool(config.get("SMTP_USE_SSL", False))
    timeout = int(config.get("SMTP_TIMEOUT", 10))

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_email
    msg["To"] = to_email.strip()
    msg_id = make_msgid(domain="osny.nyc")
    msg["Message-ID"] = msg_id
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    try:
        if use_ssl:
            with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=timeout) as server:
                if smtp_username and smtp_password:
                    server.login(smtp_username, smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=timeout) as server:
                if use_tls:
                    server.starttls()
                if smtp_username and smtp_password:
                    server.login(smtp_username, smtp_password)
                server.send_message(msg)

        logger.info("Sent emergency email to %s via SMTP (%s:%s)", to_email, smtp_host, smtp_port)
        return DeliveryResult(
            success=True,
            status="sent",
            provider_name="smtp",
            provider_message_id=msg_id,
        )
    except (smtplib.SMTPException, OSError) as exc:
        logger.exception("SMTP error sending emergency email to %s", to_email)
        return DeliveryResult(
            success=False,
            status="failed",
            provider_name="smtp",
            error_message=f"SMTP delivery error: {exc}",
        )
