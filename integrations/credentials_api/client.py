"""Validation contracts for local integration secrets."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, field_validator


class CredentialsApiError(RuntimeError):
    """Raised with a generic message when local credential validation fails."""


class IntegrationInstanceV2(BaseModel):
    """One strictly validated integration-store v2 instance."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    tags: dict[str, str]
    credentials: dict[str, JsonValue]

    @field_validator("name")
    @classmethod
    def _name_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value


class IntegrationRecordV2(BaseModel):
    """One strictly validated integration-store v2 record."""

    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1)
    service: str = Field(min_length=1)
    status: str = Field(min_length=1)
    instances: list[IntegrationInstanceV2]

    @field_validator("id", "service", "status")
    @classmethod
    def _field_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("field must not be blank")
        return value


class IntegrationStoreV2(BaseModel):
    """Version-two payload for the local integration store."""

    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[2]
    integrations: list[IntegrationRecordV2]

    def as_store_data(self) -> dict[str, Any]:
        """Return JSON-compatible data suitable for ``integrations.store``."""
        return self.model_dump(mode="json")


def validate_integration_store_v2(payload: object) -> IntegrationStoreV2:
    """Validate local integration data without exposing credentials."""
    try:
        return IntegrationStoreV2.model_validate(payload)
    except ValidationError:
        raise CredentialsApiError("Received an invalid credential set") from None
