"""Exercise the installed CLI boundary and isolation of the deployment checks."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from config.constants.paths import OPENSRE_HOME_ENV
from config.local_env import OPENSRE_PROJECT_ENV_PATH_ENV
from deployment.preflight import _installation_matches


def test_preflight_isolates_operator_state_and_rejects_wrong_checkout(tmp_path: Path) -> None:
    assert not _installation_matches(tmp_path)
    home = tmp_path / "operator"
    home.mkdir()
    (home / "investigation.toml").write_text("invalid policy!", encoding="utf-8")
    env = {
        **os.environ,
        OPENSRE_HOME_ENV: str(home),
        OPENSRE_PROJECT_ENV_PATH_ENV: str(home / ".env"),
    }
    result = subprocess.run(
        [sys.executable, "-m", "deployment.preflight"],
        capture_output=True,
        env=env,
        timeout=210,
        check=False,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert json.loads(result.stdout) == {
        "preflight": "passed",
        "policy": "denied_without_read",
        "smoke": "passed",
        "scenario": "synthetic recovery",
        "reads": 1,
        "model_calls": 0,
        "verification": "back_on_target",
    }
    assert list(home.iterdir()) == [home / "investigation.toml"]


def test_preflight_fails_closed_without_launcher(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "deployment.preflight"],
        capture_output=True,
        env={**os.environ, "PATH": str(tmp_path)},
        timeout=30,
        check=False,
    )
    assert result.returncode == 1
    assert json.loads(result.stdout) == {"preflight": "failed", "stage": "launcher"}
