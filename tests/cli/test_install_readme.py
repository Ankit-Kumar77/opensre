"""Contracts for README install instructions."""

from __future__ import annotations

from pathlib import Path

_README = Path(__file__).resolve().parents[2] / "README.md"


def test_readme_installs_the_custom_checkout() -> None:
    install = _README.read_text(encoding="utf-8").split("## Install\n", 1)[1].split("\n## ", 1)[0]
    assert "opensre-custom" in install
    assert "uv sync --frozen" in install
    assert "uv run --frozen opensre" in install
    assert "install upstream OpenSRE" in install
    assert "install.opensre.com" not in install
    assert "brew install" not in install
