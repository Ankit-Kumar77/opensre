"""SMTP delivery helper for email notifications."""

from __future__ import annotations

import logging
import smtplib
import ssl
from collections.abc import Callable
from contextlib import suppress
from email.message import EmailMessage
from typing import Any

from integrations.config_models import SMTPIntegrationConfig

logger = logging.getLogger(__name__)


def _connect_client(
    config: dict[str, Any], *, context: ssl.SSLContext | None = None
) -> smtplib.SMTP:
    host = str(config.get("host") or "").strip()
    port = int(config.get("port") or 587)
    security = str(config.get("security") or "starttls").strip().lower()
    username = str(config.get("username") or "").strip()
    password = str(config.get("password") or "")

    if security == "ssl":
        client: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
    else:
        client = smtplib.SMTP(host, port, timeout=15)
    try:
        client.ehlo()
        if security == "starttls":
            if context is None:
                client.starttls()
            else:
                client.starttls(context=context)
            client.ehlo()
        if username and password:
            client.login(username, password)
    except Exception:
        with suppress(Exception):
            client.close()
        raise
    return client


def verify_smtp_connection(config: dict[str, Any]) -> tuple[bool, str]:
    """Validate SMTP connectivity and optional authentication."""
    try:
        client = _connect_client(config)
    except Exception as exc:  # noqa: BLE001
        return False, f"SMTP connection failed: {exc}"
    try:
        client.noop()
    except Exception as exc:  # noqa: BLE001
        return False, f"SMTP NOOP failed: {exc}"
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001
            client.close()
    return True, "Connected to SMTP server successfully."


def send_smtp_report(
    *,
    report: str,
    subject: str,
    smtp_ctx: dict[str, Any],
    to_address: str = "",
    context: ssl.SSLContext | None = None,
) -> tuple[bool, str]:
    """Send a plain-text report via SMTP."""
    recipient = to_address.strip() or str(smtp_ctx.get("default_to") or "").strip()
    from_address = str(smtp_ctx.get("from_address") or "").strip()
    if not recipient:
        return False, "Missing recipient email address"
    if not from_address:
        return False, "Missing from_address"

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = from_address
    message["To"] = recipient
    message.set_content(report)

    try:
        client = _connect_client(smtp_ctx, context=context)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[smtp] connection failed: %s", exc)
        return False, type(exc).__name__
    try:
        client.send_message(message)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[smtp] send failed: %s", exc)
        return False, type(exc).__name__
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001
            client.close()
    return True, ""


def incident_notice_sender(config: object) -> Callable[[str], bool]:
    """Require a configured recipient and authenticated TLS for unattended notices."""
    cfg = SMTPIntegrationConfig.model_validate(config)
    if not cfg.default_to or cfg.security not in ("starttls", "ssl"):
        raise ValueError("Configure SMTP with a recipient and TLS.")
    context = ssl.create_default_context()
    settings = cfg.model_dump()

    def send(text: str) -> bool:
        sent, _ = send_smtp_report(
            report=text,
            subject="OpenSRE incident report available",
            smtp_ctx=settings,
            context=context,
        )
        return sent

    return send
