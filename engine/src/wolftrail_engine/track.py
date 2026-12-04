"""Turning a reader's samples into a clean ``RawTrack``: sorted, one sample per time, timer intervals."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from itertools import pairwise

import numpy as np
import numpy.typing as npt

from wolftrail_engine.errors import EngineError, ErrorCode, Stage
from wolftrail_engine.geo import haversine_steps
from wolftrail_engine.model import CHANNELS, FloatArray, PauseSource, RawTrack
from wolftrail_engine.readers.common import ReaderOutput, TimerEventKind

# In GPX and TCX, a gap this long inside a segment is taken as a pause (they carry no timer events).
# Watches with "smart recording" skip seconds, so shorter gaps are only missing samples.
GAP_PAUSE_S = 30.0
# Longer than this is not one workout; it also bounds the size of the 1 Hz grid.
MAX_DURATION_S = 14 * 24 * 3600.0


def build_track(out: ReaderOutput) -> RawTrack:
    if len(out.samples) == 0:
        raise EngineError(ErrorCode.NO_SAMPLES, Stage.TRACK, dict(out.samples.dropped))
    dropped: Counter[str] = Counter(out.samples.dropped)

    t_in = np.asarray(out.samples.t, dtype=np.float64)
    dropped["out_of_order"] += int(np.count_nonzero(np.diff(t_in) < 0))
    order = np.argsort(t_in, kind="stable")
    t_sorted = t_in[order]
    keep = np.ones(t_sorted.shape[0], dtype=bool)
    keep[1:] = np.diff(t_sorted) > 0  # keep the first sample of each timestamp
    dropped["duplicate_time"] += int(np.count_nonzero(~keep))
    index = order[keep]
    t = t_in[index]

    if t[-1] - t[0] > MAX_DURATION_S:
        raise EngineError(ErrorCode.ACTIVITY_TOO_LONG, Stage.TRACK, {"limit_s": int(MAX_DURATION_S)})

    channels: dict[str, FloatArray] = {}
    for name in CHANNELS:
        column = np.asarray(out.samples.columns[name], dtype=np.float64)[index]
        if not np.all(np.isnan(column)):
            channels[name] = column

    if out.timer_events:
        active = _intervals_from_events(out.timer_events, float(t[0]), float(t[-1]))
        source = PauseSource.TIMER_EVENTS
        device_timer = out.device_totals.timer_s
        event_timer = sum(b - a for a, b in active)
        if device_timer and event_timer < 0.5 * device_timer:
            # Some firmware (seen: a Fenix 2 multisport file) writes timer events for one leg only.
            # Events that explain less than half the device's own timer time can't be trusted.
            active = [(float(t[0]), float(t[-1]))]
            source = PauseSource.NONE
            dropped["timer_events_incomplete"] += 1
        elif device_timer and abs(event_timer - device_timer) > max(30.0, 0.05 * device_timer):
            # Kept, but counted: the import report shows how often our timer and the device's differ.
            dropped["timer_differs_from_device"] += 1
    elif out.segments:
        active = _intervals_from_segments(out.samples.t, out.segments)
        source = PauseSource.SEGMENTS
    else:
        active = [(float(t[0]), float(t[-1]))]
        source = PauseSource.NONE
    active = _merge(active)
    if not active:
        # The timer never ran over the samples; fall back to the whole recording, and say so.
        active = [(float(t[0]), float(t[-1]))]
        dropped["no_timer_interval"] += 1

    derived: tuple[str, ...] = ()
    if "distance" not in channels and "lat" in channels and "lon" in channels:
        channels["distance"] = _gps_distance(t, channels["lat"], channels["lon"], active)
        derived = ("distance",)

    return RawTrack(t=t, channels=channels, active=tuple(active), pause_source=source,
                    dropped={k: v for k, v in sorted(dropped.items()) if v}, derived=derived)


def interval_ids(t: FloatArray, active: Sequence[tuple[float, float]]) -> npt.NDArray[np.int64]:
    """Which timer interval each sample belongs to (-1: none). A sample at an interval's end belongs to it."""
    ids = np.full(t.shape[0], -1, dtype=np.int64)
    for i, (a, b) in enumerate(active):
        ids[(t >= a) & (t <= b)] = i
    return ids


def _gps_distance(t: FloatArray, lat: FloatArray, lon: FloatArray,
                  active: Sequence[tuple[float, float]]) -> FloatArray:
    """Cumulative distance along the positions. Steps across a pause, or outside timer time, don't count."""
    out: FloatArray = np.full(t.shape[0], np.nan)
    valid = ~np.isnan(lat) & ~np.isnan(lon)
    if not np.any(valid):
        return out
    ids = interval_ids(t, active)[valid]
    steps = haversine_steps(lat[valid], lon[valid])
    counted = (ids[1:] == ids[:-1]) & (ids[1:] >= 0)
    out[valid] = np.concatenate(([0.0], np.cumsum(np.where(counted, steps, 0.0))))
    return out


def _intervals_from_events(events: list[tuple[float, TimerEventKind]], first: float,
                           last: float) -> list[tuple[float, float]]:
    ordered = sorted(events, key=lambda e: e[0])
    intervals: list[tuple[float, float]] = []
    # If the first timer event is a stop, the timer was already running when recording began.
    running_since: float | None = first if ordered and ordered[0][1] == "stop" else None
    for moment, kind in ordered:
        if kind == "start" and running_since is None:
            running_since = moment
        elif kind == "stop" and running_since is not None:
            intervals.append((running_since, moment))
            running_since = None
    if running_since is not None:
        intervals.append((running_since, max(last, running_since)))
    return [(max(a, first), min(b, last)) for a, b in intervals if min(b, last) > max(a, first)]


def _intervals_from_segments(times: list[float],
                             segments: list[tuple[int, int]]) -> list[tuple[float, float]]:
    intervals: list[tuple[float, float]] = []
    for first, last in segments:
        seg = sorted(times[first:last + 1])
        start = seg[0]
        for before, after in pairwise(seg):
            if after - before > GAP_PAUSE_S:
                intervals.append((start, before))
                start = after
        intervals.append((start, seg[-1]))
    return [(a, b) for a, b in intervals if b > a]


def _merge(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
