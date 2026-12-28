"""Explainable statistics for complete, uniformly spaced gauge and SLI samples."""

from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import fmean, median
from typing import Any


@dataclass(frozen=True, slots=True)
class Series:
    """One bounded series. Reject gaps, duplicates and mixing rather than imputing zeros."""

    start: int
    step: int
    values: tuple[float, ...]

    @classmethod
    def from_samples(cls, rows: object, start: int, end: int, step: int) -> Series:
        if (
            step <= 0
            or end <= start
            or (end - start) % step
            or not isinstance(rows, list)
            or not 6 <= len(rows) <= 31
            or len(rows) != 1 + (end - start) // step
        ):
            raise ValueError("Expected 6 to 31 regularly spaced observations.")
        points: dict[int, float] = {}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Malformed sample.")
            ts, value = row.get("unix_seconds"), row.get("value")
            if (
                not isinstance(ts, (int, float))
                or isinstance(ts, bool)
                or not start <= ts <= end
                or int(ts) != ts
                or not isinstance(value, (int, float))
                or isinstance(value, bool)
                or abs(value) > 1e100
                or not math.isfinite(value)
            ):
                raise ValueError("Invalid timestamp or value.")
            if int(ts) in points:
                raise ValueError("Duplicate timestamp.")
            points[int(ts)] = float(value)
        if sorted(points) != list(range(start, end + 1, step)):
            raise ValueError("Series does not cover the expected grid.")
        return cls(start, step, tuple(points[t] for t in sorted(points)))

    def trend(self) -> dict[str, Any]:
        """Fit a line to elapsed hours and quantify fit independent of metric units."""
        values = self.values
        mean = fmean(values)
        center = (len(values) - 1) / 2
        covariance = sum((i - center) * (v - mean) for i, v in enumerate(values))
        variance = sum((i - center) ** 2 for i in range(len(values)))
        slope = covariance / variance
        spread = sum((v - mean) ** 2 for v in values)
        fit = min(1.0, covariance**2 / (variance * spread)) if spread and variance * spread else 0.0
        direction = (
            "flat"
            if not spread
            else "variable"
            if fit < 0.8
            else "rising"
            if slope > 0
            else "falling"
        )
        return {"direction": direction, "per_hour": slope * 3600 / self.step, "r_squared": fit}

    def summary(
        self,
        *,
        memory: bool = False,
        limit: float | None = None,
        change_at: float | None = None,
        slo: float | None = None,
    ) -> dict[str, Any]:
        trend = self.trend()
        values = self.values
        result: dict[str, Any] = {
            "samples": len(values),
            "first": values[0],
            "last": values[-1],
            "median": median(values),
            "min": min(values),
            "max": max(values),
            "trend": trend,
        }
        if memory:
            # Increasing low-water marks give more support than a single spike.
            n = len(values) // 3
            floors = [min(values[:n]), min(values[n : 2 * n]), min(values[2 * n :])]
            result["memory"] = {
                "low_water_marks": floors,
                "possible_leak": len(values) >= 9
                and min(values) >= 0
                and trend["direction"] == "rising"
                and floors[0] < floors[1] < floors[2],
            }
        if limit is not None:
            forecast: dict[str, Any] = {"limit": limit, "status": "insufficient_trend"}
            if values[-1] >= limit:
                forecast.update(status="at_or_above_limit", hours_remaining=0.0)
            elif trend["direction"] == "rising" and min(values) >= 0 and trend["per_hour"] > 0:
                hours = (limit - values[-1]) / trend["per_hour"]
                if math.isfinite(hours):
                    forecast.update(status="linear_estimate", hours_remaining=hours)
            result["capacity"] = forecast
        if change_at is not None:
            before = [v for i, v in enumerate(values) if self.start + i * self.step < change_at]
            after = values[len(before) :]
            result["change"] = (
                _difference(median(after), median(before))
                if min(len(before), len(after)) >= 3
                else {"status": "insufficient_samples"}
            )
        if slo is not None:
            if not 0 < slo < 100 or min(values) < 0 or max(values) > 1:
                raise ValueError("Expected a valid objective and success fractions.")
            # Exclude the left boundary: each observation ends one equal time slice.
            slices = values[1:]
            recent = max(2, len(slices) // 6)
            result["slo"] = {
                "target_percent": slo,
                "window": _burn(slices, slo, self.step),
                "recent": _burn(slices[-recent:], slo, self.step),
            }
            if change_at is not None:
                result["change"]["verification"] = self._verify_change(change_at, slo)
        return result

    def _verify_change(self, at: float, target: float) -> dict[str, Any]:
        """Compare complete time slices and require sustained success after the change."""
        before = []
        after = []
        for index, value in enumerate(self.values[1:], 1):
            end = self.start + index * self.step
            if end <= at:
                before.append(value)
            elif end - self.step >= at:
                after.append(value)
        result: dict[str, Any] = {
            "before_slices": len(before),
            "after_slices": len(after),
            "target_percent": target,
        }
        if min(len(before), len(after)) < 3:
            return {**result, "status": "insufficient_samples"}

        def below(value: float) -> bool:
            return value * 100 < target and not math.isclose(value * 100, target, rel_tol=1e-14)

        missed = sum(below(value) for value in after)
        result.update(
            before_percent=fmean(before) * 100,
            after_percent=fmean(after) * 100,
            below_target_slices=missed,
        )
        if missed:
            status = "below_target" if below(after[-1]) else "inconsistent"
        elif any(below(value) for value in before):
            status = "back_on_target"
        else:
            status = "maintained_target"
        return {**result, "status": status}


def _burn(values: tuple[float, ...], slo: float, step: int) -> dict[str, Any]:
    failure = fmean(1 - v for v in values)
    return {
        "seconds": len(values) * step,
        "sli_percent": 100 * (1 - failure),
        "burn_rate": failure / ((100 - slo) / 100),
    }


def _difference(current: float, baseline: float) -> dict[str, Any]:
    delta = current - baseline
    percent = delta * 100 / abs(baseline) if baseline else None
    return {
        "current_median": current,
        "baseline_median": baseline,
        "delta": delta,
        "delta_percent": percent if percent is not None and math.isfinite(percent) else None,
    }


def _excursions(series: Series, center: float, threshold: float) -> dict[str, Any]:
    """Measure consecutive same-side samples without extrapolating past the grid."""
    runs: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for index, value in enumerate(series.values):
        delta = value - center
        if abs(delta) <= threshold:
            current = None
            continue
        direction = "high" if delta > 0 else "low"
        at = series.start + series.step * index
        if current is None or current["direction"] != direction:
            current = {"direction": direction, "first_unix_seconds": at, "samples": 0}
            runs.append(current)
        current["samples"] += 1
        current["last_unix_seconds"] = at
        current["span_seconds"] = at - current["first_unix_seconds"]
        current["sustained"] = current["samples"] >= 3
    return {
        "count": len(runs),
        "longest": max(
            runs, key=lambda run: (run["samples"], run["last_unix_seconds"]), default=None
        ),
        "at_end": current,
    }


def compare(current: Series, previous: Series, offset_seconds: int) -> dict[str, Any]:
    """Compare like UTC windows and flag unusual levels using a robust baseline."""
    if (
        current.start - previous.start != offset_seconds
        or current.step != previous.step
        or len(current.values) != len(previous.values)
    ):
        raise ValueError("Windows are not aligned.")
    center = median(previous.values)
    deviation = median(abs(v - center) for v in previous.values)
    # The relative floor avoids overreacting to minor jitter around a stable baseline.
    threshold = max(3 * 1.4826 * deviation, abs(center) * 0.10)
    result = _difference(median(current.values), center)
    result.update(
        median_absolute_deviation=deviation,
        threshold=threshold,
        level="high"
        if result["delta"] > threshold
        else "low"
        if result["delta"] < -threshold
        else "within_band",
        outside_band=sum(abs(v - center) > threshold for v in current.values),
        excursions=_excursions(current, center, threshold),
        latest_outside_band=abs(current.values[-1] - center) > threshold,
    )
    return result
