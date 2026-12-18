from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from integrations.opentelemetry.verifier import verify_opentelemetry
from integrations.setup_flow import IntegrationSetupSpec, SetupField

_url, _token = METRICS_ENDPOINTS["opentelemetry"]
OPENTELEMETRY_SETUP = IntegrationSetupSpec(
    service="opentelemetry",
    fields=(
        SetupField(
            name="base_url",
            label="OpenTelemetry Collector base URL",
            prompt="OpenTelemetry Collector base URL (required, omit endpoint suffix)",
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
    verify=verify_opentelemetry,
)
