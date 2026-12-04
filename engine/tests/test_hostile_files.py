"""Broken and hostile files must end in a typed error, quickly, and never in a crash or a hang."""

from __future__ import annotations

import gzip
import time

import pytest

from wolftrail_engine.errors import EngineError, ErrorCode
from wolftrail_engine.loading import load_bytes
from wolftrail_engine.pipeline import read_activity
from wolftrail_engine.testing.synth import Leg, Scenario, to_fit, to_gpx

FIT = to_fit(Scenario((Leg(600, 3.0, heart_rate=150),)))
GPX = to_gpx(Scenario((Leg(600, 3.0, heart_rate=150),)))


def code_of(data: bytes) -> ErrorCode:
    start = time.monotonic()
    with pytest.raises(EngineError) as caught:
        read_activity(data)
    assert time.monotonic() - start < 5, "a broken file must fail fast"
    return caught.value.code


def test_empty_file() -> None:
    assert code_of(b"") == ErrorCode.EMPTY_FILE


def test_unknown_format() -> None:
    assert code_of(b"just some text, not a workout") == ErrorCode.UNKNOWN_FORMAT


@pytest.mark.parametrize("keep", [13, 100, len(FIT) // 2, len(FIT) - 1])
def test_truncated_fit(keep: int) -> None:
    assert code_of(FIT[:keep]) in {ErrorCode.FIT_HEADER_INVALID, ErrorCode.FIT_INTEGRITY_FAILED,
                                   ErrorCode.FIT_DECODE_FAILED, ErrorCode.UNKNOWN_FORMAT}


@pytest.mark.parametrize("position", [20, len(FIT) // 3, len(FIT) // 2, len(FIT) - 3])
def test_flipped_byte_in_fit(position: int) -> None:
    broken = bytearray(FIT)
    broken[position] ^= 0xFF
    assert code_of(bytes(broken)) in {ErrorCode.FIT_INTEGRITY_FAILED, ErrorCode.FIT_DECODE_FAILED}


def test_gzip_bomb_is_refused_without_unpacking_it_all() -> None:
    bomb = gzip.compress(b"\0" * 20_000_000)
    start = time.monotonic()
    with pytest.raises(EngineError) as caught:
        load_bytes(bomb, max_decompressed=1_000_000)
    assert caught.value.code == ErrorCode.DECOMPRESSED_TOO_LARGE
    assert time.monotonic() - start < 2


def test_truncated_gzip() -> None:
    assert code_of(gzip.compress(FIT)[:-20]) == ErrorCode.GZIP_CORRUPT


def test_gzip_with_trailing_bytes() -> None:
    assert code_of(gzip.compress(FIT) + b"garbage") == ErrorCode.GZIP_CORRUPT


def test_too_large_input() -> None:
    with pytest.raises(EngineError) as caught:
        load_bytes(FIT, max_bytes=100)
    assert caught.value.code == ErrorCode.FILE_TOO_LARGE


BILLION_LAUGHS = b"""<?xml version="1.0"?>
<!DOCTYPE gpx [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">
<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;"><!ENTITY d "&c;&c;&c;&c;&c;&c;&c;&c;&c;&c;">]>
<gpx version="1.1"><trk><name>&d;</name></trk></gpx>"""

EXTERNAL_ENTITY = b"""<?xml version="1.0"?>
<!DOCTYPE gpx [<!ENTITY secret SYSTEM "file:///etc/passwd">]>
<gpx version="1.1"><trk><name>&secret;</name></trk></gpx>"""


@pytest.mark.parametrize("data", [BILLION_LAUGHS, EXTERNAL_ENTITY])
def test_unsafe_xml(data: bytes) -> None:
    assert code_of(data) == ErrorCode.XML_UNSAFE


def test_malformed_xml() -> None:
    assert code_of(GPX[: len(GPX) // 2]) == ErrorCode.XML_MALFORMED


def test_gpx_without_points() -> None:
    empty = b'<?xml version="1.0"?><gpx version="1.1"><trk><trkseg/></trk></gpx>'
    assert code_of(empty) == ErrorCode.NO_SAMPLES


def test_activity_spanning_a_month() -> None:
    gpx = (b'<gpx version="1.1"><trk><trkseg>'
           b'<trkpt lat="47.5" lon="19.0"><time>2026-01-01T08:00:00Z</time></trkpt>'
           b'<trkpt lat="47.6" lon="19.0"><time>2026-02-01T08:00:00Z</time></trkpt>'
           b"</trkseg></trk></gpx>")
    assert code_of(gpx) == ErrorCode.ACTIVITY_TOO_LONG


def test_fit_that_is_not_an_activity() -> None:
    from garmin_fit_sdk import Encoder, Profile

    encoder = Encoder()
    encoder.write_mesg({"mesg_num": Profile["mesg_num"]["FILE_ID"], "type": "settings",
                        "manufacturer": "development", "product": 0, "serial_number": 1})
    assert code_of(bytes(encoder.close())) == ErrorCode.NOT_AN_ACTIVITY


def test_fit_activity_without_records() -> None:
    from garmin_fit_sdk import Encoder, Profile

    encoder = Encoder()
    encoder.write_mesg({"mesg_num": Profile["mesg_num"]["FILE_ID"], "type": "activity",
                        "manufacturer": "development", "product": 0, "serial_number": 1})
    assert code_of(bytes(encoder.close())) == ErrorCode.NO_SAMPLES


def test_messy_gpx_times_are_sorted_and_counted() -> None:
    gpx = (b'<gpx version="1.1"><trk><trkseg>'
           b'<trkpt lat="47.5" lon="19.0"><time>2026-01-01T08:00:02Z</time></trkpt>'
           b'<trkpt lat="47.5" lon="19.0"><time>2026-01-01T08:00:00Z</time></trkpt>'
           b'<trkpt lat="47.5" lon="19.0"><time>2026-01-01T08:00:00Z</time></trkpt>'
           b'<trkpt lat="0" lon="0"><time>2026-01-01T08:00:01Z</time></trkpt>'
           b'<trkpt lat="47.5" lon="19.0"><time>not a time</time></trkpt>'
           b"</trkseg></trk></gpx>")
    activity = read_activity(gpx)
    assert activity.summary.sample_count == 3  # 0 s, 1 s, 2 s
    assert activity.track.dropped == {"duplicate_time": 1, "invalid_position": 1, "no_timestamp": 1,
                                      "out_of_order": 1}
