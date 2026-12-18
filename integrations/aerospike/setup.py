from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from integrations.aerospike.verifier import verify_aerospike
from integrations.setup_flow import IntegrationSetupSpec, SetupField

_url, _token = METRICS_ENDPOINTS["aerospike"]
AEROSPIKE_SETUP = IntegrationSetupSpec(
    service="aerospike",
    fields=(
        SetupField(
            name="base_url",
            label="Aerospike exporter base URL",
            prompt="Aerospike exporter base URL (required, omit endpoint suffix)",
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
    verify=verify_aerospike,
)
