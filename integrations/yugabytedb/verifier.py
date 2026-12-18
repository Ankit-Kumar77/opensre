from integrations.metrics_endpoint import MetricsEndpoint
from integrations.verification import register_probe_verifier
from integrations.yugabytedb.client import YugabyteDBClient

verify_yugabytedb = register_probe_verifier(
    "yugabytedb", config=MetricsEndpoint.parse, client=YugabyteDBClient
)
