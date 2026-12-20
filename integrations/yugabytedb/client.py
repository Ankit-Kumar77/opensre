from integrations.metrics_endpoint import MetricsClient


class YugabyteDBClient(MetricsClient):
    """Read YugabyteDB samples."""

    prefix = ""
    path = "/prometheus-metrics"
    focuses = {
        "tablets": (
            "under_replicated",
            "leaderless",
            "tablet_count",
            "leader_count",
            "num_tablets",
            "num_leaders",
            "live_tserver",
            "dead_tserver",
        ),
        "replication": (
            "replication_lag",
            "follower_lag",
            "raft_",
            "consensus",
            "log_append",
            "log_sync",
            "rpcs_in_queue",
        ),
        "storage": (
            "compaction",
            "sst_files",
            "disk_space",
            "disk_usage",
            "rocksdb_stall",
            "wal_size",
        ),
        "queries": (
            "ysql_",
            "ycql_",
            "handler_latency",
            "transaction_conflict",
            "transaction_pool",
            "rpc_latency",
            "slow_query",
            "active_connections",
        ),
    }
