"""The same file must always give exactly the same result, and gzip must not change it."""

from __future__ import annotations

import gzip

import numpy as np

from wolftrail_engine.pipeline import read_activity
from wolftrail_engine.testing.synth import Leg, Pause, Scenario, to_fit, to_gpx

SCENARIO = Scenario((Leg(900, 3.2, heart_rate=150, power=240, climb_m=30), Pause(120),
                     Leg(900, 2.8, heart_rate=158, power=210, climb_m=-30)), record_every_s=3)


def test_same_file_twice_gives_identical_output() -> None:
    data = to_fit(SCENARIO)
    first, second = read_activity(data), read_activity(data)
    assert first.summary == second.summary
    assert first.device_totals == second.device_totals
    assert np.array_equal(first.streams.active, second.streams.active)
    assert first.streams.channels.keys() == second.streams.channels.keys()
    for name, values in first.streams.channels.items():
        assert np.array_equal(values, second.streams.channels[name], equal_nan=True), name


def test_gzipped_file_has_the_same_hash_and_result() -> None:
    data = to_gpx(SCENARIO)
    plain, packed = read_activity(data), read_activity(gzip.compress(data))
    assert packed.identity.was_gzipped
    assert not plain.identity.was_gzipped
    assert packed.identity.sha256 == plain.identity.sha256
    assert packed.summary == plain.summary
