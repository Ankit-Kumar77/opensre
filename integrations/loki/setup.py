"""Interactive configuration of a single scoped Loki connection."""

from config.constants.loki import (
    LOKI_LABELS_ENV,
    LOKI_TENANT_ID_ENV,
    LOKI_TOKEN_ENV,
    LOKI_URL_ENV,
    LOKI_USERNAME_ENV,
)
from integrations.loki.verifier import verify_loki
from integrations.setup_flow import IntegrationSetupSpec, SetupField

LOKI_SETUP = IntegrationSetupSpec(
    service="loki",
    fields=(
        SetupField(
            name="base_url",
            label="Loki base URL",
            prompt="Loki base URL (required, omit /loki/api/v1/query_range)",
            env_var=LOKI_URL_ENV,
        ),
        SetupField(
            name="labels",
            label="Fixed labels",
            prompt='Exact stream labels (required JSON, e.g. {"cluster":"prod"})',
            env_var=LOKI_LABELS_ENV,
        ),
        SetupField(
            name="tenant_id",
            label="Tenant ID",
            prompt="Single tenant ID (optional, default none)",
            required=False,
            env_var=LOKI_TENANT_ID_ENV,
        ),
        SetupField(
            name="username",
            label="Basic username",
            prompt="Basic username (optional, omit for bearer or anonymous access)",
            required=False,
            env_var=LOKI_USERNAME_ENV,
        ),
        SetupField(
            name="token",
            label="Read token",
            prompt="Read token (HTTPS only, required for Basic, otherwise optional)",
            secret=True,
            required=False,
            env_var=LOKI_TOKEN_ENV,
        ),
    ),
    verify=verify_loki,
)
