"""Made-up workouts whose right answers are worked out by hand.

Every expected number here is plain arithmetic on the scenario (speed x time, sums of seconds), never a
value computed by engine code.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pytest

from wolftrail_engine.model import Activity, PauseSource, SourceFormat
from wolftrail_engine.pipeline import read_activity
from wolftrail_engine.testing.synth import Leg, Pause, Scenario, to_fit, to_gpx, to_tcx

WRITERS: dict[str, Callable[[Scenario], bytes]] = {"fit": to_fit, "gpx": to_gpx, "tcx": to_tcx}
ALL_FORMATS = ["fit", "gpx", "tcx"]


def read(fmt: str, scenario: Scenario) -> Activity:
    return read_activity(WRITERS[fmt](scenario))


@pytest.mark.parametrize("fmt", ALL_FORMATS)
def test_steady_hour_run(fmt: str) -> None:
    scenario = Scenario((Leg(3600, speed_mps=3.0, heart_rate=150, power=250, cadence=85),))
    activity = read(fmt, scenario)
    s = activity.summary

    assert activity.identity.format == SourceFormat(fmt)
    assert activity.sport_family == "run"
    assert s.elapsed_s == 3600
    assert s.timer_s == 3600
    assert s.distance_m == pytest.approx(10_800, abs=0.05)  # 3.0 m/s x 3600 s
    assert s.avg_speed_mps == pytest.approx(3.0, abs=1e-5)
    assert s.avg_heart_rate == pytest.approx(150)
    assert s.max_heart_rate == 150
    assert s.avg_power == pytest.approx(250)
    assert s.avg_cadence == pytest.approx(85)
    assert s.ascent_m == pytest.approx(0, abs=0.01)
    assert s.has_gps
    assert len(activity.streams) == 3601  # seconds 0..3600
    assert int(activity.streams.active.sum()) == 3600


@pytest.mark.parametrize("fmt", ALL_FORMATS)
def test_pause_is_left_out_of_timer_and_distance(fmt: str) -> None:
    scenario = Scenario((Leg(1800, 3.0, heart_rate=140), Pause(300), Leg(1800, 3.0, heart_rate=160)))
    activity = read(fmt, scenario)
    s = activity.summary

    assert s.elapsed_s == 3900  # 1800 + 300 + 1800
    assert s.timer_s == 3600  # the 300 s pause doesn't count
    assert s.distance_m == pytest.approx(10_800, abs=0.05)  # nothing moved during the pause
    assert s.avg_heart_rate == pytest.approx(150)  # 1800 s at 140 and 1800 s at 160
    assert s.max_heart_rate == 160
    expected_source = PauseSource.TIMER_EVENTS if fmt == "fit" else PauseSource.SEGMENTS
    assert activity.track.pause_source == expected_source

    # The paused seconds are inactive and empty on the 1 Hz grid; distance is carried through them.
    paused = slice(1800, 2100)
    assert not activity.streams.active[paused].any()
    assert np.isnan(activity.streams.channels["heart_rate"][paused]).all()
    assert np.all(activity.streams.channels["distance"][paused] == pytest.approx(5_400, abs=0.05))


@pytest.mark.parametrize("fmt", ALL_FORMATS)
def test_smart_recording_gaps_are_not_pauses(fmt: str) -> None:
    scenario = Scenario((Leg(3600, 3.0, heart_rate=150),), record_every_s=4)
    activity = read(fmt, scenario)

    assert activity.summary.timer_s == 3600
    assert activity.summary.distance_m == pytest.approx(10_800, abs=0.05)
    hr = activity.streams.channels["heart_rate"]
    assert int(np.count_nonzero(~np.isnan(hr) & activity.streams.active)) == 3600  # every second filled


@pytest.mark.parametrize("fmt", ALL_FORMATS)
def test_climb_and_descent(fmt: str) -> None:
    scenario = Scenario((Leg(1800, 3.0, climb_m=100), Leg(1800, 3.0, climb_m=-100)))
    activity = read(fmt, scenario)
    # FIT stores altitude in 0.2 m steps, so allow a little.
    assert activity.summary.ascent_m == pytest.approx(100, abs=0.5)
    assert activity.summary.descent_m == pytest.approx(100, abs=0.5)


@pytest.mark.parametrize("fmt", ["fit", "tcx"])
def test_indoor_treadmill_without_positions(fmt: str) -> None:
    scenario = Scenario((Leg(1800, 2.5, heart_rate=140),), origin=None, sub_sport="treadmill")
    activity = read(fmt, scenario)

    assert not activity.summary.has_gps
    assert activity.indoor
    assert activity.sport_family == "run"
    assert activity.summary.distance_source == "device"
    assert activity.summary.distance_m == pytest.approx(4_500, abs=0.05)  # 2.5 m/s x 1800 s


def test_distance_from_gps_when_the_file_has_none() -> None:
    activity = read("fit", Scenario((Leg(3600, 3.0),), device_distance=False))
    assert activity.summary.distance_source == "gps"
    assert activity.summary.distance_m == pytest.approx(10_800, abs=0.05)


def test_fit_without_timer_events_treats_a_hole_as_missing_data_not_a_pause() -> None:
    # Only timer events make a pause in FIT. Without them the 300 s hole is a recording gap.
    scenario = Scenario((Leg(1800, 3.0, heart_rate=140), Pause(300), Leg(1800, 3.0, heart_rate=160)),
                        timer_events=False)
    activity = read("fit", scenario)
    assert activity.track.pause_source == PauseSource.NONE
    assert activity.summary.timer_s == 3900
    hole = slice(1831, 2070)  # more than 30 s from any sample on either side
    assert activity.streams.active[hole].all()
    assert np.isnan(activity.streams.channels["heart_rate"][hole]).all()


@pytest.mark.parametrize(
    ("sport", "sub_sport", "family"),
    [("running", "generic", "run"), ("cycling", "road", "ride"), ("cycling", "indoor_cycling", "ride"),
     ("training", "strength_training", "strength"), ("hiking", "generic", "walk_hike"),
     ("swimming", "lap_swimming", "swim"), ("cross_country_skiing", "generic", "ski")],
)
def test_sport_family(sport: str, sub_sport: str, family: str) -> None:
    scenario = Scenario((Leg(600, 2.0),), sport=sport, sub_sport=sub_sport)
    assert read("fit", scenario).sport_family == family


def test_device_totals_are_kept_next_to_ours() -> None:
    activity = read("fit", Scenario((Leg(1800, 3.0), Pause(300), Leg(1800, 3.0))))
    assert activity.device_totals.timer_s == 3600
    assert activity.device_totals.elapsed_s == 3900
    assert activity.device_totals.distance_m == pytest.approx(10_800, abs=0.01)


def test_identity() -> None:
    activity = read("fit", Scenario((Leg(600, 2.0),), serial_number=3_000_000_777))
    assert activity.identity.fit_type == "activity"
    assert activity.identity.serial_number == 3_000_000_777
    assert activity.identity.time_created is not None
    assert len(activity.identity.sha256) == 64
