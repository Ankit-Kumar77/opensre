from config.constants.endpoint_probe import ENDPOINT_PROBE_IP_ENV, ENDPOINT_PROBE_URL_ENV
from integrations.endpoint_probe.verifier import verify_endpoint_probe
from integrations.setup_flow import IntegrationSetupSpec, SetupField

ENDPOINT_PROBE_SETUP = IntegrationSetupSpec(
    service="endpoint_probe",
    fields=(
        SetupField(
            name="url",
            label="Endpoint URL",
            prompt="Endpoint URL (required, HTTP/S health path or tcp://host:port or tls://host:port)",
            env_var=ENDPOINT_PROBE_URL_ENV,
        ),
        SetupField(
            name="address",
            label="Pinned IP",
            prompt="Destination IP (required for hostnames, defaults to URL IP for literal addresses)",
            env_var=ENDPOINT_PROBE_IP_ENV,
            required=False,
        ),
    ),
    verify=verify_endpoint_probe,
)
