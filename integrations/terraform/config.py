"""Only the operator selects a local plan export and optional service identity."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True, repr=False)
class TerraformConfig:
    path: Path
    service: str

    @classmethod
    def parse(cls, settings: dict[str, Any]) -> TerraformConfig:
        if not isinstance(settings, dict):
            raise ValueError("Expected Terraform settings.")
        raw = settings.get("plan_path")
        service = settings.get("service_name", "")
        if not isinstance(raw, str) or not raw.isprintable() or raw.startswith(("//", "\\\\")):
            raise ValueError("Specify a local JSON plan path.")
        path = Path(raw)
        if (
            not path.is_absolute()
            or path.suffix.lower() != ".json"
            or ".." in path.parts
            or any(":" in p for p in path.parts[1:])
        ):
            raise ValueError("Use an absolute local path to a Terraform JSON plan.")
        if not isinstance(service, str) or (
            service and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}", service)
        ):
            raise ValueError("Invalid optional service name.")
        return cls(path, service)
