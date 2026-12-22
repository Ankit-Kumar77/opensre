"""Operator-owned connection settings for diagnostic metrics."""

from typing import Final

METRICS_ENDPOINTS: Final[dict[str, tuple[str, str]]] = {
    "victoriametrics": ("VICTORIAMETRICS_URL", "VICTORIAMETRICS_TOKEN"),
    "yugabytedb": ("YUGABYTEDB_URL", "YUGABYTEDB_TOKEN"),
    "nginx": ("NGINX_URL", "NGINX_TOKEN"),
    "linux_host": ("LINUX_HOST_URL", "LINUX_HOST_TOKEN"),
    "aerospike": ("AEROSPIKE_URL", "AEROSPIKE_TOKEN"),
    "opentelemetry": ("OPENTELEMETRY_URL", "OPENTELEMETRY_TOKEN"),
}
