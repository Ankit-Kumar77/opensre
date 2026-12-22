"""Requires an explicitly configured live DNS diagnostic target."""

import os

import pytest

from config.constants.dns import DNS_HOSTNAME_ENV, DNS_RESOLVERS_ENV
from core import execute_tool_calls
from core.llm.types import ToolCall
from integrations.catalog import classify_integrations, load_env_integrations
from tools.registry import get_registered_tool


def test_live_dns_read() -> None:
    if not os.getenv(DNS_HOSTNAME_ENV) or not os.getenv(DNS_RESOLVERS_ENV):
        pytest.skip("Set DNS_HOSTNAME and DNS_RESOLVERS for the live check.")
    resolved = classify_integrations(
        [record for record in load_env_integrations() if record["service"] == "dns"]
    )
    tool = get_registered_tool("dns_lookup")
    assert tool and tool.is_available(resolved)
    result = execute_tool_calls([ToolCall("probe", tool.name, {})], [tool], resolved)[0]
    if result.is_error or not result.details.get("available"):
        pytest.fail("Live DNS query failed.")
    assert result.details["checks"] and not result.details["partial"]
