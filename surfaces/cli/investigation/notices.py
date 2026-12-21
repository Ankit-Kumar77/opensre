"""Operator-selected report receipts. Never give outbound tools to the agent."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from integrations import slack, smtp
from surfaces.cli.investigation.scope import ScopeError

Sender = Callable[[str], bool]


def destinations(channels: tuple[str, ...], catalog: dict[str, Any]) -> dict[str, Sender]:
    """Reject ambiguous destinations before starting the watcher."""
    providers = {
        "slack": ("slack", slack.incident_notice_sender),
        "email": ("smtp", smtp.incident_notice_sender),
    }
    senders = {}
    for channel in channels:
        service, prepare = providers[channel]
        if f"_all_{service}_instances" in catalog:
            raise ScopeError(f"Watch requires a single default {service} destination.")
        try:
            senders[channel] = prepare(catalog.get(service))
        except ValueError:
            raise ScopeError(
                f"Configure a valid default {service} destination before using --notify {channel}."
            ) from None
    return senders


def notify(senders: dict[str, Sender], incident_id: str, alerts: int, reads: int) -> dict[str, str]:
    """A failed notice cannot invalidate a saved report or rerun a diagnosis."""
    text = f"OpenSRE saved incident {incident_id} ({alerts} alerts, {reads} diagnostic reads). Review with opensre incidents show {incident_id}."
    outcomes = {}
    for name, send in senders.items():
        try:
            sent = send(text)
        except Exception:
            sent = False
        outcomes[name] = "sent" if sent else "failed"
    return outcomes
