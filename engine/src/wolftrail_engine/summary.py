"""Totals computed by the engine. They are compared with the file's own totals later, never copied."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np

from wolftrail_engine.model import BoolArray, FloatArray, RawTrack, Streams1Hz, Summary
from wolftrail_engine.track import interval_ids

# Altitude must move this far from the last turning point before it counts as climbing or descending.
# Smoothing of noisy GPS altitude comes later; this only stops tiny wobbles from adding up.
ASCENT_THRESHOLD_M = 2.0


def summarize(track: RawTrack, streams: Streams1Hz) -> Summary:
    in_active = _active_mask(track)
    distance, source = _distance(track)
    ascent, descent = _ascent(track, in_active)
    timer = float(sum(b - a for a, b in track.active))
    active = streams.active

    return Summary(
        start_time=datetime.fromtimestamp(float(track.t[0]), tz=UTC),
        elapsed_s=float(track.t[-1] - track.t[0]),
        timer_s=timer,
        distance_m=distance,
        distance_source=source,
        ascent_m=ascent,
        descent_m=descent,
        avg_speed_mps=distance / timer if distance is not None and timer > 0 else None,
        avg_heart_rate=_mean(streams.channels.get("heart_rate"), active),
        max_heart_rate=_max(track.channels.get("heart_rate"), in_active),
        avg_power=_mean(streams.channels.get("power"), active),
        max_power=_max(track.channels.get("power"), in_active),
        avg_cadence=_mean(streams.channels.get("cadence"), active, skip_zero=True),
        has_gps="lat" in track.channels,
        sample_count=int(track.t.shape[0]),
    )


def _active_mask(track: RawTrack) -> BoolArray:
    mask: BoolArray = interval_ids(track.t, track.active) >= 0
    return mask


def _distance(track: RawTrack) -> tuple[float | None, str]:
    cumulative = track.channels.get("distance")
    if cumulative is None:
        return None, "none"
    valid = cumulative[~np.isnan(cumulative)]
    if valid.shape[0] < 2:
        return None, "none"
    steps = np.diff(valid)
    # Cumulative distance only grows. If it ever drops (a reset), add up the growth instead.
    total = float(valid[-1] - valid[0]) if np.all(steps >= 0) else float(steps[steps > 0].sum())
    return total, "gps" if "distance" in track.derived else "device"


def _ascent(track: RawTrack, in_active: BoolArray) -> tuple[float | None, float | None]:
    altitude = track.channels.get("altitude")
    if altitude is None:
        return None, None
    values = altitude[in_active & ~np.isnan(altitude)]
    if values.shape[0] < 2:
        return None, None
    up = down = 0.0
    anchor = float(values[0])
    direction = 0
    for value in values[1:]:
        v = float(value)
        if v - anchor >= ASCENT_THRESHOLD_M:
            up += v - anchor
            anchor, direction = v, 1
        elif anchor - v >= ASCENT_THRESHOLD_M:
            down += anchor - v
            anchor, direction = v, -1
    # The last stretch may end short of the threshold; count it if it continues the last trend.
    tail = float(values[-1]) - anchor
    if tail > 0 and direction >= 0:
        up += tail
    elif tail < 0 and direction <= 0:
        down -= tail
    return up, down


def _mean(values: FloatArray | None, active: BoolArray, *, skip_zero: bool = False) -> float | None:
    if values is None:
        return None
    mask = active & ~np.isnan(values)
    if skip_zero:
        mask &= values > 0
    return float(values[mask].mean()) if np.any(mask) else None


def _max(values: FloatArray | None, mask: BoolArray) -> float | None:
    if values is None:
        return None
    chosen = values[mask & ~np.isnan(values)]
    return float(chosen.max()) if chosen.shape[0] else None
