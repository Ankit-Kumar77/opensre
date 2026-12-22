"""Check CLI setup, credential resolution and scoped access over real local HTTP."""

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from config.constants.loki import (
    LOKI_LABELS_ENV,
    LOKI_TENANT_ID_ENV,
    LOKI_TOKEN_ENV,
    LOKI_URL_ENV,
    LOKI_USERNAME_ENV,
)
from integrations.catalog import (
    classify_integrations,
    load_env_integration_services,
    load_env_integrations,
)
from integrations.loki.setup import LOKI_SETUP
from integrations.verification import get_verifier


def test_setup_and_catalog_share_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            request = urlsplit(self.path)
            calls.append(
                (
                    request.path,
                    parse_qs(request.query)["query"][0],
                    self.headers.get("X-Scope-OrgID"),
                )
            )
            self.send_response(HTTPStatus.OK)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {"status": "success", "data": {"resultType": "streams", "result": []}}
                ).encode()
            )

    with HTTPServer(("localhost", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            monkeypatch.setenv(LOKI_URL_ENV, f"http://localhost:{server.server_port}/prefix")
            monkeypatch.setenv(LOKI_LABELS_ENV, '{"cluster":"east"}')
            monkeypatch.setenv(LOKI_TENANT_ID_ENV, "team-a")
            monkeypatch.delenv(LOKI_TOKEN_ENV, raising=False)
            monkeypatch.delenv(LOKI_USERNAME_ENV, raising=False)
            assert "loki" in load_env_integration_services()
            records = [r for r in load_env_integrations() if r["service"] == "loki"]
            resolved = classify_integrations(records)
            verify = get_verifier("loki")
            assert verify and verify is LOKI_SETUP.verify
            assert verify("test", resolved["loki"])["status"] == "passed"
            assert calls == [("/prefix/loki/api/v1/query_range", '{cluster="east"}', "team-a")]
            monkeypatch.setenv(LOKI_LABELS_ENV, "{}")
            assert not any(r["service"] == "loki" for r in load_env_integrations())
        finally:
            server.shutdown()
            worker.join(timeout=5)
