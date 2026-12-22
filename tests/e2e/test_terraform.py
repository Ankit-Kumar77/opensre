"""Requires an explicitly configured live Terraform plan export."""

import os

import pytest

from config.constants.terraform import TERRAFORM_PLAN_JSON_ENV
from core import execute_tool_calls
from core.llm.types import ToolCall
from integrations.catalog import classify_integrations, load_env_integrations
from tools.registry import get_registered_tool


def test_live_terraform_read() -> None:
    if not os.getenv(TERRAFORM_PLAN_JSON_ENV):
        pytest.skip("Set TERRAFORM_PLAN_JSON for the live check.")
    resolved = classify_integrations(
        [record for record in load_env_integrations() if record["service"] == "terraform"]
    )
    tool = get_registered_tool("terraform_plan_summary")
    assert tool and tool.is_available(resolved)
    result = execute_tool_calls([ToolCall("probe", tool.name, {})], [tool], resolved)[0]
    if result.is_error or not result.details.get("available"):
        pytest.fail("Live Terraform plan read failed.")
    assert result.details["terraform_plan"]["application_confirmed"] is False
