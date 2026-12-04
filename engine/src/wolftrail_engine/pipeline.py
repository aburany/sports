"""Reading one workout file from start to end: load, read, clean, resample, total up."""

from __future__ import annotations

from pathlib import Path

from wolftrail_engine.errors import EngineError, ErrorCode, Stage
from wolftrail_engine.loading import LoadedFile, load_bytes, load_path
from wolftrail_engine.model import Activity, FileIdentity, SourceFormat
from wolftrail_engine.readers.common import ReaderOutput
from wolftrail_engine.readers.fit import read_fit
from wolftrail_engine.readers.gpx import read_gpx
from wolftrail_engine.readers.tcx import read_tcx
from wolftrail_engine.resample import to_1hz
from wolftrail_engine.sports import family, is_indoor
from wolftrail_engine.summary import summarize
from wolftrail_engine.track import build_track
from wolftrail_engine.version import ENGINE_VERSION


def read_activity(source: Path | bytes) -> Activity:
    """Read one workout file. Raises ``EngineError`` (and only that) when it can't."""
    loaded = load_path(source) if isinstance(source, Path) else load_bytes(source)
    try:
        return _read_loaded(loaded)
    except EngineError:
        raise
    except Exception as exc:
        # Nothing else may leave the engine: a raw message could quote a value from the file.
        raise EngineError(ErrorCode.INTERNAL, Stage.SUMMARY, cause=exc) from exc


def _read_loaded(loaded: LoadedFile) -> Activity:
    reader = {SourceFormat.FIT: read_fit, SourceFormat.GPX: read_gpx, SourceFormat.TCX: read_tcx}
    out: ReaderOutput = reader[loaded.format](loaded.data)
    track = build_track(out)
    streams = to_1hz(track)
    summary = summarize(track, streams)
    identity = FileIdentity(
        sha256=loaded.sha256,
        format=loaded.format,
        was_gzipped=loaded.was_gzipped,
        fit_type=out.fit_type,
        manufacturer=out.manufacturer,
        product=out.product,
        serial_number=out.serial_number,
        time_created=out.time_created,
    )
    return Activity(
        identity=identity,
        sport=out.sport,
        sub_sport=out.sub_sport,
        sport_family=family(out.sport, out.sub_sport),
        indoor=is_indoor(out.sub_sport, summary.has_gps),
        track=track,
        streams=streams,
        summary=summary,
        device_totals=out.device_totals,
        engine_version=ENGINE_VERSION,
    )
