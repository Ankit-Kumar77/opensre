"""Standalone command paths must work without the product account service."""

import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from surfaces.cli.app import cli


@pytest.mark.parametrize("command", ["setup", "onboard"])
def test_provider_onboarding_can_be_cancelled_without_launching_shell(
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    from surfaces.cli.wizard import flow

    monkeypatch.setattr(flow, "run_wizard", lambda: 1)
    result = CliRunner().invoke(cli, [command])
    assert result.exit_code == 1
    assert result.exception is not None and isinstance(result.exception, SystemExit)


def test_cli_ignores_product_login_and_org_vault_even_with_inherited_credentials(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from config.account import account_llm_route
    from config.constants.paths import _resolve_opensre_home
    from config.constants.repl_autonomy import AutoLevel
    from config.local_env import get_project_env_path
    from config.standalone import standalone_cli
    from core.llm.factory import resolve_llm_route
    from core.llm.internal.client_cache_key import current_llm_client_cache_key
    from infrastructure.harness_providers.integration_resolution import resolve_integrations
    from surfaces.interactive_shell.session.terminal_session import TerminalSession

    def unexpected(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Unexpected hosted account or integration access")

    for name in (
        "OPENSRE_HOME",
        "OPENSRE_PROJECT_ENV_PATH",
        "OPENSRE_NO_TELEMETRY",
        "OPENSRE_PROMPT_LOG_DISABLED",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: tmp_path))
    monkeypatch.setattr("config.local_env.INSTALLED_ENV_PATH", tmp_path / "local.env")
    monkeypatch.setattr(
        "infrastructure.harness_providers.integration_resolution.fetch_remote_integrations",
        unexpected,
    )
    monkeypatch.setattr("httpx.get", unexpected)
    monkeypatch.setattr("httpx.post", unexpected)
    monkeypatch.setattr("httpx.delete", unexpected)
    monkeypatch.setenv("OPENSRE_ACCOUNT_TOKEN", "unused")
    monkeypatch.setenv("AGENT_USAGE_SECRET", "unused")
    monkeypatch.setenv("JWT_TOKEN", "unused")
    monkeypatch.setenv("OPENSRE_WEBAPP_URL", "https://example.invalid")
    monkeypatch.setenv("ORGANIZATION_ID", "fixture")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")

    with standalone_cli():
        assert _resolve_opensre_home() == tmp_path / ".opensre-custom"
        assert get_project_env_path() == tmp_path / "local.env"
        assert (
            os.environ["OPENSRE_NO_TELEMETRY"] == os.environ["OPENSRE_PROMPT_LOG_DISABLED"] == "1"
        )
        assert TerminalSession().auto_level == AutoLevel.OFF
        assert account_llm_route() is None
        assert resolve_llm_route().provider == "ollama"
        assert current_llm_client_cache_key()[1] == "ollama"
        resolve_integrations({"org_id": "fixture"})
    assert "OPENSRE_NO_TELEMETRY" not in os.environ


def test_product_surfaces_are_absent_and_provider_compatibility_is_local() -> None:
    from importlib.util import find_spec

    from config.account import account_llm_route, resolve_account_token

    for module in (
        "surfaces.cli.account_auth",
        "surfaces.cli.wizard.factory_setup",
        "surfaces.interactive_shell.runtime.startup.account_gate",
        "surfaces.cli.commands.account",
        "surfaces.cli.commands.gateway",
        "surfaces.gateway_entry",
        "surfaces.shared.account_session",
        "surfaces.interactive_shell.ui.sign_in",
        "integrations.webapp_vault",
    ):
        assert find_spec(module) is None
    assert account_llm_route() is None
    with pytest.raises(RuntimeError, match="unavailable"):
        resolve_account_token()


def test_standalone_setup_rejects_the_webapp_flag() -> None:
    from surfaces.cli.commands.setup import setup_command

    result = CliRunner().invoke(setup_command, ["--dev"])
    assert result.exit_code == 2
    assert "No such option" in result.output
