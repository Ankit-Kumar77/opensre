"""Read one bounded regular file. Never execute Terraform or follow plan references."""

import os
import stat
from typing import Any

from integrations.probes import ProbeResult
from integrations.terraform.config import TerraformConfig
from integrations.terraform.plan import project

_LIMIT = 16 * 1024 * 1024


class TerraformClient:
    def __init__(self, config: TerraformConfig) -> None:
        self.config = config

    def _read(self) -> bytes:
        path = self.config.path
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > _LIMIT:
            raise ValueError("Invalid file.")
        flags = (
            os.O_RDONLY
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
            | getattr(os, "O_BINARY", 0)
        )
        with os.fdopen(os.open(path, flags), "rb") as stream:
            current = os.fstat(stream.fileno())
            if not os.path.samestat(before, current) or not stat.S_ISREG(current.st_mode):
                raise ValueError("File changed.")
            body = stream.read(_LIMIT + 1)
            after = os.fstat(stream.fileno())
            if (
                len(body) > _LIMIT
                or len(body) != after.st_size
                or current.st_mtime_ns != after.st_mtime_ns
            ):
                raise ValueError("Plan changed during read.")
            return body

    def read(self) -> dict[str, Any]:
        try:
            return {"available": True, **project(self._read(), self.config.service)}
        except (OSError, ValueError, OverflowError, RecursionError):
            return {
                "available": False,
                "error": "Check access to the regular JSON plan file, format version and 16 MiB size limit.",
            }

    def probe_access(self) -> ProbeResult:
        result = self.read()
        if not result["available"]:
            return ProbeResult.failed(result["error"])
        return ProbeResult.passed("Terraform plan export readable. Application is unverified.")
