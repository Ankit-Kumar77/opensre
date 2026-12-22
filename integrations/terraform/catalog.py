"""Resolve operator settings without opening the plan during discovery."""

import os
from typing import Any

from config.constants.terraform import TERRAFORM_PLAN_JSON_ENV, TERRAFORM_SERVICE_ENV
from integrations.terraform.config import TerraformConfig


def classify(
    credentials: dict[str, Any], record_id: str
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        cfg = TerraformConfig.parse(credentials)
    except ValueError:
        return None, None
    return {
        "plan_path": str(cfg.path),
        "service_name": cfg.service,
        "integration_id": record_id,
    }, "terraform"


def from_environment() -> dict[str, Any] | None:
    path = os.getenv(TERRAFORM_PLAN_JSON_ENV)
    if not path:
        return None
    settings = {"plan_path": path, "service_name": os.getenv(TERRAFORM_SERVICE_ENV, "")}
    return settings if classify(settings, "")[0] else None
