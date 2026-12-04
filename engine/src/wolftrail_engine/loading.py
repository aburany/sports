"""Loading a file: size limits, gzip, format detection, sha256.

Files are untrusted. Sizes are checked before and during decompression, so a small file that unpacks
into gigabytes is refused early instead of filling memory.
"""

from __future__ import annotations

import hashlib
import re
import zlib
from dataclasses import dataclass
from pathlib import Path

from wolftrail_engine.errors import EngineError, ErrorCode, Stage
from wolftrail_engine.model import SourceFormat

MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 256 * 1024 * 1024

_GZIP_MAGIC = b"\x1f\x8b"
_XML_ROOT = re.compile(rb"<(?:[A-Za-z_][\w.-]*:)?(gpx|TrainingCenterDatabase)[\s>/]")


@dataclass(frozen=True)
class LoadedFile:
    data: bytes  # after decompression
    format: SourceFormat
    sha256: str  # of ``data``, so x.fit and x.fit.gz get the same hash
    was_gzipped: bool


def load_path(path: Path, *, max_bytes: int = MAX_INPUT_BYTES,
              max_decompressed: int = MAX_DECOMPRESSED_BYTES) -> LoadedFile:
    try:
        size = path.stat().st_size
        if size > max_bytes:
            raise EngineError(ErrorCode.FILE_TOO_LARGE, Stage.LOAD, {"limit_bytes": max_bytes})
        with path.open("rb") as handle:
            raw = handle.read(max_bytes + 1)
    except OSError as exc:
        # The OS message holds the full path, and export file names can hold the account name or id.
        raise EngineError(ErrorCode.FILE_UNREADABLE, Stage.LOAD, cause=exc) from exc
    return load_bytes(raw, max_bytes=max_bytes, max_decompressed=max_decompressed)


def load_bytes(raw: bytes, *, max_bytes: int = MAX_INPUT_BYTES,
               max_decompressed: int = MAX_DECOMPRESSED_BYTES) -> LoadedFile:
    if not raw:
        raise EngineError(ErrorCode.EMPTY_FILE, Stage.LOAD)
    if len(raw) > max_bytes:
        raise EngineError(ErrorCode.FILE_TOO_LARGE, Stage.LOAD, {"limit_bytes": max_bytes})
    was_gzipped = raw[:2] == _GZIP_MAGIC
    data = _gunzip(raw, max_decompressed) if was_gzipped else raw
    if not data:
        raise EngineError(ErrorCode.EMPTY_FILE, Stage.LOAD)
    return LoadedFile(data=data, format=detect_format(data), sha256=hashlib.sha256(data).hexdigest(),
                      was_gzipped=was_gzipped)


def detect_format(data: bytes) -> SourceFormat:
    if len(data) >= 12 and data[0] in (12, 14) and data[8:12] == b".FIT":
        return SourceFormat.FIT
    head = data[:4096]
    match = _XML_ROOT.search(head)
    if head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<") and match:
        return SourceFormat.GPX if match.group(1) == b"gpx" else SourceFormat.TCX
    raise EngineError(ErrorCode.UNKNOWN_FORMAT, Stage.LOAD)


def _gunzip(raw: bytes, max_decompressed: int) -> bytes:
    inflater = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    try:
        # Ask for at most one byte more than the limit; anything left over means the file is too big.
        out = inflater.decompress(raw, max_decompressed + 1)
    except zlib.error as exc:
        raise EngineError(ErrorCode.GZIP_CORRUPT, Stage.LOAD, cause=exc) from exc
    if len(out) > max_decompressed or inflater.unconsumed_tail:
        raise EngineError(ErrorCode.DECOMPRESSED_TOO_LARGE, Stage.LOAD, {"limit_bytes": max_decompressed})
    if not inflater.eof:
        raise EngineError(ErrorCode.GZIP_CORRUPT, Stage.LOAD, {"truncated": 1})
    if inflater.unused_data:
        # A second gzip member or trailing bytes: not something a workout archive produces.
        raise EngineError(ErrorCode.GZIP_CORRUPT, Stage.LOAD, {"trailing_bytes": len(inflater.unused_data)})
    return out
