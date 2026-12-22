"""Exercise file exports through the real CLI and evidence review."""

import json
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from infrastructure.harness_providers import integration_resolution
from integrations.metrics_endpoint import MetricsEndpoint
from surfaces.cli.commands import investigate as command
from surfaces.cli.investigation import scope, service
from surfaces.cli.investigation.report import save_report
from tests.cli.test_investigation_controls import _model_for_review


@pytest.mark.parametrize("supported", [True, False])
def test_handoff_is_scoped_and_preserves_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, supported: bool
) -> None:
    path = tmp_path / "incident.md"
    monkeypatch.setattr(scope, "opensre_home", lambda: tmp_path)
    monkeypatch.setattr(command, "is_json_output", lambda: True)
    monkeypatch.setattr(service, "agent_llm_is_cli_backed", lambda: False)
    monkeypatch.setattr(
        integration_resolution,
        "resolve_integrations",
        lambda: {
            name: {"base_url": f"https://{name}.invalid", "bearer_token": "private-key"}
            for name in ("aerospike", "opentelemetry")
        },
    )
    monkeypatch.setattr(
        service,
        "default_llm_factory",
        lambda: _model_for_review(
            {"support": ["E2"] if supported else [], "against": [] if supported else ["E2"]}
        ),
    )

    def fetch(self: MetricsEndpoint, *_args: object) -> bytes:
        if "aerospike" in self.base_url:
            return b'aerospike_namespace_stop_writes{cluster="private-label"} 1\n'
        return b"otelcol_exporter_queue_size 9\n"

    monkeypatch.setattr(MetricsEndpoint, "fetch", fetch)
    args = ["--report", str(path), "private-question"]
    result = CliRunner().invoke(command.investigate_command, args)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "reported"
    content = path.read_text(encoding="utf8")
    assert "private-" not in content and "Invented" not in content
    assert ("Review load" in content) == supported
    assert ("Backpressure [E1] [E2]" in content) == supported
    assert "[E2]" in content and "opentelemetry_metrics" in content
    assert CliRunner().invoke(command.investigate_command, args).exit_code == 2
    with pytest.raises(click.ClickException):
        save_report(path, "overwrite")
    assert path.read_text(encoding="utf8") == content
