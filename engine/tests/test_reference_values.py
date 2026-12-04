"""Checks against numbers from outside the engine and the test-file builder.

The made-up files are built with the engine's own Earth radius, so on their own they can't catch a
wrong radius or formula. These tests use hand-written files and constants known independently.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

import pytest

from wolftrail_engine.pipeline import read_activity
from wolftrail_engine.testing.synth import Leg, Scenario, to_fit, to_gpx, to_tcx

# One degree of latitude (or of longitude on the equator) on the mean-radius sphere, 6371.0088 km.
# The WGS84 equatorial radius would give 111 319.5 m, so a wrong radius fails this.
ONE_DEGREE_M = 111_194.9


def gpx(*points: tuple[float, float, str]) -> bytes:
    body = "".join(f'<trkpt lat="{lat}" lon="{lon}"><time>{time}</time></trkpt>' for lat, lon, time in points)
    return f'<gpx version="1.1"><trk><trkseg>{body}</trkseg></trk></gpx>'.encode()


def test_one_degree_north() -> None:
    activity = read_activity(gpx((0.0, 10.0, "2026-01-01T08:00:00Z"), (1.0, 10.0, "2026-01-01T08:00:20Z")))
    assert activity.summary.distance_m == pytest.approx(ONE_DEGREE_M, abs=1.0)


def test_one_degree_east_on_the_equator() -> None:
    activity = read_activity(gpx((0.0, 10.0, "2026-01-01T08:00:00Z"), (0.0, 11.0, "2026-01-01T08:00:20Z")))
    assert activity.summary.distance_m == pytest.approx(ONE_DEGREE_M, abs=1.0)


def test_time_zone_offset_and_fractional_seconds() -> None:
    activity = read_activity(gpx((47.5, 19.0, "2026-01-01T10:00:00.500+02:00"),
                                 (47.5001, 19.0, "2026-01-01T10:00:10.500+02:00")))
    assert activity.summary.start_time == datetime(2026, 1, 1, 8, 0, 0, 500_000, tzinfo=UTC)
    assert activity.summary.elapsed_s == pytest.approx(10.0)


@pytest.mark.parametrize("writer", [to_fit, to_gpx, to_tcx])
def test_start_time_and_first_position_read_back(writer: Callable[[Scenario], bytes]) -> None:
    start = datetime(2026, 3, 14, 6, 30, tzinfo=UTC)
    activity = read_activity(writer(Scenario((Leg(600, 3.0),), start=start, origin=(47.5, 19.05))))
    assert activity.summary.start_time == datetime(2026, 3, 14, 6, 30, tzinfo=UTC)
    # FIT stores positions in steps of about 8e-8 degrees.
    assert activity.track.channels["lat"][0] == pytest.approx(47.5, abs=1e-6)
    assert activity.track.channels["lon"][0] == pytest.approx(19.05, abs=1e-6)
