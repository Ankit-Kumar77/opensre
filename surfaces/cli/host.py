"""Shell launch capability supplied by the CLI entrypoint."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import click

if TYPE_CHECKING:
    from config.repl_config import ReplConfig
else:
    ReplConfig = Any

#: Work the shell runs once its banner is on screen (``None``: nothing deferred).
AfterBanner = Callable[[], None] | None
#: ``(config, resume_session_id, after_banner) -> exit code``.
ShellLauncher = Callable[[ReplConfig, str | None, AfterBanner], int]

CLI_HOST_CONTEXT_KEY: Final[str] = "cli_host"


@dataclass(frozen=True)
class CliHost:
    """Capabilities the surrounding process gives the CLI; ``None`` means unavailable."""

    launch_shell: ShellLauncher | None = None


def cli_host(ctx: click.Context) -> CliHost:
    """The host recorded on the root context, or an empty one."""
    root_obj = ctx.find_root().obj
    host = root_obj.get(CLI_HOST_CONTEXT_KEY) if isinstance(root_obj, dict) else None
    return host if isinstance(host, CliHost) else CliHost()


__all__ = [
    "CLI_HOST_CONTEXT_KEY",
    "AfterBanner",
    "CliHost",
    "ShellLauncher",
    "cli_host",
]
