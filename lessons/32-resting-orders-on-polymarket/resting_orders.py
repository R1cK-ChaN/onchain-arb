#!/usr/bin/env python3
"""Record public YES quotes and trades, or measure a saved window offline."""

import argparse
import json
from pathlib import Path

from markouts import analyze, format_report
from recording import record, write_discovery
from capture_replay import replay


def rows(path):
    with path.open(encoding="utf-8") as recording:
        for number, line in enumerate(recording, 1):
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{path}, line {number}: {error}") from error
            if not isinstance(row, dict):
                raise ValueError(f"{path}, line {number}: expected a JSON object")
            yield row


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", type=Path, metavar="FILE", help="collect a new recording")
    mode.add_argument("--replay", type=Path, metavar="FILE", help="read a saved recording offline")
    mode.add_argument("--offline", type=Path, metavar="RAW_DIR",
                      help="rebuild a window from the saved HTTP and WebSocket evidence")
    parser.add_argument("--write-recording", type=Path, metavar="FILE",
                        help="also write the rebuilt JSON lines and its .markets.json.gz sidecar")
    parser.add_argument("--markets", type=positive_int, default=36, help="markets to sample (default 36)")
    parser.add_argument("--samples", type=positive_int, default=61, help="number of book polls (default 61)")
    parser.add_argument("--interval", type=positive_int, default=30, help="seconds between polls (default 30)")
    parser.add_argument("--horizons", type=positive_int, nargs="+", default=[30, 60, 180],
                        metavar="SECONDS", help="mark each fill at these delays (default 30 60 180)")
    parser.add_argument("--fills", action="store_true", help="also show the inputs and marks of each fill")
    args = parser.parse_args(argv)
    if len(set(args.horizons)) != len(args.horizons):
        parser.error("--horizons must be distinct")

    if args.write_recording and not args.offline:
        parser.error("--write-recording requires --offline")

    try:
        if args.record is not None:
            record(args.record, markets=args.markets, samples=args.samples, interval=args.interval)
        if args.offline:
            normalized, discovery = replay(args.offline)
            result = analyze(normalized, horizons=tuple(args.horizons))
            if args.write_recording:
                path = args.write_recording
                with path.open("w", encoding="utf-8") as out:
                    for row in normalized:
                        print(json.dumps(row, separators=(",", ":")), file=out)
                write_discovery(path.with_name(path.name + ".markets.json.gz"), normalized[0], discovery)
        else:
            result = analyze(rows(args.record or args.replay), horizons=tuple(args.horizons))
    except (OSError, EOFError, ValueError, RuntimeError, KeyError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    print(format_report(result, show_fills=args.fills))


if __name__ == "__main__":
    main()
