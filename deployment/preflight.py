"""Check an editable deployment from its source root without accessing operator state."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

# The source directory on sys.path would mask stale editable installations.
_PROBE = """
import sys
from importlib.util import find_spec
from pathlib import Path

root = Path(sys.argv[1])
for name in ("bootstrap", "config", "core", "infrastructure", "integrations", "surfaces", "tools"):
    spec = find_spec(name)
    if not spec or not spec.origin or Path(spec.origin).resolve().parent != root / name:
        sys.exit(1)
"""


def _installation_matches(root: Path) -> bool:
    return (
        subprocess.run(
            [sys.executable, "-I", "-c", _PROBE, str(root)],
            capture_output=True,
            timeout=15,
            check=False,
        ).returncode
        == 0
    )


def main() -> int:
    """Emit one bounded JSON result without subprocess output or local paths."""
    stage = "python"
    try:
        if sys.version_info < (3, 12) or sys.prefix == sys.base_prefix:
            raise RuntimeError
        stage = "launcher"
        found = shutil.which("opensre")
        scripts = Path(sysconfig.get_path("scripts")).resolve()
        if not found or Path(found).resolve().parent != scripts:
            raise RuntimeError
        stage = "editable_install"
        if not _installation_matches(Path(__file__).resolve().parents[1]):
            raise RuntimeError
        stage = "investigation"
        from deployment.smoke import smoke

        result = smoke(launcher=Path(found).resolve())
    except (
        OSError,
        subprocess.TimeoutExpired,
        ImportError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
    ):
        print(json.dumps({"preflight": "failed", "stage": stage}))
        return 1
    print(json.dumps({"preflight": "passed", "policy": "denied_without_read", **result}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
