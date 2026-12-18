from integrations.metrics_endpoint import MetricsClient


class YugabyteDBClient(MetricsClient):
    """Read YugabyteDB samples."""

    prefix = ""
    path = "/prometheus-metrics"
