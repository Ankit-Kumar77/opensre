"""Check the same scoped read used by the diagnostic tool."""

from integrations.dns.client import DNSClient
from integrations.dns.config import DNSConfig
from integrations.verification import register_probe_verifier

verify_dns = register_probe_verifier("dns", config=DNSConfig.parse, client=DNSClient)
