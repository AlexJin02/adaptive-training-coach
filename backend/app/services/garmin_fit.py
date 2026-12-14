"""Pure FIT-file lap extraction for Garmin running activities.

Garmin's Personal API exposes per-lap data only inside the original activity file, so the
backend downloads that file through the athlete's Garmin MCP server and reads its ``lap``
messages here. Values stay in the FIT file's measured units after the documented scale is
applied; a missing field stays ``None``.

Derived values (all labelled as such where shown):

* Lap grade-adjusted pace. Garmin computes its own GAP on its servers and
does not write a per-lap value to the file, so the lap GAP is an estimate from the file's
distance/altitude records using Minetti et al. (2002)'s energy-cost curve. It is labelled as
an estimate everywhere it is shown.
* Front/back halves: the run split at half its recorded distance, cut point interpolated
  between FIT samples.
* Strides: short bursts found in the per-second record stream (see ``detect_strides``).
* Heart-rate histogram: timer seconds spent at each whole bpm, so any zone model can be
  applied later without re-reading the file.
* Best efforts: the fastest continuous stretch of each standard distance inside the run,
  measured on the watch's record distance (the same distance Garmin shows).
* Streams: a downsampled per-second series for charts, read on demand (``streams``).
"""

from __future__ import annotations

import hashlib
import io
import math
import zipfile
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import datetime
from statistics import median
from typing import Any

import fitdecode

PARSER_VERSION = 5
GAP_METHOD = "MINETTI_2002_FIT_RECORDS"
# Grade is measured across this many metres so GPS/barometric noise does not dominate.
_GRADE_SPAN_M = 30.0
_MAX_GRADE = 0.45
_MAX_FIT_BYTES = 64 * 1024 * 1024


# Stride detection (documented in docs/data-layer.md and repeated in every handoff report).
STRIDE_CANDIDATE_RATIO = 1.25  # smoothed speed >= 1.25 x the run's median moving speed
STRIDE_PEAK_RATIO = 1.55  # best 6-second speed must reach >= 1.55 x median speed
STRIDE_MIN_SECONDS = 5
STRIDE_MAX_SECONDS = 45
STRIDE_SET_GAP_SECONDS = 300  # longer gaps are not a stride recovery
JOG_MAX_RATIO = 1.15  # recovery time counted as jog only at <= 1.15 x median speed
MOVING_MIN_SPEED = 1.5  # m/s (11:07/km); slower samples are walking or standing
# An isolated fast part that begins in the first minute is, by default, the run getting going
# (or GPS settling), not a stride. Evidence is recorded so the label can be checked.
STARTUP_WINDOW_SECONDS = 60.0
STARTUP_SETTLED_RATIO = (0.85, 1.20)  # speed 20-80 s after the fast part vs baseline
NO_POWER_SURGE_RATIO = 1.35  # best 6-s power below this x median moving power
STARTUP_LONG_RAMP_SECONDS = 30.0
STARTUP_MODEST_PEAK_RATIO = 1.80
CLASS_STRIDE = "STRIDE"
CLASS_STARTUP = "STARTUP_ACCELERATION"
_STOP_EVENTS = {"stop", "stop_all", "stop_disable", "stop_disable_all"}


class FitParseError(ValueError):
    pass


