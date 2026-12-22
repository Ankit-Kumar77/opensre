"""Check the same scoped read used by the diagnostic tool."""

from integrations.loki.client import LokiClient
from integrations.loki.config import LokiConfig
from integrations.verification import register_probe_verifier

verify_loki = register_probe_verifier("loki", config=LokiConfig.parse, client=LokiClient)
