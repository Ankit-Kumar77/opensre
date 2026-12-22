from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from integrations.linux_host.verifier import verify_linux_host
from integrations.setup_flow import IntegrationSetupSpec, SetupField

_url, _token = METRICS_ENDPOINTS["linux_host"]
LINUX_HOST_SETUP = IntegrationSetupSpec(
    service="linux_host",
    fields=(
        SetupField(
            name="base_url",
            label="Linux Node Exporter base URL",
            prompt="Linux Node Exporter base URL (required, omit endpoint suffix)",
            env_var=_url,
        ),
        SetupField(
            name="bearer_token",
            label="Bearer token",
            prompt="Bearer token (optional, HTTPS only)",
            secret=True,
            required=False,
            env_var=_token,
        ),
    ),
    verify=verify_linux_host,
)
