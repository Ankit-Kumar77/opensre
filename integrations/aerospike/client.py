from integrations.metrics_endpoint import MetricsClient


class AerospikeClient(MetricsClient):
    """Read Aerospike exporter samples."""

    prefix = "aerospike_"
    path = "/metrics"
    focuses = {
        "cluster": (
            "node_up",
            "cluster_size",
            "cluster_integrity",
            "cluster_key",
            "cluster_clock_skew",
            "node_stats_cluster",
            "dead_partitions",
            "unavailable_partitions",
        ),
        "writes": ("stop_writes", "write_error", "write_timeout", "write_success", "write_fail"),
        "replication": ("migrate_", "replication", "replica", "pending_migration", "prole", "xdr_"),
        "storage": (
            "device_",
            "storage_",
            "memory_",
            "available_pct",
            "used_bytes",
            "free_pct",
            "evict",
        ),
        "latency": ("latency", "histogram", "read_timeout", "write_timeout"),
    }
