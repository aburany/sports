"""Command line: ``wolftrail-engine inspect FILE`` and ``wolftrail-engine structure FILE``.

``inspect`` shows your numbers (start time, distance, heart rate...): for your eyes only.
``structure`` and every error report show no values: safe to paste.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from wolftrail_engine.errors import EngineError
from wolftrail_engine.loading import load_path
from wolftrail_engine.pipeline import read_activity
from wolftrail_engine.structure import describe


def _jsonable(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _inspect(path: Path) -> dict[str, object]:
    activity = read_activity(path)
    return {
        "note": "Contains your own values. Don't paste this; use 'structure' for a report you can share.",
        "format": activity.identity.format.value,
        "sport": activity.sport,
        "sub_sport": activity.sub_sport,
        "sport_family": activity.sport_family,
        "indoor": activity.indoor,
        "pause_source": activity.track.pause_source.value,
        "dropped": activity.track.dropped,
        "summary": asdict(activity.summary),
        "device_totals": asdict(activity.device_totals),
        "seconds": len(activity.streams),
        "channels": sorted(activity.streams.channels),
        "engine_version": activity.engine_version,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wolftrail-engine", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--debug", action="store_true",
                        help="on errors, also print the full traceback (may contain values from the file)")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("inspect", "summary of one workout file (contains your values)"),
                       ("structure", "what the file is made of, no values (safe to paste)")):
        command = commands.add_parser(name, help=text)
        command.add_argument("file", type=Path)
    args = parser.parse_args(argv)

    try:
        result = _inspect(args.file) if args.command == "inspect" else describe(load_path(args.file))
    except EngineError as error:
        print(json.dumps(error.report(), indent=2))
        if args.debug:
            traceback.print_exception(error, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=_jsonable))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
