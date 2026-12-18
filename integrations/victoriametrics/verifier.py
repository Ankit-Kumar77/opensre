from integrations.metrics_endpoint import MetricsEndpoint
from integrations.verification import register_probe_verifier
from integrations.victoriametrics.client import VictoriaMetricsClient

verify_victoriametrics = register_probe_verifier(
    "victoriametrics", config=MetricsEndpoint.parse, client=VictoriaMetricsClient
)
