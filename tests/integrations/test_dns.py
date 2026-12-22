"""DNS configuration and answer comparison with wire-format replies."""

import dns.message
import dns.query
import dns.rcode
import dns.rrset
import pytest

from integrations.dns import DNSClient, DNSConfig

_SETTINGS = {
    "hostname": "App.Example.",
    "resolvers": "192.0.2.1,192.0.2.2",
    "expected": "192.0.2.10,192.0.2.11",
}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("hostname", "*.example"),
        ("hostname", "local"),
        ("hostname", "app.example/path"),
        ("resolvers", "public.example"),
        ("resolvers", "::,192.0.2.1"),
        ("resolvers", "::1,::1"),
        ("resolvers", "::1,::2,::3,::4"),
        ("record_type", "ANY"),
        ("expected", "192.0.2.1,192.0.2.1"),
        ("expected", "::1"),
    ],
)
def test_scope(key: str, value: str) -> None:
    with pytest.raises(ValueError):
        DNSConfig.parse({**_SETTINGS, key: value})


def test_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    mode = "same"

    def query(
        q: dns.message.Message, where: str, timeout: float
    ) -> tuple[dns.message.Message, bool]:
        assert q.question[0].name.to_text() == "app.example." and timeout == 2
        msg = dns.message.make_response(q)
        if where == "192.0.2.1" or mode == "same":
            values = ["192.0.2.10", "192.0.2.11"]
            if where == "192.0.2.2":
                values.reverse()
            msg.answer.append(dns.rrset.from_text("app.example.", 10, "IN", "A", *values))
        elif mode == "changed":
            msg.answer.append(dns.rrset.from_text("app.example.", 50, "IN", "A", "192.0.2.12"))
        elif mode == "timeout":
            raise TimeoutError("private")
        else:
            msg.set_rcode(dns.rcode.from_text(mode))
        return dns.message.from_wire(msg.to_wire()), False

    monkeypatch.setattr(dns.query, "udp_with_fallback", query)
    client = DNSClient(DNSConfig.parse(_SETTINGS))
    initial = client.read()
    assert initial["comparison"] == "same" and initial["checks"][0]["matches_expected"]
    mode = "changed"
    changed = client.read()
    assert changed["comparison"] == "different" and not changed["checks"][1]["matches_expected"]
    mode = "NXDOMAIN"
    assert client.read()["comparison"] == "different"
    for mode in ("SERVFAIL", "timeout", "REFUSED"):
        result = client.read()
        assert result["checks"][1]["status"] == mode
        assert (
            result["partial"] and result["comparison"] == "unknown" and "private" not in str(result)
        )
        assert not client.probe_access().ok


@pytest.mark.parametrize(("kind", "value"), [("CNAME", "edge.example."), ("AAAA", "2001:db8::1")])
def test_record_types(monkeypatch: pytest.MonkeyPatch, kind: str, value: str) -> None:
    def reply(
        q: dns.message.Message, *_args: object, **_kwargs: object
    ) -> tuple[dns.message.Message, bool]:
        msg = dns.message.make_response(q)
        msg.answer.append(dns.rrset.from_text("app.example.", 42, "IN", kind, value))
        return dns.message.from_wire(msg.to_wire()), True

    monkeypatch.setattr(dns.query, "udp_with_fallback", reply)
    cfg = DNSConfig.parse({**_SETTINGS, "record_type": kind, "expected": value.upper()})
    row = DNSClient(cfg).read()["checks"][0]
    assert row["matches_expected"] and row["ttl_seconds"] == 42 and row["transport"] == "tcp"
