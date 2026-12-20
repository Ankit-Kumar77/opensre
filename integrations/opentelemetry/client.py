from integrations.metrics_endpoint import MetricsClient


class OpenTelemetryClient(MetricsClient):
    """Read OpenTelemetry Collector samples."""

    prefix = "otelcol_"
    path = "/metrics"
    focuses = {
        "queues": ("queue_size", "queue_capacity", "enqueue_failed"),
        "delivery": ("send_failed", "exporter_sent", "exporter_failed", "dropped", "retry"),
        "ingestion": (
            "receiver_accepted",
            "receiver_refused",
            "processor_refused",
            "processor_dropped",
        ),
        "resources": ("process_cpu", "process_memory", "process_runtime", "process_uptime"),
    }
