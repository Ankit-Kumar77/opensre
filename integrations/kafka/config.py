"""Validated broker settings shared by catalog, verification and tools."""

from __future__ import annotations

import os
from typing import Any

from pydantic import Field, field_validator

from config.constants.kafka import (
    KAFKA_BOOTSTRAP_SERVERS_ENV,
    KAFKA_SASL_MECHANISM_ENV,
    KAFKA_SASL_PASSWORD_ENV,
    KAFKA_SASL_USERNAME_ENV,
    KAFKA_SECURITY_PROTOCOL_ENV,
)
from config.llm_credentials import resolve_env_credential
from config.strict_config import StrictConfigModel

DEFAULT_KAFKA_SECURITY_PROTOCOL = "PLAINTEXT"
DEFAULT_KAFKA_TIMEOUT_SECONDS = 10.0
DEFAULT_KAFKA_MAX_RESULTS = 50


class KafkaConfig(StrictConfigModel):
    """Normalized Kafka connection settings."""

    bootstrap_servers: str = ""
    security_protocol: str = DEFAULT_KAFKA_SECURITY_PROTOCOL
    sasl_mechanism: str = ""
    sasl_username: str = ""
    sasl_password: str = ""
    timeout_seconds: float = Field(default=DEFAULT_KAFKA_TIMEOUT_SECONDS, gt=0)
    max_results: int = Field(default=DEFAULT_KAFKA_MAX_RESULTS, gt=0, le=200)
    integration_id: str = ""

    @field_validator("bootstrap_servers", mode="before")
    @classmethod
    def _normalize_bootstrap_servers(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("security_protocol", mode="before")
    @classmethod
    def _normalize_security_protocol(cls, value: Any) -> str:
        normalized = str(value or DEFAULT_KAFKA_SECURITY_PROTOCOL).strip().upper()
        return normalized or DEFAULT_KAFKA_SECURITY_PROTOCOL

    @property
    def is_configured(self) -> bool:
        return bool(self.bootstrap_servers)


def build_kafka_config(raw: dict[str, Any] | None) -> KafkaConfig:
    """Build a normalized Kafka config object from env/store data."""
    return KafkaConfig.model_validate(raw or {})


def kafka_config_from_env() -> KafkaConfig | None:
    """Load a Kafka config from env vars."""
    bootstrap_servers = os.getenv(KAFKA_BOOTSTRAP_SERVERS_ENV, "").strip()
    if not bootstrap_servers:
        return None
    return build_kafka_config(
        {
            "bootstrap_servers": bootstrap_servers,
            "security_protocol": os.getenv(
                KAFKA_SECURITY_PROTOCOL_ENV, DEFAULT_KAFKA_SECURITY_PROTOCOL
            ).strip(),
            "sasl_mechanism": os.getenv(KAFKA_SASL_MECHANISM_ENV, "").strip(),
            "sasl_username": os.getenv(KAFKA_SASL_USERNAME_ENV, "").strip(),
            "sasl_password": resolve_env_credential(KAFKA_SASL_PASSWORD_ENV) or "",
        }
    )


def classify(credentials: dict[str, Any], record_id: str) -> tuple[KafkaConfig | None, str | None]:
    try:
        config = build_kafka_config({**credentials, "integration_id": record_id})
    except ValueError:
        return None, None
    if not config.is_configured:
        return None, None
    return config, "kafka"
