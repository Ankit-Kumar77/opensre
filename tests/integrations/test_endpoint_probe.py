"""Exercise real local sockets, HTTP framing and TLS identity validation."""

import socket
import ssl
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from integrations.endpoint_probe import EndpointClient, EndpointConfig


@pytest.mark.parametrize(
    "url",
    [
        "ftp://host",
        "tcp://host",
        "tls://host:443/path",
        "http://a:b@host",
        "http://host/#secret",
        "http://host/?key=secret",
        "http://host:0",
        "http://host/%0d",
        "http://host/../admin",
        "http://[::1]extra",
        "http://169.254.169.254",
        "http://[::ffff:169.254.169.254]",
        "http://127.0.0.2",
    ],
)
def test_reject_ambiguous_or_conflicting_target(url: str) -> None:
    with pytest.raises(ValueError):
        EndpointConfig.parse({"url": url, "address": "127.0.0.1"})


def _client(url: str) -> EndpointClient:
    return EndpointClient(EndpointConfig.parse({"url": url, "address": "127.0.0.1"}))


def test_tcp_and_http_scope() -> None:
    with pytest.raises(ValueError):
        EndpointConfig.parse({"url": "https://app.example"})
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            paths.append((self.path, self.headers["Host"]))
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "/private")
            self.send_header("Set-Cookie", "secret")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            authority = f"app.example:{server.server_port}"
            assert _client(f"tcp://{authority}").probe_access().ok
            check = _client(f"http://{authority}/ready").read()["checks"][0]
            assert check["http_status"] == HTTPStatus.FOUND and not check["http_success"]
            assert (
                paths == [("/ready", authority)]
                and "secret" not in str(check)
                and "private" not in str(check)
            )
        finally:
            server.shutdown()
            thread.join()


def test_verified_https_and_wrong_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "app.example")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=8))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("app.example")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    trust = tmp_path / "cert.pem"
    private = tmp_path / "key.pem"
    trust.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(trust, private)
    monkeypatch.setenv("SSL_CERT_FILE", str(trust))
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:
            calls.append(self.path)
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_port
            result = _client(f"https://app.example:{port}/ready").read()["checks"][0]
            assert (
                result["http_success"] and result["days_remaining"] == 7 and result["tls_version"]
            )
            assert _client(f"tls://app.example:{port}").probe_access().ok
            rejected = _client(f"https://wrong.example:{port}").read()["checks"][0]
            assert rejected["status"] == "certificate_rejected" and rejected["stage"] == "tls"
            assert calls == ["/ready"]
        finally:
            server.shutdown()
            thread.join()


def test_refusal_is_evidence() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        row = _client(f"tcp://127.0.0.1:{sock.getsockname()[1]}").read()["checks"][0]
        assert row["status"] == "refused" and row["stage"] == "tcp"
