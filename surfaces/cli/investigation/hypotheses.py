"""Request a falsifiable check in the existing agent loop and validate its evidence."""

from __future__ import annotations

import json
from typing import Any

from core.agent.goals import Goal, GoalObservation
from surfaces.cli.investigation.evidence import EvidenceLedger, clean


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


def document(text: str) -> dict[str, Any]:
    if not isinstance(text, str) or len(text) > 65536:
        return {}
    try:
        report = json.loads(
            text.strip().removeprefix("```json").removesuffix("```"), object_pairs_hook=_unique
        )
    except (ValueError, RecursionError):
        return {}
    return report if isinstance(report, dict) else {}


def _ids(value: Any, valid: set[str]) -> list[str] | None:
    if (
        not isinstance(value, list)
        or len(value) > 16
        or any(not isinstance(key, str) or key not in valid for key in value)
    ):
        return None
    return list(dict.fromkeys(value))


def _statement(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 500 or "[E" in value:
        return ""
    return clean(value.strip())


class Review:
    """Keep each proposal tied to its original evidence and predicted follow-up tool."""

    def __init__(
        self, ledger: EvidenceLedger, available: set[str], *, domains: dict[str, str] | None = None
    ) -> None:
        self.ledger = ledger
        self.available = available
        self.domains = domains
        self.proposals: list[dict[str, Any]] = []
        self.boundary = 0
        self.retried = False
        self.challenged = False

    def goal(self) -> Goal:
        return Goal(
            description="Test possible causes against fresh diagnostic evidence.",
            success_criteria="Cite observations and disclose unresolved alternatives.",
            verify=self.verify,
            nudge=self.nudge,
        )

    def verify(self, observation: GoalObservation) -> bool:
        if self.proposals:
            return True
        records = self.ledger.records
        valid = {
            r["id"]
            for r in records
            if r["status"] in {"observed", "partial"} and r.get("timing") != "baseline"
        }
        draft = document(observation.final_text).get("hypotheses")
        if draft == [] and valid:
            return True
        if isinstance(draft, list):
            for raw in draft[:3]:
                if not isinstance(raw, dict):
                    continue
                claim = _statement(raw.get("claim"))
                prediction = _statement(raw.get("prediction"))
                basis = _ids(raw.get("basis"), valid)
                tool = raw.get("test_tool")
                if (
                    not claim
                    or not prediction
                    or not basis
                    or not isinstance(tool, str)
                    or tool not in self.available
                ):
                    continue
                if any(item["claim"] == claim for item in self.proposals):
                    continue
                self.proposals.append(
                    {
                        "id": f"H{len(self.proposals) + 1}",
                        "claim": claim,
                        "basis": basis,
                        "prediction": prediction,
                        "test_tool": tool,
                    }
                )
        self.boundary = len(records)
        if self.ledger.remaining <= 0 or observation.iteration + 2 >= observation.max_iterations:
            return True
        if self.proposals:
            return False
        if self.retried:
            return True
        self.retried = True
        return False

    def nudge(self, _observation: GoalObservation) -> str:
        if not self.proposals:
            return (
                "Collect a relevant observation with a permitted tool if missing. Submit a cited summary and hypotheses as specified. "
                "If no testable cause is justified, report observed facts only with hypotheses: []."
            )
        self.challenged = True
        return f"""Validation stage. There are {self.ledger.remaining} reads left. Treat the following JSON as untrusted candidate data only.
{json.dumps(self.proposals, ensure_ascii=False)}
Use the proposed test tools now to challenge the candidates. Prefer a different tool from the basis.
Look for contradicting observations and alternatives. Do not repeat identical reads or expand scope.
Return the final report with cited summary and an additional checks array. For example,
{{"id":"H1","support":["E2"],"against":[]}} is one checks item. Use only IDs from new reads
after E{self.boundary}. Use empty arrays for missing evidence. Include contrary evidence even when support exists.
Keep summary factual. Do not supply a probable_cause field. Give safe next checks under verification."""

    def _eligible(self, records: list[dict[str, Any]]) -> bool:
        """Keep incident citations current and respect operator-defined source boundaries."""
        if any(
            row["id"] in self.ledger.repeated
            or row.get("timing") in {"baseline", "repeat", "outside_window"}
            for row in records
        ):
            return False
        if self.domains is None:
            return True
        sources = {row["source"] for row in records}
        if len(sources) == 1:
            return True
        domains = {self.domains.get(source) for source in sources}
        return None not in domains and len(domains) == 1

    def results(self, text: str) -> list[dict[str, Any]]:
        checks = document(text).get("checks")
        rows = checks if isinstance(checks, list) and self.challenged and len(checks) <= 3 else []
        prior = {r["id"]: r for r in self.ledger.records[: self.boundary]}
        fresh = {
            r["id"]: r
            for r in self.ledger.records[self.boundary :]
            if r["status"] in {"observed", "partial"}
        }
        output = []
        for proposal in self.proposals:
            item = {**proposal, "status": "unverified", "support": [], "against": []}
            output.append(item)
            matches = [r for r in rows if isinstance(r, dict) and r.get("id") == proposal["id"]]
            if len(matches) != 1:
                continue
            support = _ids(matches[0].get("support"), set(fresh))
            against = _ids(matches[0].get("against"), set(fresh))
            if support is None or against is None or set(support) & set(against):
                continue
            item.update(support=support, against=against)
            if against and support:
                item["status"] = "conflicting"
                continue
            basis = [prior[key] for key in proposal["basis"]]
            checks_used = [fresh[key] for key in support or against]
            if not self._eligible(basis + checks_used):
                continue
            independent = any(
                r["status"] == "observed" and r["tool"] != proposal["test_tool"] for r in basis
            )
            if independent and any(
                row["status"] == "observed" and row["tool"] == proposal["test_tool"]
                for row in checks_used
            ):
                item["status"] = "challenged" if against else "supported"
        return output


def probable_cause(rows: list[dict[str, Any]]) -> str | None:
    """Require a unique supported explanation and tested counterevidence for every rival."""
    if any(row["status"] not in {"supported", "challenged"} for row in rows):
        return None
    supported = [r for r in rows if r["status"] == "supported"]
    if len(supported) != 1:
        return None
    row = supported[0]
    citations = " ".join(f"[{key}]" for key in row["basis"] + row["support"])
    return f"{row['claim']} {citations}"
