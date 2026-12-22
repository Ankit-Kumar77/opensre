from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from integrations.nginx.verifier import verify_nginx
from integrations.setup_flow import IntegrationSetupSpec, SetupField

_url, _token = METRICS_ENDPOINTS["nginx"]
NGINX_SETUP = IntegrationSetupSpec(
    service="nginx",
    fields=(
        SetupField(
            name="base_url",
            label="NGINX Prometheus Exporter base URL",
            prompt="NGINX Prometheus Exporter base URL (required, omit endpoint suffix)",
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
    verify=verify_nginx,
)
