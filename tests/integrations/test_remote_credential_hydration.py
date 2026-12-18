"""Tests for local integration credential validation."""

from __future__ import annotations

import pytest

from integrations.credentials_api import (
    CredentialsApiError,
    validate_integration_store_v2,
)


def _valid_payload(api_key: str = "sandbox-secret") -> dict[str, object]:
    return {
        "version": 2,
        "integrations": [
            {
                "id": "grafana-1",
                "service": "grafana",
                "status": "active",
                "instances": [
                    {
                        "name": "sandbox",
                        "tags": {"env": "test"},
                        "credentials": {
                            "endpoint": "https://stub.invalid",
                            "api_key": api_key,
                        },
                    }
                ],
            }
        ],
    }


@pytest.mark.parametrize(
    "payload",
    [
        {"version": 1, "integrations": []},
        {"version": 2, "integrations": [], "unexpected": True},
        {
            "version": 2,
            "integrations": [
                {
                    "id": "grafana-1",
                    "service": "grafana",
                    "status": "active",
                    "instances": [{"name": "default", "tags": {}, "credentials": []}],
                }
            ],
        },
    ],
)
def test_strict_validation_rejects_non_v2_shapes(payload: object) -> None:
    with pytest.raises(CredentialsApiError, match="invalid credential set"):
        validate_integration_store_v2(payload)


def test_validation_error_does_not_include_credential_values() -> None:
    secret = "must-not-appear"
    payload = _valid_payload(secret)
    integration = payload["integrations"]
    assert isinstance(integration, list)
    record = integration[0]
    assert isinstance(record, dict)
    record["unexpected"] = secret

    with pytest.raises(CredentialsApiError) as exc_info:
        validate_integration_store_v2(payload)

    assert secret not in str(exc_info.value)
