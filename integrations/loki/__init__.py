"""Read-only queries against a directly configured Loki endpoint."""

from integrations.loki.client import LokiClient
from integrations.loki.config import LokiConfig

__all__ = ["LokiClient", "LokiConfig"]
