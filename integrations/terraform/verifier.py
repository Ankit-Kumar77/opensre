"""Check the same scoped read used by the diagnostic tool."""

from integrations.terraform.client import TerraformClient
from integrations.terraform.config import TerraformConfig
from integrations.verification import register_probe_verifier

verify_terraform = register_probe_verifier(
    "terraform", config=TerraformConfig.parse, client=TerraformClient
)
