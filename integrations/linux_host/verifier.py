from integrations.linux_host.client import LinuxHostClient
from integrations.metrics_endpoint import MetricsEndpoint
from integrations.verification import register_probe_verifier

verify_linux_host = register_probe_verifier(
    "linux_host", config=MetricsEndpoint.parse, client=LinuxHostClient
)
