"""Select one configuration per connector before constructing any agent."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from config.constants.paths import opensre_home
from core.domain.correlation.dependency_graph import resource
from core.tool import RegisteredTool
from surfaces.cli.investigation.service_bindings import valid_binding
from surfaces.cli.investigation.tools import DIAGNOSTICS, diagnostic_tools

Catalog = dict[str, Any] | Callable[[], dict[str, Any]]


class ScopeError(ValueError):
    """A safe operator-facing message about invalid or denied scope."""


def _selector(value: str) -> str:
    name, sep, instance = value.strip().lower().partition(":")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or (
        sep and not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,127}", instance)
    ):
        raise ScopeError("Use a service name or service:instance from --list-sources.")
    if name == "elasticsearch":
        name = "opensearch"
    if name == "grafana_local":
        name = "grafana"
    return name + sep + instance


class Policy(BaseModel):
    """Local investigation ceiling. Empty allowlists grant no access."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    enabled: bool = True
    dependency_map: bool = True
    incident_memory: bool = True
    memory_recall: bool = True
    memory_max_age_days: int | None = Field(default=None, ge=1, le=3650)
    memory_require_review: bool = False
    history_enabled: bool = True
    parallel_history: bool = False
    parallel_metrics: bool = False
    history_periods: list[Literal["day", "week"]] = Field(
        default_factory=lambda: list[Literal["day", "week"]](("day", "week"))
    )
    service_bindings: dict[str, str] = Field(default_factory=dict, max_length=32)
    correlation_domains: dict[str, str] | None = Field(default=None, max_length=128)
    require_source: bool = False
    confirm_reads: bool = False
    allowed_sources: list[str] | None = None
    allowed_tools: list[str] | None = None
    max_reads: int = Field(default=16, ge=1, le=16)
    max_run_seconds: int | None = Field(default=None, ge=1, le=86400)
    max_read_seconds: int | None = Field(default=None, ge=1, le=3600)
    max_source_failures: int = Field(default=3, ge=1, le=16)
    max_minutes: int = Field(default=1440, ge=1, le=1440)
    max_correlation_seconds: int = Field(default=300, ge=0, le=3600)


def memory_sources(policy: Policy, requested: tuple[str, ...]) -> tuple[str, ...] | None:
    """Apply the same canonical source names to local history without contacting connectors."""
    if not policy.enabled or not policy.incident_memory:
        raise ScopeError("Incident memory disabled by investigation.toml.")
    if policy.require_source and not requested:
        raise ScopeError("Provide --source before the incidents subcommand.")
    permitted = (
        None if policy.allowed_sources is None else {_selector(s) for s in policy.allowed_sources}
    )
    selected = {_selector(s) for s in requested}
    if permitted is not None and not selected <= permitted:
        raise ScopeError("Requested memory source is not permitted.")
    effective = selected or permitted
    return tuple(sorted(effective)) if effective is not None else None


def load_policy() -> Policy:
    path = opensre_home() / "investigation.toml"
    try:
        with path.open("rb") as handle:
            policy = Policy.model_validate(tomllib.load(handle))
    except FileNotFoundError:
        if not path.is_symlink():
            return Policy()
        raise ScopeError("Investigation policy is inaccessible.") from None
    except (OSError, ValueError) as exc:
        raise ScopeError(
            "Invalid or unreadable investigation.toml. Check its keys, types and limits."
        ) from exc
    if policy.allowed_tools is not None and set(policy.allowed_tools) - DIAGNOSTICS.keys():
        raise ScopeError("Unknown diagnostic tool in investigation.toml.")
    for source, domain in (policy.correlation_domains or {}).items():
        if _selector(source) != source or not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", domain):
            raise ScopeError(
                "Invalid correlation_domains. Use exact source selectors and lowercase domain names."
            )
    for trace, target in policy.service_bindings.items():
        if not valid_binding(trace, target, _selector):
            raise ScopeError(
                "Invalid service_bindings. Map exact trace service IDs to Kubernetes Service IDs."
            )
    return policy


@dataclass(frozen=True)
class HistoryOptions:
    """Optional, explicit single-series reads before agent-led diagnostics."""

    query: str = field(default="", repr=False)
    compare: tuple[str, ...] = ()
    memory: bool = False
    capacity_limit: float | None = None
    slo_target: float | None = None
    change_at: str | None = None
    only: bool = False


@dataclass(frozen=True)
class Options:
    sources: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    max_reads: int | None = None
    preview: bool = False
    tools: tuple[str, ...] = ()
    confirm_reads: bool = False
    correlate_within: int | None = None
    no_dependency_map: bool = False
    dependency_focus: str | None = None
    history: HistoryOptions = HistoryOptions()
    remember: str | None = None
    recall: tuple[str, ...] = ()


@dataclass(frozen=True)
class Scope:
    configs: dict[str, Any] = field(repr=False)
    tools: tuple[RegisteredTool, ...] = field(repr=False)
    names: dict[str, str]
    inventory: dict[str, list[str]]
    reads: int
    policy: Policy = field(repr=False)
    confirm_reads: bool
    correlate_within: int
    dependency_map: bool

    def public(self) -> dict[str, Any]:
        return {
            "sources": sorted(self.names.values()),
            "tools": [tool.name for tool in self.tools],
            "max_reads": self.reads,
            "parallel_metrics": self.policy.parallel_metrics and not self.confirm_reads,
            "max_run_seconds": self.policy.max_run_seconds,
            "max_read_seconds": self.policy.max_read_seconds,
            "max_source_failures": self.policy.max_source_failures,
            "correlate_within": self.correlate_within,
            "dependency_map": self.dependency_map,
            "max_minutes": self.policy.max_minutes,
            "require_source": self.policy.require_source,
            "confirm_reads": self.confirm_reads,
        }


