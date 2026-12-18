from integrations.metrics_endpoint import MetricsClient


class AerospikeClient(MetricsClient):
    """Read Aerospike exporter samples."""

    prefix = "aerospike_"
    path = "/metrics"
