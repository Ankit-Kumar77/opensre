from config.constants.terraform import TERRAFORM_PLAN_JSON_ENV, TERRAFORM_SERVICE_ENV
from integrations.setup_flow import IntegrationSetupSpec, SetupField
from integrations.terraform.verifier import verify_terraform

TERRAFORM_SETUP = IntegrationSetupSpec(
    service="terraform",
    fields=(
        SetupField(
            name="plan_path",
            label="Plan export",
            prompt="Absolute local path to terraform show -json plan (required .json file, max 16 MiB)",
            env_var=TERRAFORM_PLAN_JSON_ENV,
        ),
        SetupField(
            name="service_name",
            label="Service name",
            prompt="Service for timeline correlation (optional, blank disables service links)",
            env_var=TERRAFORM_SERVICE_ENV,
            required=False,
        ),
    ),
    verify=verify_terraform,
)