@dataclass
class Sample:
    t: float  # timer seconds since the first record, pauses excluded
    d: float  # metres
    v: float | None  # m/s
    hr: float | None
    power: float | None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _positive(value: Any) -> float | None:
    result = _number(value)
    return result if result is not None and result > 0 else None


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def fit_bytes(content: bytes) -> bytes:
    """Return the .fit payload from Garmin's original-file ZIP (or a bare FIT file)."""
    if content[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = [
                    info
                    for info in archive.infolist()
                    if info.filename.lower().endswith(".fit") and not info.is_dir()
                ]
                if not names:
                    raise FitParseError("Garmin's activity file did not contain a .fit file")
                if names[0].file_size > _MAX_FIT_BYTES:
                    raise FitParseError("Garmin's .fit file is unexpectedly large")
                return archive.read(names[0])
        except zipfile.BadZipFile as exc:
            raise FitParseError("Garmin's activity file was not a valid ZIP") from exc
    return content


def _minetti_cost(grade: float) -> float:
    """Energy cost of running (J/kg/m) at a fractional grade (Minetti et al., 2002)."""
    g = max(-_MAX_GRADE, min(_MAX_GRADE, grade))
    return 155.4 * g**5 - 30.4 * g**4 - 43.3 * g**3 + 46.3 * g**2 + 19.5 * g + 3.6


_FLAT_COST = _minetti_cost(0.0)


def _altitude_series(records: list[dict[str, Any]]) -> tuple[list[float], list[float]]:
    distances: list[float] = []
    altitudes: list[float] = []
    for row in records:
        distance = _number(row.get("distance"))
        altitude = _number(row.get("enhanced_altitude", row.get("altitude")))
        if distance is None or altitude is None:
            continue
        if distances and distance < distances[-1]:
            continue
        distances.append(distance)
        altitudes.append(altitude)
    return distances, altitudes


def _altitude_at(distances: list[float], altitudes: list[float], at: float) -> float:
    index = bisect_left(distances, at)
    if index <= 0:
        return altitudes[0]
    if index >= len(distances):
        return altitudes[-1]
    d0, d1 = distances[index - 1], distances[index]
    a0, a1 = altitudes[index - 1], altitudes[index]
    if d1 <= d0:
        return a1
    return a0 + (a1 - a0) * (at - d0) / (d1 - d0)


def _gap_ratio(
    distances: list[float], altitudes: list[float], start: float, end: float
) -> float | None:
    """Flat-equivalent distance divided by real distance between two record distances."""
    if len(distances) < 2 or end - start < 50:
        return None
    lo = bisect_right(distances, start)
    hi = bisect_left(distances, end)
    points = [start, *distances[lo:hi], end]
    real = 0.0
    equivalent = 0.0
    half = _GRADE_SPAN_M / 2
    for left, right in zip(points, points[1:], strict=False):
        step = right - left
        if step <= 0:
            continue
        middle = (left + right) / 2
        a0 = max(distances[0], middle - half)
        a1 = min(distances[-1], middle + half)
        span = a1 - a0
        grade = (
            (_altitude_at(distances, altitudes, a1) - _altitude_at(distances, altitudes, a0)) / span
            if span >= 5
            else 0.0
        )
        real += step
        equivalent += step * _minetti_cost(grade) / _FLAT_COST
    return equivalent / real if real > 0 and equivalent > 0 else None


def _cadence_spm(lap: dict[str, Any], sport: str | None) -> float | None:
    # Running cadence is stored in strides/min (one foot); Garmin Connect shows steps/min.
    strides = _number(lap.get("avg_running_cadence"))
    if strides is None and (lap.get("sport") or sport) == "running":
        strides = _number(lap.get("avg_cadence"))
    if strides is None:
        return None
    fraction = _number(lap.get("avg_fractional_cadence")) or 0.0
    return (strides + fraction) * 2


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def parse_laps(content: bytes) -> dict[str, Any]:
    """Return per-lap running measurements from a Garmin original activity file."""
    raw = fit_bytes(content)
    laps: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    devices: list[dict[str, Any]] = []
    sport: str | None = None
    watch_zones: dict[str, Any] | None = None
    try:
        with fitdecode.FitReader(
            io.BytesIO(raw),
            check_crc=fitdecode.CrcCheck.WARN,
            error_handling=fitdecode.ErrorHandling.WARN,
        ) as reader:
            for frame in reader:
                if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                    continue
                if frame.name == "lap":
                    laps.append({field.name: field.value for field in frame.fields})
                elif frame.name == "record":
                    records.append(
                        {
                            field.name: field.value
                            for field in frame.fields
                            if field.name
                            in {
                                "timestamp",
                                "distance",
                                "enhanced_altitude",
                                "altitude",
                                "enhanced_speed",
                                "speed",
                                "heart_rate",
                                "power",
                            }
                        }
                    )
                elif frame.name == "event":
                    events.append({field.name: field.value for field in frame.fields})
                elif frame.name == "time_in_zone" and watch_zones is None:
                    values = {field.name: field.value for field in frame.fields}
                    if values.get("reference_mesg") == "session":
                        watch_zones = _watch_zones(values)
                elif frame.name in {"device_info", "file_id"}:
                    devices.append(
                        {"message": frame.name, **{f.name: f.value for f in frame.fields}}
                    )
                elif frame.name == "session" and sport is None:
                    sport = next(
                        (str(field.value) for field in frame.fields if field.name == "sport"),
                        None,
                    )
    except fitdecode.FitError as exc:
        raise FitParseError("Garmin's .fit file could not be decoded") from exc
    if not laps:
        raise FitParseError("Garmin's .fit file did not contain any laps")

    if sport is None:
        sport = next((str(lap["sport"]) for lap in laps if lap.get("sport") is not None), None)
    distances, altitudes = _altitude_series(records)
    rows: list[dict[str, Any]] = []
    cumulative_timer = 0.0
    cumulative_distance = 0.0
    for index, lap in enumerate(
        sorted(laps, key=lambda row: (row.get("start_time") is None, row.get("start_time")))
    ):
        timer = _positive(lap.get("total_timer_time"))
        elapsed = _positive(lap.get("total_elapsed_time"))
        distance = _number(lap.get("total_distance"))
        speed = _positive(lap.get("enhanced_avg_speed", lap.get("avg_speed")))
        if speed is None and timer and distance:
            speed = distance / timer
        pace = 1000 / speed if speed else None
        start_distance = cumulative_distance
        cumulative_timer += timer or 0.0
        cumulative_distance += distance or 0.0
        ratio = (
            _gap_ratio(distances, altitudes, start_distance, cumulative_distance)
            if pace and distance
            else None
        )
        step_length = _positive(lap.get("avg_step_length"))
        oscillation = _positive(lap.get("avg_vertical_oscillation"))
        rows.append(
            {
                "lap": index + 1,
                "start_time_utc": _iso(lap.get("start_time")),
                "timer_seconds": _round(timer, 3),
                "elapsed_seconds": _round(elapsed, 3),
                "cumulative_timer_seconds": _round(cumulative_timer, 3),
                "distance_m": _round(distance, 2),
                "average_pace_seconds_per_km": _round(pace, 2),
                "grade_adjusted_pace_seconds_per_km": _round(pace / ratio, 2)
                if pace and ratio
                else None,
                "average_hr": _positive(lap.get("avg_heart_rate")),
                "max_hr": _positive(lap.get("max_heart_rate")),
                "average_power_w": _positive(lap.get("avg_power")),
                "max_power_w": _positive(lap.get("max_power")),
                "average_cadence_spm": _round(_cadence_spm(lap, sport), 1),
                "average_ground_contact_time_ms": _round(_positive(lap.get("avg_stance_time")), 1),
                "average_stride_length_m": _round(step_length / 1000, 3) if step_length else None,
                "average_vertical_oscillation_cm": _round(oscillation / 10, 2)
                if oscillation
                else None,
                "average_vertical_ratio_percent": _round(
                    _positive(lap.get("avg_vertical_ratio")), 2
                ),
                "total_ascent_m": _number(lap.get("total_ascent")),
                "total_descent_m": _number(lap.get("total_descent")),
                "intensity": str(lap["intensity"]) if lap.get("intensity") is not None else None,
                "lap_trigger": str(lap["lap_trigger"])
                if lap.get("lap_trigger") is not None
                else None,
                "workout_step_index": lap.get("wkt_step_index")
                if isinstance(lap.get("wkt_step_index"), int)
                else None,
            }
        )
    samples, pauses = _samples(records, events)
    return {
        "parser_version": PARSER_VERSION,
        "gap_method": GAP_METHOD if distances else None,
        "fit_sha256": hashlib.sha256(raw).hexdigest(),
        "sport": sport,
        "laps": rows,
        "analysis": {**analyse(samples, pauses, devices), "watch_hr_zones": watch_zones},
    }


def _timeline(
    records: list[dict[str, Any]], events: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[float], dict[str, float]]:
    """Records with distance, in time order, each with its timer clock (pauses excluded)."""
    stops = sorted(
        (row["timestamp"], str(row.get("event_type")))
        for row in events
        if row.get("event") == "timer" and isinstance(row.get("timestamp"), datetime)
    )
    paused_intervals: list[tuple[datetime, datetime]] = []
    paused_at: datetime | None = None
    for stamp, kind in stops:
        if kind in _STOP_EVENTS and paused_at is None:
            paused_at = stamp
        elif kind == "start" and paused_at is not None:
            paused_intervals.append((paused_at, stamp))
            paused_at = None
    rows = [
        row
        for row in records
        if isinstance(row.get("timestamp"), datetime) and _number(row.get("distance")) is not None
    ]
    rows.sort(key=lambda row: row["timestamp"])
    if not rows:
        return rows, [], {"count": 0, "seconds": 0.0}
    start = rows[0]["timestamp"]
    clock = []
    for row in rows:
        stamp = row["timestamp"]
        paused = sum(
            (end - begin).total_seconds()
            for begin, end in paused_intervals
            if end <= stamp and begin >= start
        )
        clock.append((stamp - start).total_seconds() - paused)
    inside = [(b, e) for b, e in paused_intervals if start <= b <= rows[-1]["timestamp"]]
    return (
        rows,
        clock,
        {
            "count": len(inside),
            "seconds": round(sum((e - b).total_seconds() for b, e in inside), 1),
        },
    )


def _samples(
    records: list[dict[str, Any]], events: list[dict[str, Any]]
) -> tuple[list[Sample], dict[str, float]]:
    """Per-second samples on a timer clock that excludes paused time."""
    rows, clock, pauses = _timeline(records, events)
    samples = [
        Sample(
            t=t,
            d=float(row["distance"]),
            v=_number(row.get("enhanced_speed", row.get("speed"))),
            hr=_positive(row.get("heart_rate")),
            power=_positive(row.get("power")),
        )
        for row, t in zip(rows, clock, strict=True)
    ]
    return samples, pauses


def _interval(samples: list[Sample]) -> float:
    steps = [b.t - a.t for a, b in zip(samples, samples[1:], strict=False) if b.t > a.t]
    return median(steps) if steps else 1.0


def _weights(samples: list[Sample], step: float) -> list[float]:
    """Seconds each sample represents; long gaps (smart recording, pauses) are capped."""
    result = []
    for index, sample in enumerate(samples):
        nxt = samples[index + 1].t if index + 1 < len(samples) else sample.t + step
        result.append(max(0.0, min(nxt - sample.t, 10.0)))
    return result


def _time_at(samples: list[Sample], distance: float) -> float:
    for left, right in zip(samples, samples[1:], strict=False):
        if right.d >= distance:
            if right.d <= left.d:
                return right.t
            return left.t + (right.t - left.t) * (distance - left.d) / (right.d - left.d)
    return samples[-1].t


def _weighted(values: list[tuple[float | None, float]]) -> float | None:
    usable = [(value, weight) for value, weight in values if value is not None and weight > 0]
    total = sum(weight for _value, weight in usable)
    return round(sum(value * weight for value, weight in usable) / total, 1) if total else None


def _halves(samples: list[Sample], step: float) -> list[dict[str, Any]]:
    if len(samples) < 20:
        return []
    start, end = samples[0], samples[-1]
    total = end.d - start.d
    if total < 1000:
        return []
    middle = start.d + total / 2
    cut = _time_at(samples, middle)
    weights = _weights(samples, step)
    finish = end.t + step
    halves = []
    for label, lo, hi, t0, t1 in (
        ("FIRST", start.d, middle, start.t, cut),
        ("SECOND", middle, end.d, cut, finish),
    ):
        chosen = [
            (sample, weight)
            for sample, weight in zip(samples, weights, strict=True)
            if t0 <= sample.t < t1
        ]
        seconds = t1 - t0
        distance = hi - lo
        halves.append(
            {
                "half": label,
                "distance_m": round(distance, 1),
                "timer_seconds": round(seconds, 1),
                "pace_seconds_per_km": round(seconds / (distance / 1000), 1) if distance else None,
                "average_hr": _weighted([(s.hr, w) for s, w in chosen]),
                "average_power_w": _weighted([(s.power, w) for s, w in chosen]),
            }
        )
    return halves


def _speeds(samples: list[Sample]) -> list[float]:
    """Recorded speed where present, otherwise from distance change."""
    result = []
    for index, sample in enumerate(samples):
        if sample.v is not None:
            result.append(sample.v)
            continue
        prev = samples[index - 1] if index else sample
        nxt = samples[index + 1] if index + 1 < len(samples) else sample
        span = nxt.t - prev.t
        result.append((nxt.d - prev.d) / span if span > 0 else 0.0)
    return result


def _best_window_speed(samples: list[Sample], lo: int, hi: int, seconds: float) -> float | None:
    """Best average speed over ``seconds`` starting at samples lo..hi (distance-based)."""
    best = None
    times = [sample.t for sample in samples[: min(len(samples), hi + int(seconds) * 4 + 8)]]
    for index in range(lo, hi + 1):
        target = samples[index].t + seconds
        if target > samples[-1].t:
            break
        end_index = bisect_left(times, target, lo=index)
        if end_index >= len(samples):
            break
        a, b = samples[end_index - 1], samples[end_index]
        distance = (
            a.d + (b.d - a.d) * (target - a.t) / (b.t - a.t) if b.t > a.t else b.d
        ) - samples[index].d
        speed = distance / seconds
        best = speed if best is None or speed > best else best
    return best


def _best_recorded_speed(samples: list[Sample], lo: int, hi: int, seconds: float) -> float | None:
    """Best mean of the watch's own speed over ``seconds`` starting inside lo..hi."""
    best = None
    for index in range(lo, hi + 1):
        start = samples[index].t
        window = [
            sample.v
            for sample in samples[index : index + int(seconds) * 3 + 3]
            if start <= sample.t < start + seconds and sample.v is not None
        ]
        if len(window) < max(3, int(seconds * 0.6)):
            continue
        speed = sum(window) / len(window)
        best = speed if best is None or speed > best else best
    return best


def detect_strides(samples: list[Sample], step: float) -> tuple[float | None, list[dict[str, Any]]]:
    """Find short accelerations (strides) and the recovery jog after each one.

    1. Baseline = median speed of moving samples (>= 1.5 m/s) over the whole run.
    2. Candidate = contiguous time where 3-sample smoothed speed >= 1.25 x baseline
       (gaps under 3 s merged), lasting 5-45 s.
    3. Kept only if its best 6-second mean of the watch's recorded speed (distance-based
       when the file has no speed) >= 1.55 x baseline.
    4. Fast duration = first to last sample at or above halfway between baseline and that
       best 6-second speed, so the acceleration and deceleration ramps are excluded.
    5. Recovery = end of one fast part to the start of the next (or to the end of the run);
       jog = recovery samples at <= 1.15 x baseline, with their own pace. A gap over five
       minutes is not a stride recovery and is reported as ``NONE``.
    """
    if len(samples) < 30:
        return None, []
    speeds = _speeds(samples)
    moving = [value for value in speeds if value >= MOVING_MIN_SPEED]
    if len(moving) < 30:
        return None, []
    baseline = median(moving)
    smooth = [
        sum(speeds[max(0, i - 1) : i + 2]) / len(speeds[max(0, i - 1) : i + 2])
        for i in range(len(speeds))
    ]
    regions: list[list[int]] = []
    for index, value in enumerate(smooth):
        if value < baseline * STRIDE_CANDIDATE_RATIO:
            continue
        if regions and samples[index].t - samples[regions[-1][1]].t <= 3:
            regions[-1][1] = index
        else:
            regions.append([index, index])
    fast_parts = []
    for lo, hi in regions:
        duration = samples[hi].t - samples[lo].t + step
        if not STRIDE_MIN_SECONDS <= duration <= STRIDE_MAX_SECONDS:
            continue
        peak = _best_recorded_speed(samples, lo, hi, 6.0) or _best_window_speed(
            samples, lo, hi, 6.0
        )
        if peak is None or peak < baseline * STRIDE_PEAK_RATIO:
            continue
        halfway = baseline + (peak - baseline) / 2
        lo2 = max(0, lo - 3)
        hi2 = min(len(samples) - 1, hi + 3)
        fast = [i for i in range(lo2, hi2 + 1) if speeds[i] >= halfway]
        if not fast:
            continue
        fast_parts.append((fast[0], fast[-1], peak))
    weights = _weights(samples, step)
    finish = samples[-1].t + step
    sets = _set_sizes(samples, fast_parts, step)
    powers = [
        s.power for s, v in zip(samples, speeds, strict=True) if s.power and v >= MOVING_MIN_SPEED
    ]
    power_baseline = median(powers) if len(powers) >= 30 else None
    strides = []
    for number, (first, last, peak) in enumerate(fast_parts):
        fast_end = samples[last].t + step
        next_start = samples[fast_parts[number + 1][0]].t if number + 1 < len(fast_parts) else None
        until = next_start if next_start is not None else finish
        isolated = until - fast_end > STRIDE_SET_GAP_SECONDS
        jog = (
            []
            if isolated
            else [
                (samples[i], weights[i], speeds[i])
                for i in range(last + 1, len(samples))
                if samples[i].t < until and speeds[i] <= baseline * JOG_MAX_RATIO
            ]
        )
        jog_seconds = sum(weight for _s, weight, _v in jog)
        jog_distance = sum(speed * weight for _s, weight, speed in jog)
        hr_window = [
            samples[i].hr
            for i in range(first, len(samples))
            if samples[i].t <= fast_end + 15 and samples[i].hr is not None
        ]
        strides.append(
            {
                "stride": number + 1,
                "start_km": round(samples[first].d / 1000, 2),
                "start_timer_seconds": round(samples[first].t, 1),
                "fast_seconds": round(fast_end - samples[first].t, 1),
                "best_6s_pace_seconds_per_km": round(1000 / peak, 1),
                "recovery_seconds": None if isolated else round(until - fast_end, 1),
                "recovery_until": "NONE"
                if isolated
                else "NEXT"
                if next_start is not None
                else "END",
                "jog_seconds": None if isolated else round(jog_seconds, 1),
                "jog_pace_seconds_per_km": round(jog_seconds / (jog_distance / 1000), 1)
                if jog_distance > 0
                else None,
                "max_hr_within_15s": max(hr_window) if hr_window else None,
                **_classify(
                    samples,
                    speeds,
                    first,
                    last,
                    fast_end,
                    peak / baseline,
                    baseline,
                    power_baseline,
                    sets[number],
                ),
            }
        )
    return round(1000 / baseline, 1), strides


def _set_sizes(
    samples: list[Sample], parts: list[tuple[int, int, float]], step: float
) -> list[int]:
    """How many fast parts share each part's set (neighbours within the recovery gap)."""
    groups: list[list[int]] = []
    for index, (first, _last, _peak) in enumerate(parts):
        if groups:
            previous_end = samples[parts[index - 1][1]].t + step
            if samples[first].t - previous_end <= STRIDE_SET_GAP_SECONDS:
                groups[-1].append(index)
                continue
        groups.append([index])
    sizes = [1] * len(parts)
    for group in groups:
        for index in group:
            sizes[index] = len(group)
    return sizes


def _best_power(samples: list[Sample], first: int, last: int, seconds: float = 6.0) -> float | None:
    best = None
    for index in range(first, last + 1):
        start = samples[index].t
        window = [
            s.power
            for s in samples[index : index + int(seconds) * 3 + 3]
            if start <= s.t < start + seconds and s.power is not None
        ]
        if len(window) >= 3:
            value = sum(window) / len(window)
            best = value if best is None or value > best else best
    return best


def _classify(
    samples: list[Sample],
    speeds: list[float],
    first: int,
    last: int,
    fast_end: float,
    peak_ratio: float,
    baseline: float,
    power_baseline: float | None,
    set_size: int,
) -> dict[str, Any]:
    """Label a fast part STRIDE or STARTUP_ACCELERATION, with the evidence used.

    An isolated fast part starting in the first 60 s is STARTUP_ACCELERATION by default.
    Confidence is HIGH when at least two of these also point to the run getting going:
    it settles straight into steady running (no jog), it has no matching power surge,
    it is a long ramp (> 30 s) or its peak is modest (< 1.8 x baseline).
    """
    start = samples[first].t - samples[0].t
    fast_seconds = fast_end - samples[first].t
    after = [
        speeds[i]
        for i in range(last + 1, len(samples))
        if fast_end + 20 <= samples[i].t <= fast_end + 80
    ]
    exit_ratio = median(after) / baseline if len(after) >= 10 else None
    best_power = _best_power(samples, first, last)
    power_ratio = best_power / power_baseline if best_power and power_baseline else None
    evidence = {
        "start_seconds": round(start, 1),
        "fast_seconds": round(fast_seconds, 1),
        "peak_speed_ratio": round(peak_ratio, 2),
        "peak_power_ratio": round(power_ratio, 2) if power_ratio else None,
        "exit_speed_ratio": round(exit_ratio, 2) if exit_ratio else None,
        "set_size": set_size,
    }
    reasons = []
    in_startup = start < STARTUP_WINDOW_SECONDS
    if in_startup:
        reasons.append("STARTS_IN_FIRST_60S")
    reasons.append("ISOLATED" if set_size == 1 else "PART_OF_SET")
    settles = (
        exit_ratio is not None
        and STARTUP_SETTLED_RATIO[0] <= exit_ratio <= STARTUP_SETTLED_RATIO[1]
    )
    no_power = power_ratio is not None and power_ratio < NO_POWER_SURGE_RATIO
    long_ramp = fast_seconds > STARTUP_LONG_RAMP_SECONDS
    modest = peak_ratio < STARTUP_MODEST_PEAK_RATIO
    if settles:
        reasons.append("SETTLES_TO_STEADY_PACE")
    if power_ratio is not None:
        reasons.append("NO_MATCHING_POWER_SURGE" if no_power else "POWER_SURGE")
    if long_ramp:
        reasons.append("LONG_RAMP")
    if modest:
        reasons.append("MODEST_PEAK")
    if in_startup and set_size == 1:
        support = sum((settles, no_power, long_ramp, modest))
        return {
            "classification": CLASS_STARTUP,
            "classification_confidence": "HIGH" if support >= 2 else "MEDIUM",
            "classification_reasons": reasons,
            "classification_evidence": evidence,
        }
    confident = set_size >= 2 and not no_power
    # Ramp, peak and settling only argue for a startup; for a stride keep timing, set and power.
    stride_reasons = [
        code
        for code in reasons
        if code in {"STARTS_IN_FIRST_60S", "ISOLATED", "PART_OF_SET", "POWER_SURGE"}
        or code == "NO_MATCHING_POWER_SURGE"
    ]
    return {
        "classification": CLASS_STRIDE,
        "classification_confidence": "HIGH" if confident else "MEDIUM",
        "classification_reasons": stride_reasons,
        "classification_evidence": evidence,
    }


def _devices(devices: list[dict[str, Any]]) -> dict[str, Any]:
    creator = next(
        (
            row
            for row in devices
            if row["message"] == "file_id"
            or (row["message"] == "device_info" and row.get("device_index") == "creator")
        ),
        {},
    )
    heart = next(
        (
            row
            for row in devices
            if row["message"] == "device_info"
            and "heart_rate"
            in {str(row.get("antplus_device_type")), str(row.get("ble_device_type"))}
        ),
        None,
    )
    product = creator.get("garmin_product") or creator.get("product_name") or creator.get("product")
    return {
        "device": str(product) if product is not None else None,
        "hr_sensor": (
            {
                "product": str(heart.get("garmin_product") or heart.get("product") or "UNKNOWN"),
                "source_type": str(heart.get("source_type") or "UNKNOWN"),
            }
            if heart
            else None
        ),
    }


def analyse(
    samples: list[Sample], pauses: dict[str, float], devices: list[dict[str, Any]]
) -> dict[str, Any]:
    step = _interval(samples) if samples else 1.0
    baseline, strides = detect_strides(samples, step)
    return {
        "samples": len(samples),
        "sample_interval_seconds": round(step, 2),
        "samples_with_hr": sum(1 for s in samples if s.hr is not None),
        "samples_with_power": sum(1 for s in samples if s.power is not None),
        "samples_with_speed": sum(1 for s in samples if s.v is not None),
        "record_distance_m": round(samples[-1].d - samples[0].d, 1) if samples else None,
        "record_timer_seconds": round(samples[-1].t - samples[0].t + step, 1) if samples else None,
        "pauses": pauses,
        "halves": _halves(samples, step),
        "stride_baseline_pace_seconds_per_km": baseline,
        "strides": strides,
        "hr_histogram": hr_histogram(samples, step),
        "best_efforts": best_efforts(samples),
        **_devices(devices),
    }


def _watch_zones(values: dict[str, Any]) -> dict[str, Any]:
    """The heart-rate zone settings the watch used for this run, as written in the file."""
    bounds = values.get("hr_zone_high_boundary")
    return {
        "calc_type": str(values["hr_calc_type"]) if values.get("hr_calc_type") else None,
        "max_hr": _positive(values.get("max_heart_rate")),
        "threshold_hr": _positive(values.get("threshold_heart_rate")),
        "resting_hr": _positive(values.get("resting_heart_rate")),
        "zone_high_bpm": [int(b) for b in bounds if isinstance(b, int | float)]
        if isinstance(bounds, tuple | list)
        else [],
    }


def hr_histogram(samples: list[Sample], step: float) -> dict[str, float]:
    """Timer seconds at each whole bpm (pauses excluded, long recording gaps capped)."""
    result: dict[int, float] = {}
    for sample, weight in zip(samples, _weights(samples, step), strict=True):
        if sample.hr is None or weight <= 0:
            continue
        bpm = int(round(sample.hr))
        result[bpm] = result.get(bpm, 0.0) + weight
    return {str(bpm): round(seconds, 1) for bpm, seconds in sorted(result.items())}


# Standard distances in metres, with names as shown in the app.
BEST_EFFORT_DISTANCES: tuple[tuple[str, float], ...] = (
    ("400m", 400.0),
    ("1K", 1000.0),
    ("1 mile", 1609.344),
    ("3K", 3000.0),
    ("5K", 5000.0),
    ("10K", 10000.0),
    ("15K", 15000.0),
    ("Half marathon", 21097.5),
    ("30K", 30000.0),
    ("Marathon", 42195.0),
)
# Faster than this is a GPS jump, not running (2:34/km for <= 1 mile, 2:47/km beyond).
_MAX_EFFORT_SPEED_SHORT = 6.5
_MAX_EFFORT_SPEED_LONG = 6.0
# A single record-to-record step faster than this is a GPS jump; windows containing one
# are skipped so the best real effort is still found.
_MAX_STEP_SPEED = 10.0


def best_efforts(samples: list[Sample]) -> list[dict[str, Any]]:
    """Fastest continuous stretch of each standard distance, end point interpolated."""
    usable = [s for s in samples if s.d is not None]
    if len(usable) < 2:
        return []
    total = usable[-1].d - usable[0].d
    # bad[k] = number of impossible steps among the first k steps (step k joins k and k+1)
    bad = [0]
    for left, right in zip(usable, usable[1:], strict=False):
        dt = right.t - left.t
        jump = right.d - left.d
        impossible = jump > _MAX_STEP_SPEED * max(dt, 1.0) or (dt <= 0 and jump > _MAX_STEP_SPEED)
        bad.append(bad[-1] + int(impossible))
    results = []
    for name, distance in BEST_EFFORT_DISTANCES:
        cap = _MAX_EFFORT_SPEED_SHORT if distance <= 1609.344 else _MAX_EFFORT_SPEED_LONG
        if total + 1e-6 < distance:
            break
        best: tuple[float, int, float] | None = None
        j = 0
        for i, first in enumerate(usable):
            target = first.d + distance
            j = max(j, i + 1)
            while j < len(usable) and usable[j].d < target:
                j += 1
            if j >= len(usable):
                break
            left, right = usable[j - 1], usable[j]
            if right.d > left.d:
                end_t = left.t + (right.t - left.t) * (target - left.d) / (right.d - left.d)
            else:
                end_t = right.t
            seconds = end_t - first.t
            if seconds <= 0 or bad[j] - bad[i] or distance / seconds > cap:
                continue
            if best is None or seconds < best[0]:
                best = (seconds, i, end_t)
        if best is None:
            continue
        seconds, start_index, end_t = best
        start = usable[start_index]
        window = [s.hr for s in usable[start_index:] if s.t <= end_t and s.hr is not None]
        results.append(
            {
                "name": name,
                "distance_m": distance,
                "seconds": round(seconds, 1),
                "pace_seconds_per_km": round(seconds / (distance / 1000), 1),
                "start_km": round((start.d - usable[0].d) / 1000, 2),
                "start_timer_seconds": round(start.t, 1),
                "average_hr": round(sum(window) / len(window), 1) if window else None,
            }
        )
    return results


_STREAM_FIELDS = {
    "timestamp",
    "distance",
    "enhanced_altitude",
    "altitude",
    "enhanced_speed",
    "speed",
    "heart_rate",
    "power",
    "cadence",
    "fractional_cadence",
    "stance_time",
    "vertical_oscillation",
    "step_length",
}
STREAM_MAX_POINTS = 1500
_PACE_SMOOTH_SECONDS = 15.0


def streams(content: bytes, max_points: int = STREAM_MAX_POINTS) -> dict[str, Any]:
    """Downsampled series for charts: timer clock, distance, pace, HR, elevation and form."""
    raw = fit_bytes(content)
    records: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    sport: str | None = None
    try:
        with fitdecode.FitReader(
            io.BytesIO(raw),
            check_crc=fitdecode.CrcCheck.WARN,
            error_handling=fitdecode.ErrorHandling.WARN,
        ) as reader:
            for frame in reader:
                if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                    continue
                if frame.name == "record":
                    records.append(
                        {f.name: f.value for f in frame.fields if f.name in _STREAM_FIELDS}
                    )
                elif frame.name == "event":
                    events.append({f.name: f.value for f in frame.fields})
                elif frame.name == "session" and sport is None:
                    sport = next((str(f.value) for f in frame.fields if f.name == "sport"), None)
    except fitdecode.FitError as exc:
        raise FitParseError("Garmin's .fit file could not be decoded") from exc
    rows, clock, _pauses = _timeline(records, events)
    if not rows:
        return {"points": 0, "series": {}}
    origin = float(rows[0]["distance"])
    speeds = []
    for index, row in enumerate(rows):
        recorded = _number(row.get("enhanced_speed", row.get("speed")))
        if recorded is None:
            prev = rows[index - 1] if index else row
            nxt = rows[index + 1] if index + 1 < len(rows) else row
            span = clock[min(index + 1, len(rows) - 1)] - clock[max(index - 1, 0)]
            recorded = (
                (float(nxt["distance"]) - float(prev["distance"])) / span if span > 0 else None
            )
        speeds.append(recorded)
    # Pace is smoothed over a centred window, as watches do, so GPS jitter does not dominate.
    smooth: list[float | None] = []
    lo = hi = 0
    total = 0.0
    count = 0
    for t in clock:
        while hi < len(clock) and clock[hi] <= t + _PACE_SMOOTH_SECONDS / 2:
            if speeds[hi] is not None:
                total += speeds[hi]
                count += 1
            hi += 1
        while clock[lo] < t - _PACE_SMOOTH_SECONDS / 2:
            if speeds[lo] is not None:
                total -= speeds[lo]
                count -= 1
            lo += 1
        smooth.append(total / count if count else None)
    running = sport in {None, "running"}
    point_rows = []
    for row, t, speed in zip(rows, clock, smooth, strict=True):
        cadence = _number(row.get("cadence"))
        if cadence is not None:
            cadence += _number(row.get("fractional_cadence")) or 0.0
            if running:
                cadence *= 2
        altitude = _number(row.get("enhanced_altitude", row.get("altitude")))
        step = _positive(row.get("step_length"))
        oscillation = _positive(row.get("vertical_oscillation"))
        point_rows.append(
            {
                "t": t,
                "d": (float(row["distance"]) - origin) / 1000,
                "pace": 1000 / speed if speed and speed >= MOVING_MIN_SPEED else None,
                "hr": _positive(row.get("heart_rate")),
                "elevation": altitude,
                "cadence": cadence if cadence else None,
                "power": _positive(row.get("power")),
                "gct": _positive(row.get("stance_time")),
                "stride": step / 1000 if step else None,
                "vertical_oscillation": oscillation / 10 if oscillation else None,
            }
        )
    bucket = max(1, math.ceil(len(point_rows) / max_points))
    keys = [
        "t",
        "d",
        "pace",
        "hr",
        "elevation",
        "cadence",
        "power",
        "gct",
        "stride",
        "vertical_oscillation",
    ]
    series: dict[str, list[float | None]] = {key: [] for key in keys}
    for start in range(0, len(point_rows), bucket):
        chunk = point_rows[start : start + bucket]
        for key in keys:
            values = [row[key] for row in chunk if row[key] is not None]
            digits = 3 if key in {"d", "stride"} else 1
            series[key].append(round(sum(values) / len(values), digits) if values else None)
    return {"points": len(series["t"]), "bucket_samples": bucket, "series": series}
