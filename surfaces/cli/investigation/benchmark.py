"""Score reviewed incident cases without calling a model or replaying production reads."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from surfaces.cli.investigation.scope import ScopeError, load_policy, memory_sources


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    expected: Literal["cause", "abstain"]
    correct: bool | None = None


class _Metrics(BaseModel):
    model_config = ConfigDict(strict=True)
    duration_ms: int = Field(ge=0)
    rca_decision: (
        Literal["probable", "multiple_supported", "unresolved_alternatives", "no_support"] | None
    ) = None


class _Scope(BaseModel):
    model_config = ConfigDict(strict=True)
    sources: list[str]
    tools: list[str]


class _Run(BaseModel):
    model_config = ConfigDict(strict=True)
    status: Literal["reported", "error", "inconclusive"]
    scope: _Scope
    metrics: _Metrics
    reads_used: int = Field(ge=0, le=16)
    history_only: bool = False
    assessment: dict[str, str]


def _load(path: Path) -> Any:
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as handle:
        payload = handle.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError
    return json.loads(payload)


def benchmark(path: Path, sources: tuple[str, ...]) -> dict[str, Any]:
    """Use all cases as the denominator, including failures and missing evidence."""
    policy = load_policy()
    allowed = memory_sources(policy, sources)
    try:
        cases = TypeAdapter(list[Case]).validate_python(_load(path))
        if not 1 <= len(cases) <= 100 or len({case.id for case in cases}) != len(cases):
            raise ValueError
    except (OSError, ValueError, RecursionError) as exc:
        raise ScopeError(
            "Use a JSON list of 1 to 100 distinct reviewed case IDs and expectations."
        ) from exc
    durations = []
    counts = {
        "correct_causes": 0,
        "wrong_causes": 0,
        "missed_causes": 0,
        "correct_abstentions": 0,
        "false_positives": 0,
        "failed_runs": 0,
    }
    reads = 0
    known = sum(c.expected == "cause" for c in cases)
    for case in cases:
        try:
            run = _Run.model_validate(_load(path.with_name(case.id + ".json")))
            if run.history_only:
                raise ValueError
            if (allowed is not None and not set(run.scope.sources) <= set(allowed)) or (
                policy.allowed_tools is not None
                and not set(run.scope.tools) <= set(policy.allowed_tools)
            ):
                raise ScopeError("A benchmark report is outside the permitted scope.")
            cause = run.metrics.rca_decision == "probable"
            if run.status == "reported":
                if (
                    not run.assessment.get("summary")
                    or not run.assessment.get("probable_cause")
                    or run.metrics.rca_decision is None
                    or cause != (run.assessment["probable_cause"] != "Insufficient cited evidence.")
                ):
                    raise ValueError
            elif run.metrics.rca_decision is not None or run.assessment:
                raise ValueError
            if (case.correct is not None) != (case.expected == "cause" and cause):
                raise ValueError
        except ScopeError:
            raise
        except (OSError, ValueError, RecursionError) as exc:
            raise ScopeError(
                f"Check {case.id}.json and the review. Supply correct only for an expected cause with a proposed diagnosis."
            ) from exc
        durations.append(run.metrics.duration_ms)
        reads += run.reads_used
        if run.status != "reported":
            counts["failed_runs"] += 1
        elif case.expected == "abstain":
            counts["false_positives" if cause else "correct_abstentions"] += 1
        elif not cause:
            counts["missed_causes"] += 1
        else:
            counts["correct_causes" if case.correct else "wrong_causes"] += 1
    total = len(cases)
    passed = counts["correct_causes"] + counts["correct_abstentions"]
    return {
        "cases": total,
        **counts,
        "pass_rate": passed / total,
        "known_cause_recall": counts["correct_causes"] / known if known else None,
        "false_positive_rate": counts["false_positives"] / (total - known)
        if total > known
        else None,
        "p95_duration_ms": sorted(durations)[math.ceil(total * 0.95) - 1],
        "mean_reads": reads / total,
    }
