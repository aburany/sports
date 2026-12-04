"""Distances on the Earth."""

from __future__ import annotations

import numpy as np

from wolftrail_engine.model import FloatArray

# Mean Earth radius (IUGG). The test-file builder places points with the same radius.
EARTH_RADIUS_M = 6_371_008.8


def haversine_steps(lat: FloatArray, lon: FloatArray) -> FloatArray:
    """Distance in metres between each consecutive pair of points (length n-1)."""
    phi = np.radians(lat)
    lam = np.radians(lon)
    dphi = np.diff(phi)
    dlam = np.diff(lam)
    a = np.sin(dphi / 2) ** 2 + np.cos(phi[:-1]) * np.cos(phi[1:]) * np.sin(dlam / 2) ** 2
    result: FloatArray = 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    return result
