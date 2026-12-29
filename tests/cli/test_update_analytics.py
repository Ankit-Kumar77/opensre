"""Standalone deployments must never replace the checkout with an upstream build."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from surfaces.cli.commands.general import update_command


def test_local_update_leaves_the_checkout_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    def reject_update(**_kwargs: object) -> int:
        pytest.fail("upstream updater invoked")

    monkeypatch.setattr("surfaces.cli.lifecycle.update.run_update", reject_update)
    runner = CliRunner()
    result = runner.invoke(update_command, [])
    assert result.exit_code == 0
    assert "opensre-custom" in result.output and "Git" in result.output
    assert runner.invoke(update_command, ["--yes"]).exit_code == 2


@pytest.mark.parametrize("exit_code", [0, 1])
def test_explicit_version_check_cannot_install(
    monkeypatch: pytest.MonkeyPatch, exit_code: int
) -> None:
    calls: list[tuple[bool, bool]] = []

    def check(*, check_only: bool, yes: bool) -> int:
        calls.append((check_only, yes))
        return exit_code

    monkeypatch.setattr("surfaces.cli.lifecycle.update.run_update", check)
    result = CliRunner().invoke(update_command, ["--check"])
    assert result.exit_code == exit_code
    assert calls == [(True, False)]
