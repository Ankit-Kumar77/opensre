"""Compose the command-line and interactive surfaces for standalone use."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from config.repl_config import ReplConfig
    from surfaces.cli.host import AfterBanner, CliHost


def _launch_shell(
    config: ReplConfig, resume_session_id: str | None, after_banner: AfterBanner
) -> int:
    from surfaces.cli.app import cli
    from surfaces.interactive_shell import run_repl

    return run_repl(
        config=config,
        resume_session_id=resume_session_id,
        cli_command_group=cli,
        after_banner=after_banner,
    )


def _host() -> CliHost:
    from surfaces.cli.host import CliHost

    return CliHost(
        launch_shell=_launch_shell,
    )


def main(argv: list[str] | None = None) -> int:
    """Select standalone defaults before imports resolve paths or initialize analytics."""
    from config.standalone import standalone_cli

    with standalone_cli():
        from surfaces.cli.app import main as cli_main

        return cli_main(argv, host=_host())


__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
