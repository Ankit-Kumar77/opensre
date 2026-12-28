"""Progressive, per-run discovery of already authorized chat tools."""

from __future__ import annotations

from typing import Any

from core.domain.types.tools import ToolSurface
from core.tool import RegisteredTool, SideEffectLevel
from core.tool.contracts import RuntimeTool
from core.tool_framework.utils import object_schema, string_property

_PAGE = 6
_SOURCE_PAGE = 24
_INLINE_LIMIT = 18
_NAME = "discover_tools"


class ShellCatalog:
    """Keep shell controls visible and promote original connector objects on demand."""

    def __init__(self, tools: list[RuntimeTool]) -> None:
        self.visible = tools.copy()
        self._entries: list[tuple[RegisteredTool, str]] = []
        self._names = {t.name for t in tools}
        if len(tools) <= _INLINE_LIMIT or _NAME in self._names or len(self._names) != len(tools):
            return
        controls: list[RuntimeTool] = []
        for tool in tools:
            if not isinstance(tool, RegisteredTool) or ToolSurface.ACTION in tool.surfaces:
                controls.append(tool)
                continue
            text = f"{tool.source} {tool.name} {tool.description}".casefold()
            self._entries.append((tool, text))
        if len(self._entries) <= _PAGE:
            return
        self._sources = sorted({str(t.source) for t, _ in self._entries})
        self.visible = [*controls, self._discovery_tool()]
        self._names = {t.name for t in self.visible}

    def _discovery_tool(self) -> RegisteredTool:
        return RegisteredTool(
            name=_NAME,
            source="interactive_shell",
            surfaces=(ToolSurface.ACTION,),
            side_effect_level=SideEffectLevel.NONE,
            parallel_safe=False,
            description=(
                "Find and load connected tools before guessing commands. Search by source, "
                "tool name or capability. Call the selected tool on the next step for actual evidence. "
                "Available sources: " + ", ".join(self._sources[:_SOURCE_PAGE])
            ),
            input_schema=object_schema(
                properties={
                    "query": string_property(
                        description="Source or short search terms, e.g. pod logs. Omit to list sources."
                    ),
                    "offset": {
                        "type": "integer",
                        "minimum": 0,
                        "description": "Start at zero or use next_offset from the previous page.",
                    },
                },
                required=(),
            ),
            use_cases=["Find available diagnostics before requesting evidence."],
            run=self._search,
        )

    def _search(self, *, query: str = "", offset: int = 0) -> dict[str, Any]:
        if not isinstance(query, str) or len(query) > 128 or type(offset) is not int or offset < 0:
            return {
                "ok": False,
                "error": "Use up to 128 characters and a nonnegative integer offset.",
            }
        key = query.strip().casefold()
        if not key:
            return {
                "sources": self._sources[offset : offset + _SOURCE_PAGE],
                "next_offset": offset + _SOURCE_PAGE
                if offset + _SOURCE_PAGE < len(self._sources)
                else None,
            }
        terms = key.split()
        matches = [t for t, text in self._entries if all(term in text for term in terms)]
        matches.sort(
            key=lambda t: (
                t.name.casefold() != key,
                str(t.source).casefold() != key,
                key not in t.name.casefold(),
                t.name,
            )
        )
        page = matches[offset : offset + _PAGE]
        for tool in page:
            if tool.name not in self._names:
                self.visible.append(tool)
                self._names.add(tool.name)
        return {
            "tools": [
                {"name": t.name, "source": str(t.source), "description": t.description[:180]}
                for t in page
            ],
            "next_offset": offset + _PAGE if offset + _PAGE < len(matches) else None,
            "message": "Available next step. No diagnostic ran."
            if page
            else "No matches on this page. List sources with an empty query or shorten the search.",
        }
