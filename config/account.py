"""Compatibility contract for provider code in the standalone CLI.

The local application has no hosted account, storage or token exchange.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AccountLLMRoute:
    """Route shape expected by provider clients."""

    base_url: str
    model: str


def account_llm_route() -> AccountLLMRoute | None:
    """Defer to the operator's configured provider."""
    return None


def resolve_account_token() -> str:
    """Refuse account proxy access without reading any provider secrets."""
    raise RuntimeError("Hosted OpenSRE accounts are unavailable in the standalone CLI.")


__all__ = ["AccountLLMRoute", "account_llm_route", "resolve_account_token"]