def _candidates(resolved: dict[str, Any]) -> dict[str, tuple[str, Any]]:
    """Omit credential buckets, unrelated metadata and alternate instances."""
    candidates: dict[str, tuple[str, Any]] = {}
    for key, config in resolved.items():
        if key.startswith("_") or not config:
            continue
        service = "grafana" if key == "grafana_local" else key
        if service in candidates or key == "grafana_local" and resolved.get("grafana"):
            continue
        instances = resolved.get(f"_all_{service}_instances")
        if instances is None:
            candidates[service] = (service, config)
            continue
        if not isinstance(instances, list):
            raise ScopeError("Invalid instance catalog. Check integration configuration.")
        for item in instances:
            if (
                not isinstance(item, dict)
                or not item.get("config")
                or not isinstance(item.get("name"), str)
            ):
                raise ScopeError("Invalid named integration. Check integration configuration.")
            selector = _selector(f"{service}:{item['name']}")
            if selector in candidates:
                raise ScopeError(
                    "Duplicate integration instance name. Assign distinct names before investigating."
                )
            candidates[selector] = (service, item["config"])
    return candidates


def select_scope(resolved: Catalog, end: datetime, minutes: int, options: Options) -> Scope:
    policy = load_policy()
    if not policy.enabled:
        raise ScopeError("Investigations disabled by investigation.toml.")
    mapping = policy.dependency_map and not options.no_dependency_map
    focus = options.dependency_focus
    if focus is not None:
        if not mapping or options.preview:
            raise ScopeError("Dependency focus requires an investigation with mapping enabled.")
        parts = focus.split("/") if isinstance(focus, str) else []
        if (
            len(parts) != 4
            or resource(parts[0], parts[1], parts[2], parts[3]) != focus
            or _selector(parts[0]) != parts[0]
        ):
            raise ScopeError("Copy an exact source/namespace/kind/name ID from the dependency map.")
    requested = {_selector(x) for x in options.sources}
    blocked = {_selector(x) for x in options.exclude}
    if policy.require_source and not requested and not options.preview:
        raise ScopeError(
            "Choose at least one --source. Use --list-sources to see permitted sources."
        )
    limit = policy.max_correlation_seconds
    gap = limit if options.correlate_within is None else options.correlate_within
    if type(gap) is not int or not 0 <= gap <= limit:
        raise ScopeError(f"Use --correlate-within between 0 and {limit} seconds.")
    reads = policy.max_reads if options.max_reads is None else options.max_reads
    if (
        type(reads) is not int
        or not 1 <= reads <= policy.max_reads
        or (not options.preview and not 1 <= minutes <= policy.max_minutes)
    ):
        raise ScopeError(f"Use at most {policy.max_reads} reads and {policy.max_minutes} minutes.")
    permitted = (
        None if policy.allowed_sources is None else {_selector(x) for x in policy.allowed_sources}
    )
    allowed_tools = None if policy.allowed_tools is None else frozenset(policy.allowed_tools)
    if options.tools:
        chosen = frozenset(options.tools)
        if not chosen <= DIAGNOSTICS.keys() or (
            allowed_tools is not None and not chosen <= allowed_tools
        ):
            raise ScopeError("Requested tool unavailable or not permitted. Check --list-sources.")
        allowed_tools = chosen
    candidates = _candidates(resolved() if callable(resolved) else resolved)
    available: dict[str, tuple[RegisteredTool, ...]] = {}
    for selector, (service, config) in candidates.items():
        if permitted is not None and selector not in permitted:
            continue
        if requested and selector not in requested:
            continue
        tools = diagnostic_tools(
            {service: config},
            end,
            minutes,
            allowed_tools=allowed_tools,
            parallel_metrics=policy.parallel_metrics
            and not (policy.confirm_reads or options.confirm_reads),
        )
        if tools:
            available[selector] = tools
    if requested - available.keys():
        raise ScopeError(
            "Requested source unavailable or not permitted. Run opensre investigate --list-sources "
            "and copy the exact service or service:instance. If missing, check investigation.toml "
            "and opensre integrations setup <service>, then opensre integrations verify <service>."
        )
    if blocked - {*candidates, *(s for s, _ in candidates.values())}:
        raise ScopeError("Unknown exclusion. Check --list-sources.")
    names: dict[str, str] = {}
    configs: dict[str, Any] = {}
    inventory: dict[str, list[str]] = {}
    selected: list[RegisteredTool] = []
    for selector, tools_for_source in available.items():
        service, config = candidates[selector]
        if selector in blocked or service in blocked:
            if selector in requested:
                raise ScopeError("A source cannot be both included and excluded.")
            continue
        inventory[selector] = [t.name for t in tools_for_source]
        if service in names:
            if not options.preview or requested:
                raise ScopeError(
                    "Multiple instances available. Select one per service with --source service:instance."
                )
            continue
        names[service] = selector
        configs[service] = config
        selected.extend(tools_for_source)
    if set(options.tools) - {name for entries in inventory.values() for name in entries}:
        raise ScopeError("Requested tool unavailable for selected sources. Check --list-sources.")
    if focus is not None and focus.split("/", 1)[0] not in inventory:
        raise ScopeError("Dependency focus is outside the selected sources. Check --list-sources.")
    return Scope(
        configs,
        tuple(selected),
        names,
        inventory,
        reads,
        policy,
        options.confirm_reads or policy.confirm_reads,
        gap,
        mapping,
    )
