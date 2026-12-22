"""One deadline and one connection for each configured endpoint check."""

import socket
import ssl
from contextlib import ExitStack
from datetime import UTC, datetime
from http import HTTPStatus
from time import monotonic
from typing import Any

import h11

from integrations.endpoint_probe.config import EndpointConfig
from integrations.probes import ProbeResult


def _budget(sock: socket.socket, deadline: float) -> None:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    sock.settimeout(remaining)


def _head(sock: socket.socket, cfg: EndpointConfig, deadline: float) -> int:
    protocol = h11.Connection(h11.CLIENT)
    request = h11.Request(
        method=b"HEAD",
        target=cfg.path.encode("ascii"),
        headers=[(b"Host", cfg.authority.encode("ascii")), (b"Connection", b"close")],
    )
    _budget(sock, deadline)
    sock.sendall((protocol.send(request) or b"") + (protocol.send(h11.EndOfMessage()) or b""))
    remaining = 32768
    while True:
        event = protocol.next_event()
        if isinstance(event, h11.Response):
            return event.status_code
        if isinstance(event, h11.InformationalResponse):
            continue
        if event is not h11.NEED_DATA or not remaining:
            raise ValueError("Invalid HTTP response.")
        _budget(sock, deadline)
        data = sock.recv(min(4096, remaining))
        if not data:
            raise ValueError("Missing HTTP headers.")
        remaining -= len(data)
        protocol.receive_data(data)


def _certificate(sock: ssl.SSLSocket) -> dict[str, Any]:
    cert = sock.getpeercert()
    expiry = cert.get("notAfter") if cert else None
    if not isinstance(expiry, str):
        raise ValueError("Missing expiry.")
    end = datetime.fromtimestamp(ssl.cert_time_to_seconds(expiry), UTC)
    return {
        "tls_version": sock.version(),
        "expires_utc": end.isoformat(),
        "days_remaining": (end - datetime.now(UTC)).days,
    }


class EndpointClient:
    def __init__(self, config: EndpointConfig) -> None:
        self.config = config

    def read(self) -> dict[str, Any]:
        cfg = self.config
        start = monotonic()
        deadline = start + 5
        stage = "tcp"
        check: dict[str, Any] = {"scheme": cfg.scheme, "port": cfg.port}
        try:
            with ExitStack() as stack:
                sock = stack.enter_context(
                    socket.socket(
                        socket.AF_INET6 if ":" in cfg.address else socket.AF_INET,
                        socket.SOCK_STREAM,
                    )
                )
                _budget(sock, deadline)
                sock.connect((cfg.address, cfg.port))
                check["tcp_ms"] = round((monotonic() - start) * 1000, 2)
                if cfg.scheme in {"tls", "https"}:
                    stage = "tls"
                    context = ssl.create_default_context()
                    _budget(sock, deadline)
                    t = monotonic()
                    secure = stack.enter_context(
                        context.wrap_socket(sock, server_hostname=cfg.host)
                    )
                    check["tls_ms"] = round((monotonic() - t) * 1000, 2)
                    check.update(_certificate(secure))
                    sock = secure
                if cfg.scheme in {"http", "https"}:
                    stage = "http"
                    t = monotonic()
                    code = _head(sock, cfg, deadline)
                    check.update(
                        http_status=code,
                        http_ms=round((monotonic() - t) * 1000, 2),
                        http_success=HTTPStatus.OK <= code < HTTPStatus.MULTIPLE_CHOICES,
                    )
                check["status"] = "completed"
        except ssl.SSLCertVerificationError as exc:
            check.update(status="certificate_rejected", verification_code=exc.verify_code)
        except ssl.SSLError:
            check["status"] = "tls_error"
        except TimeoutError:
            check["status"] = "timeout"
        except ConnectionRefusedError:
            check["status"] = "refused"
        except (ValueError, h11.ProtocolError):
            check["status"] = "invalid_response"
        except OSError:
            check["status"] = "connection_error"
        check.update(stage=stage, elapsed_ms=round((monotonic() - start) * 1000, 2))
        return {"available": True, "checks": [check]}

    def probe_access(self) -> ProbeResult:
        check = self.read()["checks"][0]
        if check["status"] != "completed":
            return ProbeResult.failed(
                f"Endpoint {check['stage']} check failed ({check['status']})."
            )
        if "http_status" in check:
            return ProbeResult.passed(
                f"HTTP HEAD returned {check['http_status']}. Check service health separately."
            )
        return ProbeResult.passed("Endpoint connection completed.")
