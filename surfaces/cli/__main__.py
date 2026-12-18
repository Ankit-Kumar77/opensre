"""Launch just the command surface. Use opensre for the interactive shell."""

from __future__ import annotations

from config.standalone import standalone_cli


def main(argv: list[str] | None = None) -> int:
    """Apply the same local policy as the console script."""
    with standalone_cli():
        from surfaces.cli.app import main as cli_main

        return cli_main(argv)


__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
