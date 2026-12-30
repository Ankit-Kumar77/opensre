"""Exercise explicit deletion through slash dispatch and isolated JSONL files."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import Mock

import pytest
from rich.console import Console

from config.constants import paths
from core.agent_harness.spi.defaults import JsonlSessionStore, sessions_dir
from surfaces.interactive_shell.command_registry import dispatch_slash
from surfaces.interactive_shell.command_registry.session_cmds import list as commands
from surfaces.interactive_shell.runtime import input_policy
from surfaces.interactive_shell.session import Session


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Session:
    monkeypatch.setattr(paths, "OPENSRE_HOME_DIR", tmp_path)
    monkeypatch.setattr(commands, "repl_tty_interactive", lambda: True)
    monkeypatch.setattr(input_policy, "repl_tty_interactive", lambda: True)
    session = Session()
    session.store.open_session(session)
    return session


def _saved(session_id: str) -> Path:
    session = Session(session_id=session_id)
    session.store.open_session(session)
    session.record("chat", "saved")
    session.store.flush(session)
    return sessions_dir() / f"{session_id}.jsonl"


def _run(session: Session, text: str) -> str:
    output = io.StringIO()
    session.terminal.exclusive_stdin_active = input_policy.turn_needs_exclusive_stdin(text, session)
    assert dispatch_slash(text, session, Console(file=output, width=160))
    return output.getvalue()


@pytest.mark.parametrize("choice", ["cancel", None, "delete"])
def test_delete_requires_affirmative_choice(
    live: Session, monkeypatch: pytest.MonkeyPatch, choice: str | None
) -> None:
    target = _saved("12345678-target")
    other = _saved("99999999-other")
    original = other.read_bytes()
    picker = Mock(return_value=choice)
    monkeypatch.setattr(commands, "repl_choose_one", picker)
    active = live.session_id
    result = _run(live, "/sessions delete 12345678")
    picker.assert_called_once()
    assert target.stem in picker.call_args.kwargs["title"]
    assert picker.call_args.kwargs["initial_value"] == "cancel"
    assert target.exists() == (choice != "delete")
    assert ("Deleted local session" in result) == (choice == "delete")
    assert other.read_bytes() == original
    assert live.session_id == active
    assert (sessions_dir() / f"{active}.jsonl").exists()
    assert ("12345678" in _run(live, "/sessions")) == (choice != "delete")


def test_rejects_unsafe_or_ambiguous_selection(
    live: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _saved("abcdef12-first")
    second = _saved("abcdef12-second")
    picker = Mock(return_value="delete")
    monkeypatch.setattr(commands, "repl_choose_one", picker)
    for ref in (
        live.session_id,
        "abcdef12",
        "abcdef",
        "missing0",
        "../abcdef12-first",
        "*",
        "abcdef12-first --yes",
        "",
    ):
        _run(live, f"/sessions delete {ref}")
    live.terminal.exclusive_stdin_active = False
    assert commands._cmd_sessions(live, Console(file=io.StringIO()), ["delete", first.stem])
    picker.assert_not_called()
    assert first.exists() and second.exists()
    assert "Deleted local session" in _run(live, f"/sessions delete {first.stem}")
    assert not first.exists() and second.exists()


def test_rechecks_file_after_confirmation(live: Session) -> None:
    target = _saved("abcdef12-updated")
    assert isinstance(live.store, JsonlSessionStore)

    def change_while_waiting(_sid: str) -> bool:
        with target.open("ab") as writer:
            writer.write(b"{}\n")
        return True

    with pytest.raises(ValueError, match="changed"):
        live.store.delete_session(
            target.stem, current_id=live.session_id, confirm=change_while_waiting
        )
    assert target.exists()
    target.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        live.store.delete_session(
            target.stem, current_id=live.session_id, confirm=lambda _: pytest.fail("invalid target")
        )
    assert target.exists()
