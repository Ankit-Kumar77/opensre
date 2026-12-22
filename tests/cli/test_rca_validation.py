"""Offline incident evidence checks for root cause review."""

import json

import pytest

from core.agent.goals import GoalObservation
from surfaces.cli.investigation.evidence import EvidenceLedger
from surfaces.cli.investigation.hypotheses import Review, probable_cause


@pytest.mark.parametrize(
    ("basis_time", "check_time"),
    [
        ("outside_window", "event"),
        ("event", "outside_window"),
        ("event", "baseline"),
        ("repeat", "event"),
    ],
)
def test_stale_evidence_cannot_confirm_or_dismiss_a_cause(basis_time: str, check_time: str) -> None:
    ledger = EvidenceLedger()
    ledger.records.append({"id": "E1", "tool": "logs", "status": "observed", "timing": basis_time})
    review = Review(ledger, {"logs", "metrics"})
    proposal = {
        "claim": "Queue saturation",
        "basis": ["E1"],
        "prediction": "Queue at capacity",
        "test_tool": "metrics",
    }
    draft = GoalObservation(json.dumps({"hypotheses": [proposal]}), 1, 1, 8)
    assert not review.verify(draft)
    review.nudge(draft)
    ledger.records.append(
        {"id": "E2", "tool": "metrics", "status": "observed", "timing": check_time}
    )
    for side in ("support", "against"):
        check = {"id": "H1", "support": [], "against": [], side: ["E2"]}
        rows = review.results(json.dumps({"checks": [check]}))
        assert rows[0]["status"] == "unverified"
        assert probable_cause(rows) is None
