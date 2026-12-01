"""Download the public sample FIT files listed in tests/public_samples.json.

They go to tests/.public-samples/ (ignored by git). Every file comes from the pinned commit and must match
its sha256; a mismatch deletes the download and stops. Only raw.githubusercontent.com is ever contacted.

Run from the repo root:  .venv/bin/python -I engine/scripts/fetch_public_samples.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from urllib.parse import quote, urlparse

HOST = "raw.githubusercontent.com"
TESTS = Path(__file__).resolve().parent.parent / "tests"
MANIFEST = TESTS / "public_samples.json"
TARGET = TESTS / ".public-samples"


def main() -> int:
    manifest = json.loads(MANIFEST.read_text())
    TARGET.mkdir(exist_ok=True)
    for name, entry in manifest["files"].items():
        destination = TARGET / name
        if destination.exists() and _sha256(destination.read_bytes()) == entry["sha256"]:
            print(f"ok       {name}")
            continue
        url = f"https://{HOST}/{manifest['repo']}/{manifest['commit']}/{manifest['folder']}/{quote(name)}"
        if urlparse(url).hostname != HOST:
            print(f"refused  {url}", file=sys.stderr)
            return 1
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        if _sha256(data) != entry["sha256"]:
            print(f"MISMATCH {name}: checksum differs from the manifest; nothing saved", file=sys.stderr)
            return 1
        destination.write_bytes(data)
        print(f"fetched  {name}")
    return 0


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    raise SystemExit(main())
