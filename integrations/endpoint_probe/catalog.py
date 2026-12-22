"""Use the same validated endpoint for environment and stored settings."""

import os
from typing import Any

from config.constants.endpoint_probe import ENDPOINT_PROBE_IP_ENV, ENDPOINT_PROBE_URL_ENV
from integrations.endpoint_probe.config import EndpointConfig


def classify(
    credentials: dict[str, Any], record_id: str
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        cfg = EndpointConfig.parse(credentials)
    except ValueError:
        return None, None
    return {
        "url": credentials["url"],
        "address": cfg.address,
        "integration_id": record_id,
    }, "endpoint_probe"


def from_environment() -> dict[str, Any] | None:
    if not os.getenv(ENDPOINT_PROBE_URL_ENV):
        return None
    settings = {
        "url": os.getenv(ENDPOINT_PROBE_URL_ENV),
        "address": os.getenv(ENDPOINT_PROBE_IP_ENV, ""),
    }
    return settings if classify(settings, "")[0] else None
