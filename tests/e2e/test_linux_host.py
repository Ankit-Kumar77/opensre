"""Live read only. Requires LINUX_HOST_URL for an approved Node Exporter."""

import os

import pytest

from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from core import execute_tool_calls
from core.llm.types import ToolCall
from integrations.catalog import classify_integrations, load_env_integrations
from tools.registry import get_registered_tool


def test_live_linux_host_read() -> None:
    if not os.getenv(METRICS_ENDPOINTS["linux_host"][0]):
        pytest.skip("Set LINUX_HOST_URL to run a live Node Exporter read.")
    resolved = classify_integrations(
        [record for record in load_env_integrations() if record["service"] == "linux_host"]
    )
    tool = get_registered_tool("linux_host_metrics")
    assert tool and tool.is_available(resolved)
    result = execute_tool_calls([ToolCall("probe", tool.name, {})], [tool], resolved)[0]
    if result.is_error or not result.details.get("available"):
        pytest.fail("Live Node Exporter read failed. Check credentials and selector.")
    assert 0 < len(result.details["samples"]) <= 50
