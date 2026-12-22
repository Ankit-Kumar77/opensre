"""Bounded comparisons of a fixed DNS question across approved resolvers."""

from time import monotonic
from typing import Any

import dns.exception
import dns.flags
import dns.message
import dns.query
import dns.rcode
import dns.rdatatype

from integrations.dns.config import DNSConfig, hostname
from integrations.probes import ProbeResult


def _lookup(cfg: DNSConfig, server: str) -> dict[str, Any]:
    question = dns.message.make_query(cfg.name, cfg.record_type)
    response, tcp = dns.query.udp_with_fallback(question, server, timeout=2.0)
    if not isinstance(response, dns.message.QueryMessage) or response.flags & dns.flags.TC:
        raise ValueError("Incomplete response.")
    code = response.rcode()
    result: dict[str, Any] = {
        "status": dns.rcode.to_text(code),
        "transport": "tcp" if tcp else "udp",
    }
    if code != dns.rcode.NOERROR:
        return result
    chain = response.resolve_chaining()
    answer = chain.answer
    if not answer:
        # An alias alone does not prove that its target has no addresses.
        result["status"] = "alias_only" if chain.cnames else "no_data"
        if not chain.cnames and not any(r.rdtype == dns.rdatatype.SOA for r in response.authority):
            result["status"] = "inconclusive"
        return result
    values = sorted(
        hostname(r.to_text()) if cfg.record_type == "CNAME" else r.to_text() for r in answer
    )
    result.update(
        status="answer",
        values=values[:16],
        truncated=len(values) > 16,
        ttl_seconds=chain.minimum_ttl,
    )
    if cfg.expected:
        result["matches_expected"] = tuple(values) == cfg.expected
    return result


class DNSClient:
    def __init__(self, config: DNSConfig) -> None:
        self.config = config

    def read(self) -> dict[str, Any]:
        cfg = self.config
        checks = []
        comparable = set()
        for index, server in enumerate(cfg.resolvers, 1):
            start = monotonic()
            try:
                row = _lookup(cfg, server)
            except (dns.exception.Timeout, TimeoutError):
                row = {"status": "timeout"}
            except (dns.exception.DNSException, OSError, ValueError):
                row = {"status": "query_failed"}
            row.update(resolver=index, latency_ms=round((monotonic() - start) * 1000, 2))
            if row["status"] in {"answer", "NXDOMAIN", "no_data"} and not row.get("truncated"):
                comparable.add((row["status"], tuple(row.get("values", []))))
            checks.append(row)
        partial = any(
            r["status"] not in {"answer", "NXDOMAIN", "no_data"} or r.get("truncated")
            for r in checks
        )
        comparison = "unknown"
        if len(comparable) > 1:
            comparison = "different"
        elif len(checks) > 1 and not partial:
            comparison = "same"
        return {
            "available": True,
            "partial": partial,
            "checks": checks,
            "hostname": cfg.name,
            "record_type": cfg.record_type,
            "comparison": comparison,
        }

    def probe_access(self) -> ProbeResult:
        checks = self.read()["checks"]
        if all(r["status"] in {"answer", "NXDOMAIN", "no_data"} for r in checks):
            return ProbeResult.passed(
                "All resolvers returned DNS evidence. Verify record health separately."
            )
        return ProbeResult.failed(
            "Incomplete DNS replies. Check resolver access and recursion policy."
        )
