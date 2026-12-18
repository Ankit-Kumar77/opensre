from config.constants.metrics_endpoints import METRICS_ENDPOINTS
from integrations.setup_flow import IntegrationSetupSpec, SetupField
from integrations.yugabytedb.verifier import verify_yugabytedb

_url, _token = METRICS_ENDPOINTS["yugabytedb"]
YUGABYTEDB_SETUP = IntegrationSetupSpec(
    service="yugabytedb",
    fields=(
        SetupField(
            name="base_url",
            label="YugabyteDB base URL",
            prompt="YugabyteDB base URL (required, omit endpoint suffix)",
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
    verify=verify_yugabytedb,
)
