"""Select local state and service boundaries once at CLI process startup."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from config.constants.standalone import NO_TELEMETRY_ENV, PROMPT_LOG_DISABLED_ENV

_cli_process = False


@contextmanager
def standalone_cli() -> Iterator[None]:
    """Select standalone operation before loading paths, providers or worker threads."""
    global _cli_process
    previous = _cli_process
    defaults = [key for key in (NO_TELEMETRY_ENV, PROMPT_LOG_DISABLED_ENV) if key not in os.environ]
    _cli_process = True
    try:
        for key in defaults:
            os.environ[key] = "1"
        yield
    finally:
        _cli_process = previous
        for key in defaults:
            os.environ.pop(key, None)


def is_standalone_cli() -> bool:
    """All worker threads in the CLI share the same local credential boundary."""
    return _cli_process
