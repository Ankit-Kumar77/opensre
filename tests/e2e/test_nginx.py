"""Live read only. Requires NGINX_URL for an approved NGINX exporter."""

import os

import pytest

from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from core import execute_tool_calls
from core.llm.types import ToolCall
from integrations.catalog import classify_integrations, load_env_integrations
from tools.registry import get_registered_tool


def test_live_nginx_read() -> None:
    if not os.getenv(METRICS_ENDPOINTS["nginx"][0]):
        pytest.skip("Set NGINX_URL to run a live NGINX exporter read.")
    resolved = classify_integrations(
        [record for record in load_env_integrations() if record["service"] == "nginx"]
    )
    tool = get_registered_tool("nginx_metrics")
    assert tool and tool.is_available(resolved)
    result = execute_tool_calls([ToolCall("probe", tool.name, {})], [tool], resolved)[0]
    if result.is_error or not result.details.get("available"):
        pytest.fail("Live NGINX exporter read failed. Check credentials and exporter path.")
    assert not result.details["scrape_failed"]
    assert 0 < len(result.details["samples"]) <= 50
