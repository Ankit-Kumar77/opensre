"""Load validated DNS scope from configuration or the integration store."""

import os
from typing import Any

from config.constants.dns import (
    DNS_EXPECTED_ENV,
    DNS_HOSTNAME_ENV,
    DNS_RECORD_TYPE_ENV,
    DNS_RESOLVERS_ENV,
)
from integrations.dns.config import DNSConfig


def classify(
    credentials: dict[str, Any], record_id: str
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        cfg = DNSConfig.parse(credentials)
    except ValueError:
        return None, None
    return {
        "hostname": cfg.name,
        "resolvers": ",".join(cfg.resolvers),
        "record_type": cfg.record_type,
        "expected": ",".join(cfg.expected),
        "integration_id": record_id,
    }, "dns"


def from_environment() -> dict[str, Any] | None:
    if not os.getenv(DNS_HOSTNAME_ENV):
        return None
    settings = {
        "hostname": os.getenv(DNS_HOSTNAME_ENV),
        "resolvers": os.getenv(DNS_RESOLVERS_ENV),
        "record_type": os.getenv(DNS_RECORD_TYPE_ENV, ""),
        "expected": os.getenv(DNS_EXPECTED_ENV, ""),
    }
    return settings if classify(settings, "")[0] else None
