"""Agent process lifecycle management.

Provides ``terminate()`` — a SIGTERM-then-SIGKILL helper used by the
``/fleet kill`` slash command to stop a runaway local AI agent from
within the opensre interactive shell.
"""

from __future__ import annotations

import logging
import os
import signal
import time
from dataclasses import dataclass

from config.runtime_metadata.probes import process_exists

logger = logging.getLogger(__name__)

# Default grace period between SIGTERM and SIGKILL escalation.
DEFAULT_GRACE_SECONDS: float = 5.0

# Polling interval while waiting for the process to exit after SIGTERM.
_POLL_INTERVAL: float = 0.1


@dataclass(frozen=True)
class TerminateResult:
    """Outcome of a :func:`terminate` call."""

    pid: int
    exited: bool
    signal_sent: str  # "SIGTERM" | "SIGKILL"
    elapsed_seconds: float


def terminate(pid: int, *, grace_s: float = DEFAULT_GRACE_SECONDS) -> TerminateResult:
    """Send SIGTERM, wait up to *grace_s* seconds, escalate to SIGKILL.

    Returns a :class:`TerminateResult` describing what happened.
    Raises ``ProcessLookupError`` if *pid* does not exist at call time.
    Raises ``PermissionError`` if the calling user cannot signal *pid*.
    """
    # Validate that the process exists before proceeding.
    if not process_exists(pid):
        raise ProcessLookupError(pid)

    t0 = time.monotonic()

    # --- SIGTERM ---
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        # Raced: process exited between the check and the signal.
        return TerminateResult(
            pid=pid,
            exited=True,
            signal_sent="SIGTERM",
            elapsed_seconds=time.monotonic() - t0,
        )

    logger.info("Sent SIGTERM to pid %d, waiting up to %.1fs", pid, grace_s)

    deadline = t0 + grace_s
    while time.monotonic() < deadline:
        if not process_exists(pid):
            return TerminateResult(
                pid=pid,
                exited=True,
                signal_sent="SIGTERM",
                elapsed_seconds=time.monotonic() - t0,
            )
        time.sleep(_POLL_INTERVAL)

    # --- SIGKILL escalation (or second SIGTERM on platforms without SIGKILL, e.g. Windows)
    logger.warning("pid %d did not exit after SIGTERM; sending SIGKILL", pid)
    kill_signal = getattr(signal, "SIGKILL", signal.SIGTERM)
    try:
        os.kill(pid, kill_signal)
    except ProcessLookupError:
        return TerminateResult(
            pid=pid,
            exited=True,
            signal_sent="SIGTERM",
            elapsed_seconds=time.monotonic() - t0,
        )

    # Brief wait for SIGKILL to take effect.
    kill_deadline = time.monotonic() + 1.0
    while time.monotonic() < kill_deadline:
        if not process_exists(pid):
            return TerminateResult(
                pid=pid,
                exited=True,
                signal_sent="SIGKILL",
                elapsed_seconds=time.monotonic() - t0,
            )
        time.sleep(_POLL_INTERVAL)
    return TerminateResult(
        pid=pid,
        exited=not process_exists(pid),
        signal_sent="SIGKILL",
        elapsed_seconds=time.monotonic() - t0,
    )
