"""Offline host scrape contracts."""

import pytest

from integrations.linux_host import LinuxHostClient
from integrations.metrics_endpoint import MetricsEndpoint


def test_ratios_use_complete_identity_before_filtering(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b"""# TYPE node_load1 gauge
node_load1 3.5
node_memory_MemAvailable_bytes 25
node_memory_MemTotal_bytes 200
node_memory_SwapTotal_bytes 0
node_memory_SwapFree_bytes 0
node_filesystem_size_bytes{mountpoint="/private/a",device="sda",secret="hidden"} 10
node_filesystem_avail_bytes{device="sda",mountpoint="/private/b",secret="hidden"} 1
node_filesystem_files{mountpoint="/",device="/dev/vda1"} 20
node_filesystem_files_free{device="/dev/vda1",mountpoint="/"} 3
node_uname_info{nodename="hidden"} 1
node_disk_io_now{device="sda"} NaN
"""
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: body)
    endpoint = MetricsEndpoint("https://host.invalid", "hidden")
    result = LinuxHostClient(endpoint).read()
    ratios = {
        r["metric"]: r["value"] for r in result["samples"] if r["metric"].startswith("derived_")
    }
    assert ratios == {
        "derived_memory_available_percent": 12.5,
        "derived_filesystem_inodes_free_percent": 15,
    }
    assert result["partial"] and "hidden" not in str(result) and "/private" not in str(result)
    assert LinuxHostClient(endpoint, focus="network").read()["samples"] == []
    assert not LinuxHostClient(endpoint, focus="shell").read()["available"]


def test_large_host_retains_late_families_and_rejects_wrong_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = (
        "".join(f'node_network_up{{device="eth{i}"}} 1\n' for i in range(90))
        + "node_procs_blocked 4\n"
    ).encode()
    monkeypatch.setattr(MetricsEndpoint, "fetch", lambda *_: body)
    client = LinuxHostClient(MetricsEndpoint("https://host.invalid"))
    report = client.read()
    assert report["truncated"] and len(report["samples"]) == 50
    assert any(r["metric"] == "node_procs_blocked" for r in report["samples"])
    body = b"node_uname_info 1"
    assert not client.probe_access().ok
