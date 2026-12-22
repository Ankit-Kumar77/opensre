from config.constants.dns import (
    DNS_EXPECTED_ENV,
    DNS_HOSTNAME_ENV,
    DNS_RECORD_TYPE_ENV,
    DNS_RESOLVERS_ENV,
)
from integrations.dns.verifier import verify_dns
from integrations.setup_flow import IntegrationSetupSpec, SetupField

DNS_SETUP = IntegrationSetupSpec(
    service="dns",
    fields=(
        SetupField(
            name="hostname",
            label="DNS hostname",
            prompt="Fully qualified hostname (required, exact ASCII name)",
            env_var=DNS_HOSTNAME_ENV,
        ),
        SetupField(
            name="resolvers",
            label="Resolver IPs",
            prompt="Resolver IPs (required, 1 to 3 comma-separated addresses)",
            env_var=DNS_RESOLVERS_ENV,
        ),
        SetupField(
            name="record_type",
            label="Record type",
            prompt="Record type (optional A, AAAA or CNAME, default A)",
            env_var=DNS_RECORD_TYPE_ENV,
            required=False,
            default="A",
        ),
        SetupField(
            name="expected",
            label="Expected answers",
            prompt="Exact expected set (optional, comma-separated, blank disables validation)",
            env_var=DNS_EXPECTED_ENV,
            required=False,
        ),
    ),
    verify=verify_dns,
)
