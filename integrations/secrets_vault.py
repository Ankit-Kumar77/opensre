"""Load local integration credentials from a Secrets Manager v2 payload."""

from __future__ import annotations

import json
from typing import Any

from integrations.credentials_api import (
    CredentialsApiError,
    IntegrationStoreV2,
    validate_integration_store_v2,
)
from integrations.store import replace_integrations


class IntegrationsSecretError(RuntimeError):
    """Raised with a generic message when the integrations secret is unusable."""


def parse_integrations_secret(secret_string: str) -> IntegrationStoreV2:
    """Validate one Secrets Manager payload without touching the local store."""
    if not secret_string.strip():
        raise IntegrationsSecretError("Integrations secret is empty")
    try:
        payload = json.loads(secret_string)
    except ValueError:
        raise IntegrationsSecretError("Integrations secret is not valid JSON") from None
    try:
        return validate_integration_store_v2(payload)
    except CredentialsApiError:
        raise IntegrationsSecretError("Integrations secret is not a valid credential set") from None


def hydrate_integration_store_from_secret(secret_string: str) -> IntegrationStoreV2:
    """Validate the secret and atomically materialize the local v2 store."""
    validated = parse_integrations_secret(secret_string)
    integrations: Any = validated.as_store_data()["integrations"]
    if not isinstance(integrations, list):
        raise IntegrationsSecretError("Integrations secret is not a valid credential set")
    replace_integrations(integrations)
    return validated


__all__ = [
    "IntegrationsSecretError",
    "hydrate_integration_store_from_secret",
    "parse_integrations_secret",
]
