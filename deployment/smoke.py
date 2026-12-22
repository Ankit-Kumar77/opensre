"""Run a loopback-only recovery investigation through the installed CLI in a fresh home."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from config.constants.paths import OPENSRE_HOME_ENV
from config.local_env import OPENSRE_PROJECT_ENV_PATH_ENV


def smoke() -> dict[str, object]:
    change = datetime.now(UTC) - timedelta(minutes=12)
    paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlsplit(self.path)
            paths.append(url.path)
            if url.path != "/api/v1/query_range":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            args = parse_qs(url.query)
            start, end, step = (int(args[key][0]) for key in ("start", "end", "step"))
            values = [
                [t, "0.9" if t < change.timestamp() else "1"] for t in range(start, end + 1, step)
            ]
            body = json.dumps(
                {
                    "status": "success",
                    "data": {
                        "resultType": "matrix",
                        "result": [{"metric": {"service": "demo"}, "values": values}],
                    },
                }
            ).encode()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args: object) -> None:
            return

    with TemporaryDirectory() as home, HTTPServer(("127.0.0.1", 0), Handler) as http:
        worker = Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "COMSPEC", "PATHEXT"}
            }
            env.update(
                {
                    "HOME": home,
                    "USERPROFILE": home,
                    OPENSRE_HOME_ENV: home,
                    OPENSRE_PROJECT_ENV_PATH_ENV: os.path.join(home, ".env"),
                    METRICS_ENDPOINTS["victoriametrics"][0]: f"http://127.0.0.1:{http.server_port}",
                }
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "surfaces.entrypoint",
                    "--json",
                    "investigate",
                    "--source",
                    "victoriametrics",
                    "--max-reads",
                    "1",
                    "--history-only",
                    "--history-query",
                    "demo_success_fraction",
                    "--minutes",
                    "30",
                    "--change-at",
                    change.isoformat(),
                    "--slo-target",
                    "99.9",
                ],
                capture_output=True,
                env=env,
                timeout=90,
                check=False,
            )
        finally:
            http.shutdown()
            worker.join()
    if result.returncode:
        raise RuntimeError(
            f"CLI smoke failed with exit {result.returncode}: {result.stdout[:500]!r} {result.stderr[-400:]!r}"
        )
    report = json.loads(result.stdout)
    status = report["history"]["current"]["change"]["verification"]["status"]
    if (
        paths != ["/api/v1/query_range"]
        or report["reads_used"] != 1
        or report["metrics"]["model_requests"]
        or status != "back_on_target"
        or report["status"] != "reported"
    ):
        raise RuntimeError("Unexpected recovery, request count or model activity")
    return {
        "smoke": "passed",
        "scenario": "synthetic recovery",
        "reads": 1,
        "model_calls": 0,
        "verification": status,
    }


if __name__ == "__main__":
    print(json.dumps(smoke()))
