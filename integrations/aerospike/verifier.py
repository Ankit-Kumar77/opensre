from integrations.aerospike.client import AerospikeClient
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.verification import register_probe_verifier

verify_aerospike = register_probe_verifier(
    "aerospike", config=MetricsEndpoint.parse, client=AerospikeClient
)
