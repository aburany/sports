"""FIT rules learned from real-device files, tested on made-up files so they hold without the samples."""

from __future__ import annotations

import pytest
from garmin_fit_sdk import CrcCalculator

from wolftrail_engine.errors import EngineError, ErrorCode
from wolftrail_engine.model import DeviceTotals, PauseSource
from wolftrail_engine.pipeline import read_activity
from wolftrail_engine.readers.common import ReaderOutput, SampleBuffer
from wolftrail_engine.readers.fit import integrity_ok
from wolftrail_engine.testing.synth import Leg, Scenario, to_fit
from wolftrail_engine.track import build_track

FIT = to_fit(Scenario((Leg(600, 3.0, heart_rate=150),)))


def with_header_crc(data: bytes, value: int) -> bytes:
    """Set the header CRC, then recompute the file CRC, which covers the header too."""
    assert data[0] == 14
    body = data[:12] + value.to_bytes(2, "little") + data[14:-2]
    return body + CrcCalculator.calculate_crc(body, 0, len(body)).to_bytes(2, "little")


def test_header_crc_zero_means_not_computed_and_is_accepted() -> None:
    zeroed = with_header_crc(FIT, 0)
    assert integrity_ok(zeroed)
    assert read_activity(zeroed).summary.timer_s == 600


def test_a_wrong_nonzero_header_crc_is_refused() -> None:
    good = int.from_bytes(FIT[12:14], "little")
    assert good == CrcCalculator.calculate_crc(FIT, 0, 12)
    broken = with_header_crc(FIT, good ^ 0x0101)
    with pytest.raises(EngineError) as caught:
        read_activity(broken)
    assert caught.value.code == ErrorCode.FIT_INTEGRITY_FAILED


def test_chained_fit_files_pass_the_integrity_check() -> None:
    assert integrity_ok(FIT + FIT)
    assert not integrity_ok(FIT + FIT[:-1])
    assert not integrity_ok(FIT + b"\x00")


def _thousand_seconds(events_start: float) -> ReaderOutput:
    samples = SampleBuffer()
    for second in range(0, 1001):
        samples.add(1_000_000.0 + second, {"heart_rate": 140.0})
    # One start/stop pair, while the device says its timer ran 1000 s.
    return ReaderOutput(samples=samples, pause_source=PauseSource.TIMER_EVENTS,
                        timer_events=[(events_start, "start"), (1_001_000.0, "stop")],
                        device_totals=DeviceTotals(timer_s=1000.0))


def test_timer_events_that_explain_too_little_are_not_trusted() -> None:
    track = build_track(_thousand_seconds(1_000_900.0))  # events cover 100 s of 1000
    assert track.pause_source == PauseSource.NONE
    assert track.active == ((1_000_000.0, 1_001_000.0),)
    assert track.dropped == {"timer_events_incomplete": 1}


def test_timer_events_that_explain_most_are_kept_but_the_gap_is_counted() -> None:
    track = build_track(_thousand_seconds(1_000_400.0))  # events cover 600 s of 1000
    assert track.pause_source == PauseSource.TIMER_EVENTS
    assert track.active == ((1_000_400.0, 1_001_000.0),)
    assert track.dropped == {"timer_differs_from_device": 1}


def test_timer_events_that_match_the_device_leave_no_note() -> None:
    track = build_track(_thousand_seconds(1_000_010.0))  # 990 s of 1000: within tolerance
    assert track.dropped == {}
