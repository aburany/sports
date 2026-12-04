"""GPX reader (1.0 and 1.1, with Garmin's and common power extensions).

GPX has no timer events. Each track segment counts as a stretch when the timer ran; the track builder
also treats a long gap inside a segment as a pause.
"""

from __future__ import annotations

from wolftrail_engine.errors import EngineError, ErrorCode, Stage
from wolftrail_engine.model import PauseSource
from wolftrail_engine.readers import xmlsafe
from wolftrail_engine.readers.common import ReaderOutput, SampleBuffer, parse_iso_time

_EXTENSIONS = {"hr", "cad", "atemp", "temp", "power", "watts", "speed"}


def read_gpx(data: bytes) -> ReaderOutput:
    root = xmlsafe.parse(data, Stage.GPX)
    if xmlsafe.local(root.tag) != "gpx":
        raise EngineError(ErrorCode.XML_UNEXPECTED_ROOT, Stage.GPX)

    samples = SampleBuffer()
    segments: list[tuple[int, int]] = []
    sport: str | None = None
    for track in xmlsafe.children(root, "trk"):
        kind = xmlsafe.child_text(track, "type")
        if sport is None and kind and kind.strip():
            sport = kind.strip().lower()[:40]
        for segment in xmlsafe.children(track, "trkseg"):
            first = len(samples)
            for point in xmlsafe.children(segment, "trkpt"):
                t, naive = parse_iso_time(xmlsafe.child_text(point, "time"))
                if t is None:
                    samples.dropped["no_timestamp"] += 1
                    continue
                if naive:
                    samples.dropped["naive_time_taken_as_utc"] += 1
                ext = xmlsafe.descendant_text(point, _EXTENSIONS)
                samples.add(t, {
                    "lat": xmlsafe.to_float(point.get("lat")),
                    "lon": xmlsafe.to_float(point.get("lon")),
                    "altitude": xmlsafe.to_float(xmlsafe.child_text(point, "ele")),
                    "speed": xmlsafe.to_float(ext.get("speed")),
                    "heart_rate": xmlsafe.to_float(ext.get("hr")),
                    "cadence": xmlsafe.to_float(ext.get("cad")),
                    "power": xmlsafe.to_float(ext.get("power") or ext.get("watts")),
                    "temperature": xmlsafe.to_float(ext.get("atemp") or ext.get("temp")),
                })
            if len(samples) > first:
                segments.append((first, len(samples) - 1))

    return ReaderOutput(samples=samples, pause_source=PauseSource.SEGMENTS, segments=segments, sport=sport)
