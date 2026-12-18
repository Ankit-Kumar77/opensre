"""The standalone shell runs independently of the hosted sign-in component."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from rich.console import Console

import surfaces.interactive_shell.main as main_entrypoint
from config.repl_config import ReplConfig
from surfaces.interactive_shell.session import Session


def test_run_repl_starts_without_product_login(monkeypatch: Any) -> None:
    events: list[str] = []
    monkeypatch.setattr(main_entrypoint.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(main_entrypoint, "repl_clear_screen", lambda: events.append("clear"))

    def _start_banner(_console: Console) -> Any:
        events.append("banner")
        return lambda: events.append("finish")

    monkeypatch.setattr(main_entrypoint, "_start_launch_banner", _start_banner)

    async def _run_async(**kwargs: Any) -> int:
        assert kwargs["finish_banner"] is not None
        events.append("runtime")
        return 0

    monkeypatch.setattr(main_entrypoint, "run_repl_async", _run_async)

    assert main_entrypoint.run_repl(config=ReplConfig(enabled=True, layout="classic")) == 0
    assert events == ["clear", "banner", "runtime"]


def test_run_repl_opens_prompt_and_closes_session_without_signup_or_demo(monkeypatch: Any) -> None:
    events: list[str] = []

    class Controller:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.events = events

        async def start_interactive_shell(self) -> None:
            self.events.append("prompt")

    class Store:
        def open_store(self, _session: object) -> None:
            events.append("open")

        def close(self, _session: object) -> None:
            events.append("close")

    monkeypatch.setattr(
        main_entrypoint, "create_repl_runtime", lambda: SimpleNamespace(session=Session())
    )
    monkeypatch.setattr(main_entrypoint, "InteractiveShellController", Controller)
    monkeypatch.setattr(main_entrypoint.SessionManager, "for_session", lambda _s: Store())
    assert asyncio.run(main_entrypoint.run_repl_async()) == 0
    assert events == ["open", "prompt", "close"]
