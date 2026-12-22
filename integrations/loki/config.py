"""Validate fixed stream boundaries independently of model-supplied filters."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from config.constants.loki import (
    LOKI_LABELS_ENV,
    LOKI_TENANT_ID_ENV,
    LOKI_TOKEN_ENV,
    LOKI_URL_ENV,
    LOKI_USERNAME_ENV,
)
from config.llm_credentials import resolve_env_credential
from integrations.metrics_endpoint import MetricsEndpoint


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    labels = dict(pairs)
    if len(labels) != len(pairs):
        raise ValueError
    return labels


def _value(value: object) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_./:-]{1,128}", value))


@dataclass(frozen=True, slots=True, repr=False)
class LokiConfig:
    base_url: str
    labels: tuple[tuple[str, str], ...]
    token: str
    username: str
    tenant_id: str

    @classmethod
    def parse(cls, settings: dict[str, Any]) -> LokiConfig:
        if not isinstance(settings, dict):
            raise ValueError("Expected Loki settings.")
        raw = settings.get("labels")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw, object_pairs_hook=_unique)
            except (ValueError, RecursionError):
                raise ValueError("Use a JSON object with distinct Loki labels.") from None
        if (
            not isinstance(raw, dict)
            or not 1 <= len(raw) <= 10
            or any(
                not isinstance(k, str)
                or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,63}", k)
                or k.startswith("__")
                or not _value(v)
                for k, v in raw.items()
            )
        ):
            raise ValueError("Set 1 to 10 fixed, nonempty exact Loki labels.")
        token = settings.get("token", "")
        username = settings.get("username", "")
        tenant = settings.get("tenant_id", "")
        if (
            not isinstance(token, str)
            or not isinstance(username, str)
            or not isinstance(tenant, str)
        ):
            raise ValueError("Invalid Loki credential format.")
        endpoint = MetricsEndpoint.parse(
            {"base_url": settings.get("base_url"), "bearer_token": token}
        )
        if username and (not token or not re.fullmatch(r"[A-Za-z0-9_@.-]{1,128}", username)):
            raise ValueError("Loki Basic authentication requires a username and token.")
        if tenant and (not re.fullmatch(r"[A-Za-z0-9_.-]{1,150}", tenant) or tenant in (".", "..")):
            raise ValueError("Use one Loki tenant ID.")
        return cls(endpoint.base_url, tuple(sorted(raw.items())), token, username, tenant)

    def selectors(self, service_name: str, namespace: str, pod: str) -> dict[str, str]:
        labels = dict(self.labels)
        for key, value in (("service_name", service_name), ("namespace", namespace), ("pod", pod)):
            if value == "":
                continue
            if not _value(value) or labels.get(key, value) != value:
                raise ValueError("Invalid or conflicting Loki label.")
            labels[key] = value
        return labels


def classify(
    credentials: dict[str, Any], record_id: str
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        cfg = LokiConfig.parse(credentials)
    except ValueError:
        return None, None
    return {
        "base_url": cfg.base_url,
        "labels": dict(cfg.labels),
        "token": cfg.token,
        "username": cfg.username,
        "tenant_id": cfg.tenant_id,
        "integration_id": record_id,
    }, "loki"


def from_environment() -> dict[str, Any] | None:
    url = os.getenv(LOKI_URL_ENV, "").strip()
    if not url:
        return None
    settings = {
        "base_url": url,
        "labels": os.getenv(LOKI_LABELS_ENV, ""),
        "tenant_id": os.getenv(LOKI_TENANT_ID_ENV, "").strip(),
        "username": os.getenv(LOKI_USERNAME_ENV, "").strip(),
        "token": resolve_env_credential(LOKI_TOKEN_ENV) or "",
    }
    return settings if classify(settings, "")[0] else None
