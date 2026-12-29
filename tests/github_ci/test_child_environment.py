"""Check that environment isolation preserves what real child processes inherit."""

import os
import subprocess
import sys
from unittest.mock import patch

import pytest

from tests.conftest import _restore_empty_windows_variables


def test_empty_environment_survives_mapping_restore(monkeypatch: pytest.MonkeyPatch) -> None:
    key = "OPENSRE_TEST_EMPTY_SETTING"
    monkeypatch.setenv(key, "")
    saved = dict(os.environ)
    with patch.dict(os.environ, {key: "temporary"}):
        assert os.environ[key] == "temporary"
    if os.name == "nt":
        _restore_empty_windows_variables(saved)
    result = subprocess.run(
        [sys.executable, "-c", "import os, sys; print(repr(os.environ.get(sys.argv[1])))", key],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "''"
