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
