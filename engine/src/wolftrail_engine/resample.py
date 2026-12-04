"""Second-by-second data from irregular samples.

The grid covers the whole recording, one entry per second. Seconds when the timer was stopped are
inactive and hold NaN (cumulative distance is carried through them). Inside active time, values are
interpolated linearly between samples up to ``MAX_INTERP_GAP_S`` apart; a longer hole stays NaN.
"""

from __future__ import annotations

import math

import numpy as np

from wolftrail_engine.model import BoolArray, FloatArray, RawTrack, Streams1Hz

MAX_INTERP_GAP_S = 30.0


def to_1hz(track: RawTrack) -> Streams1Hz:
    start = math.floor(track.t[0])
    end = math.ceil(track.t[-1])
    grid = np.arange(start, end + 1, dtype=np.float64)

    active: BoolArray = np.zeros(grid.shape[0], dtype=bool)
    for a, b in track.active:
        active |= (grid >= a) & (grid < b)

    channels: dict[str, FloatArray] = {}
    for name, values in track.channels.items():
        resampled = _interpolate(track.t, values, grid)
        if name == "distance":
            resampled = _carry_forward(resampled)
            resampled[~active & np.isnan(resampled)] = np.nan
        else:
            resampled[~active] = np.nan
        channels[name] = resampled
    return Streams1Hz(start_epoch=int(start), active=active, channels=channels)


def _interpolate(t: FloatArray, values: FloatArray, grid: FloatArray) -> FloatArray:
    valid = ~np.isnan(values)
    out: FloatArray = np.full(grid.shape[0], np.nan)
    if not np.any(valid):
        return out
    tv, vv = t[valid], values[valid]
    out[:] = np.interp(grid, tv, vv, left=np.nan, right=np.nan)
    # Blank seconds whose nearest samples on either side are too far apart.
    right = np.searchsorted(tv, grid, side="left")
    exact = (right < tv.shape[0]) & (tv[np.minimum(right, tv.shape[0] - 1)] == grid)
    left = np.clip(right - 1, 0, tv.shape[0] - 1)
    right = np.clip(right, 0, tv.shape[0] - 1)
    too_wide = (tv[right] - tv[left]) > MAX_INTERP_GAP_S
    out[too_wide & ~exact] = np.nan
    return out


def _carry_forward(values: FloatArray) -> FloatArray:
    out = values.copy()
    last = np.nan
    for i in range(out.shape[0]):
        if np.isnan(out[i]):
            out[i] = last
        else:
            last = out[i]
    return out
