"""Check the same scoped read used by the diagnostic tool."""

from integrations.endpoint_probe.client import EndpointClient
from integrations.endpoint_probe.config import EndpointConfig
from integrations.verification import register_probe_verifier

verify_endpoint_probe = register_probe_verifier(
    "endpoint_probe", config=EndpointConfig.parse, client=EndpointClient
)
