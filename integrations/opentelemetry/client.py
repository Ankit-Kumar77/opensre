from integrations.metrics_endpoint import MetricsClient


class OpenTelemetryClient(MetricsClient):
    """Read OpenTelemetry Collector samples."""

    prefix = "otelcol_"
    path = "/metrics"
