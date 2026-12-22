"""Live read only. Requires LOKI_URL and LOKI_LABELS for a dedicated test stream."""

import os

import pytest

from config.constants.loki import LOKI_LABELS_ENV, LOKI_URL_ENV
from core import execute_tool_calls
from core.llm.types import ToolCall
from integrations.catalog import classify_integrations, load_env_integrations
from tools.registry import get_registered_tool


def test_live_loki_read() -> None:
    if not os.getenv(LOKI_URL_ENV) or not os.getenv(LOKI_LABELS_ENV):
        pytest.skip("A dedicated live Loki endpoint and fixed labels are required.")
    resolved = classify_integrations(
        [record for record in load_env_integrations() if record["service"] == "loki"]
    )
    tool = get_registered_tool("loki_logs")
    assert tool and tool.is_available(resolved)
    result = execute_tool_calls(
        [ToolCall("probe", tool.name, {"minutes": 5, "limit": 1})], [tool], resolved
    )[0]
    if result.is_error or not result.details.get("available"):
        pytest.fail("Live Loki read failed. Check credentials and selector.")
    assert len(result.details["logs"]) <= 1
