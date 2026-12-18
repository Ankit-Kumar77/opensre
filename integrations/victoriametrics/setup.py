from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from integrations.setup_flow import IntegrationSetupSpec, SetupField
from integrations.victoriametrics.verifier import verify_victoriametrics

_url, _token = METRICS_ENDPOINTS["victoriametrics"]
VICTORIAMETRICS_SETUP = IntegrationSetupSpec(
    service="victoriametrics",
    fields=(
        SetupField(
            name="base_url",
            label="VictoriaMetrics base URL",
            prompt="VictoriaMetrics base URL (required, omit endpoint suffix)",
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
    verify=verify_victoriametrics,
)
