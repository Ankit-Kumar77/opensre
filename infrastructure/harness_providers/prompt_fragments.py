"""Vendor fragments for action and assistant prompts."""

from __future__ import annotations

from collections.abc import Callable

PromptFragmentFn = Callable[[], str]

_action_prompt_fragments: list[PromptFragmentFn] = []
_assistant_prompt_fragments: list[PromptFragmentFn] = []


def register_action_prompt_fragment(fn: PromptFragmentFn) -> None:
    _action_prompt_fragments.append(fn)


def action_prompt_vendor_fragments() -> str:
    return "\n\n".join(fn() for fn in _action_prompt_fragments)


def clear_action_prompt_fragments() -> None:
    _action_prompt_fragments.clear()


def register_assistant_prompt_fragment(fn: PromptFragmentFn) -> None:
    _assistant_prompt_fragments.append(fn)


def assistant_prompt_vendor_fragments() -> str:
    return "\n\n".join(fn() for fn in _assistant_prompt_fragments)


def clear_assistant_prompt_fragments() -> None:
    _assistant_prompt_fragments.clear()


def reset() -> None:
    """Clear all registered prompt/persona fragments (tests)."""
    clear_action_prompt_fragments()
    clear_assistant_prompt_fragments()


__all__ = [
    "PromptFragmentFn",
    "action_prompt_vendor_fragments",
    "assistant_prompt_vendor_fragments",
    "clear_action_prompt_fragments",
    "clear_assistant_prompt_fragments",
    "register_action_prompt_fragment",
    "register_assistant_prompt_fragment",
]
