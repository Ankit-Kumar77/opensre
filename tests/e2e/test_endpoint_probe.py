"""Requires an explicitly configured live endpoint diagnostic target."""

import os

import pytest

from config.constants.endpoint_probe import ENDPOINT_PROBE_URL_ENV
from core import execute_tool_calls
from core.llm.types import ToolCall
from integrations.catalog import classify_integrations, load_env_integrations
from tools.registry import get_registered_tool


def test_live_endpoint_probe_read() -> None:
    if not os.getenv(ENDPOINT_PROBE_URL_ENV):
        pytest.skip("Set ENDPOINT_PROBE_URL and any required ENDPOINT_PROBE_IP for the live check.")
    resolved = classify_integrations(
        [record for record in load_env_integrations() if record["service"] == "endpoint_probe"]
    )
    tool = get_registered_tool("endpoint_check")
    assert tool and tool.is_available(resolved)
    result = execute_tool_calls([ToolCall("probe", tool.name, {})], [tool], resolved)[0]
    if result.is_error or not result.details.get("available"):
        pytest.fail("Live endpoint query failed.")
    assert result.details["checks"][0]["status"] == "completed"
