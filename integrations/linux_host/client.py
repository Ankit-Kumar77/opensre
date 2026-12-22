"""One bounded Node Exporter scrape. Counter values are never rates."""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime
from typing import Any

from integrations.metrics_endpoint import MetricsClient

_GROUPS = {
    "cpu": (
        "load1",
        "load5",
        "load15",
        "procs_running",
        "procs_blocked",
        "pressure_cpu_waiting_seconds_total",
    ),
    "memory": (
        "memory_MemTotal_bytes",
        "memory_MemAvailable_bytes",
        "memory_SwapTotal_bytes",
        "memory_SwapFree_bytes",
        "vmstat_oom_kill",
        "pressure_memory_stalled_seconds_total",
    ),
    "filesystem": (
        "filesystem_size_bytes",
        "filesystem_avail_bytes",
        "filesystem_files",
        "filesystem_files_free",
        "filesystem_readonly",
        "filesystem_device_error",
    ),
    "disk": (
        "disk_io_now",
        "disk_io_time_seconds_total",
        "disk_read_bytes_total",
        "disk_written_bytes_total",
        "pressure_io_stalled_seconds_total",
    ),
    "network": (
        "network_up",
        "network_receive_errs_total",
        "network_transmit_errs_total",
        "network_receive_drop_total",
        "network_transmit_drop_total",
        "netstat_Tcp_RetransSegs",
    ),
    "system": (
        "boot_time_seconds",
        "time_seconds",
        "filefd_allocated",
        "filefd_maximum",
        "entropy_available_bits",
        "sockstat_TCP_inuse",
    ),
}
_GROUP = {"node_" + name: group for group, names in _GROUPS.items() for name in names}
_SAMPLE = re.compile(r"(node_\w+)(?:\{(.*)\})?\s+(\S+)(?:\s+-?\d+)?")
_LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"(?:,\s*|$)')
_RATIOS = (
    ("memory_MemAvailable_bytes", "memory_MemTotal_bytes", "memory_available_percent"),
    ("memory_SwapFree_bytes", "memory_SwapTotal_bytes", "swap_free_percent"),
    ("filesystem_avail_bytes", "filesystem_size_bytes", "filesystem_available_percent"),
    ("filesystem_files_free", "filesystem_files", "filesystem_inodes_free_percent"),
)
_COMMON_MOUNTS = {
    "/",
    "/var",
    "/var/log",
    "/var/lib",
    "/home",
    "/boot",
    "/tmp",
    "/data",
    "/opt",
    "/usr",
    "/run",
}


def _labels(raw: str) -> tuple[tuple[str, str], ...]:
    labels = {}
    pos = 0
    while pos < len(raw):
        match = _LABEL.match(raw, pos)
        if not match or match[1] in labels:
            raise ValueError("Malformed exporter labels.")
        labels[match[1]] = match[2]
        pos = match.end()
    return tuple(sorted(labels.items()))


def _project(
    values: dict[str, float], identity: tuple[tuple[str, str], ...], index: int
) -> list[dict[str, Any]]:
    # Join only identical full label sets, then discard private paths and identifiers.
    labels = dict(identity)
    visible = {
        k: v
        for k, v in labels.items()
        if k in ("device", "fstype") and re.fullmatch(r"(?:/dev/)?[a-zA-Z0-9_.:-]{1,48}", v)
    }
    if labels.get("mountpoint") in _COMMON_MOUNTS:
        visible["mountpoint"] = labels["mountpoint"]
    if identity:
        visible["group"] = str(index)
    rows = []
    for free, total, output in _RATIOS:
        if (
            free in values
            and total in values
            and 0 <= values[free] <= values[total]
            and values[total] > 0
        ):
            rows.append(
                {
                    "metric": "derived_" + output,
                    "value": round(100 * (values[free] / values[total]), 3),
                    "labels": visible,
                }
            )
    for name, value in values.items():
        rows.append({"metric": "node_" + name, "value": value, "labels": visible})
    return rows


class LinuxHostClient(MetricsClient):
    """Limit output to reviewed Linux gauges, cumulative counters and exact-label ratios."""

    focuses = _GROUPS

    def collect(self, metric: str = "", minutes: int = 30) -> dict[str, Any]:
        del minutes  # Node Exporter exposes a current snapshot only.
        if (
            metric
            or not isinstance(self.focus, str)
            or (self.focus and self.focus not in self.focuses)
        ):
            raise ValueError("Unsupported host filter.")
        groups: dict[tuple[tuple[str, str], ...], dict[str, float]] = {}
        seen = False
        partial = False
        for line in self.endpoint.fetch(self.path).decode().splitlines():
            if not line.startswith("node_"):
                continue
            match = _SAMPLE.fullmatch(line)
            if not match:
                partial = True
                continue
            name, raw, value = match.groups()
            if name not in _GROUP:
                continue
            number = float(value)
            if not math.isfinite(number) or number < 0:
                partial = True
                continue
            seen = True
            if self.focus and self.focus != _GROUP[name]:
                continue
            identity = _labels(raw or "")
            if len(groups) >= 512 and identity not in groups:
                partial = True
                continue
            group = groups.setdefault(identity, {})
            key = name.removeprefix("node_")
            if key in group:
                raise ValueError("Ambiguous sample.")
            group[key] = number
        if not seen:
            raise ValueError("No supported host metrics.")
        rows = [
            row
            for i, (identity, values) in enumerate(groups.items(), 1)
            for row in _project(values, identity, i)
        ]
        # Keep each metric family represented even on hosts with many volumes.
        first: dict[str, dict[str, Any]] = {}
        rest = []
        for row in rows:
            if row["metric"] in first:
                rest.append(row)
            else:
                first[row["metric"]] = row
        return {
            "samples": [*first.values(), *rest][:50],
            "partial": partial,
            "truncated": len(rows) > 50,
            "snapshot_utc": datetime.now(UTC).isoformat(),
        }
