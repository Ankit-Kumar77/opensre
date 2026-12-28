from __future__ import annotations

import json

import pytest

from core.domain.correlation.metric_history import Series, compare


def test_alignment_robust_baseline_outliers_and_zero_denominator() -> None:
    current = Series(86400, 60, (110, 110, 110, 110, 110, 160))
    old = Series(0, 60, (100, 100, 100, 100, 100, 5000))
    result = compare(current, old, 86400)
    assert (
        result["level"] == "within_band"
        and result["outside_band"] == 1
        and result["latest_outside_band"]
    )
    zero = compare(current, Series(0, 60, (0,) * 6), 86400)
    assert zero["level"] == "high" and zero["delta_percent"] is None
    with pytest.raises(ValueError):
        compare(current, old, 7 * 86400)


def test_trend_change_and_conditional_forecasts() -> None:
    increasing = Series(0, 600, tuple(float(i) for i in range(1, 13)))
    report = increasing.summary(memory=True, limit=24, change_at=3600)
    assert report["memory"]["possible_leak"]
    assert report["trend"]["per_hour"] == pytest.approx(6)
    assert report["capacity"]["hours_remaining"] == pytest.approx(2)
    assert report["change"]["delta"] == 6
    spikes = Series(0, 60, (1, 2, 9, 1, 2, 8, 1, 3, 12))
    result = spikes.summary(memory=True, limit=30, change_at=1)
    assert result["change"]["status"] == "insufficient_samples"
    assert not result["memory"]["possible_leak"] and "hours_remaining" not in result["capacity"]
    assert spikes.summary(limit=10)["capacity"]["status"] == "at_or_above_limit"
    json.dumps(result, allow_nan=False)


def test_time_slice_burn_rates_do_not_include_left_boundary() -> None:
    series = Series(0, 60, (0.0,) + (1.0,) * 8 + (0.99,) * 2)
    result = series.summary(slo=99.9)["slo"]
    assert result["window"]["burn_rate"] == pytest.approx(2)
    assert result["recent"]["burn_rate"] == pytest.approx(10)
    assert result["window"]["seconds"] == 600
    with pytest.raises(ValueError):
        Series(0, 60, (1.1,) * 6).summary(slo=99.9)


def test_grid_rejects_gaps_duplicates_and_invalid_values() -> None:
    rows = [{"unix_seconds": i * 60, "value": float(i)} for i in reversed(range(6))]
    assert Series.from_samples(rows, 0, 300, 60).values[0] == 0
    for bad in (
        rows[:-1],
        rows[1:] + rows[1:2],
        [*rows[1:], {"unix_seconds": 299, "value": 0}],
        [*rows[1:], {"unix_seconds": 300, "value": float("nan")}],
    ):
        with pytest.raises(ValueError):
            Series.from_samples(bad, 0, 300, 60)


@pytest.mark.parametrize(
    ("after", "status"),
    [
        ((1.0, 1.0, 1.0), "back_on_target"),
        ((1.0, 0.98, 1.0), "inconsistent"),
        ((1.0, 1.0, 0.98), "below_target"),
        ((1.0, 1.0), "insufficient_samples"),
    ],
)
def test_recovery_excludes_straddling_interval(after: tuple[float, ...], status: str) -> None:
    series = Series(0, 60, (1.0, 0.8, 0.9, 0.85, 0.0, *after))
    verification = series.summary(change_at=190, slo=99.0)["change"]["verification"]
    assert verification["status"] == status
    assert verification["before_slices"] == 3
    assert verification["after_slices"] == len(after)
    if len(after) == 3:
        assert verification["before_percent"] == pytest.approx(85)
        assert verification["below_target_slices"] == after.count(0.98)


def test_on_target_before_and_after_does_not_claim_recovery() -> None:
    result = Series(0, 60, (0.0,) + (0.999,) * 6).summary(change_at=180, slo=99.9)
    assert result["change"]["verification"]["status"] == "maintained_target"


def test_excursions_split_on_direction_and_band_reentry() -> None:
    baseline = Series(0, 60, (100,) * 9)
    current = Series(86400, 60, (130, 130, 130, 80, 80, 110, 80, 80, 80))
    runs = compare(current, baseline, 86400)["excursions"]
    assert runs["count"] == 3
    assert (
        runs["at_end"]
        == runs["longest"]
        == {
            "direction": "low",
            "samples": 3,
            "span_seconds": 120,
            "sustained": True,
            "first_unix_seconds": 86760,
            "last_unix_seconds": 86880,
        }
    )
    spike = compare(Series(86400, 60, (100,) * 7 + (200, 100)), baseline, 86400)["excursions"]
    assert spike["at_end"] is None and spike["longest"]["span_seconds"] == 0
    assert not spike["longest"]["sustained"]
    flat = compare(Series(86400, 60, (90, 110, 100) * 3), baseline, 86400)["excursions"]
    assert flat == {"count": 0, "longest": None, "at_end": None}
