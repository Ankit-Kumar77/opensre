from integrations.metrics_endpoint import MetricsEndpoint
from integrations.opentelemetry.client import OpenTelemetryClient
from integrations.verification import register_probe_verifier

verify_opentelemetry = register_probe_verifier(
    "opentelemetry", config=MetricsEndpoint.parse, client=OpenTelemetryClient
)
