#!/usr/bin/env python3
"""Measure how close the YES books of an event sit to their own taker-fee band."""

import argparse
import json
import os
import sys
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path

import collect_books
from band_stats import analyze, format_report
from book_evidence import Evidence, save_json

DATA = Path(__file__).resolve().parent / "data"


def is_integer(value, minimum=0):
    return type(value) is int and value >= minimum


def roster_tokens(header):
    if (
        header.get("type") != "header"
        or type(header.get("version")) is not int
        or header["version"] != 1
        or not is_integer(header.get("interval_ms"), 1)
    ):
        raise ValueError("expected a version 1 header with a positive interval_ms")
    events = header.get("events")
    if not isinstance(events, list) or not events:
        raise ValueError("the header must list the selected events")
    event_ids = set()
    recorded_tokens = {}
    for event in events:
        event_id = event["id"]
        if not isinstance(event_id, str) or not event_id or event_id in event_ids:
            raise ValueError(f"invalid or duplicate event id {event_id!r}")
        if (
            not isinstance(event["title"], str)
            or type(event["complete"]) is not bool
            or not is_integer(event["rate"])
            or event["rate"] not in collect_books.RATES
            or not is_integer(event["discovery_ms"])
        ):
            raise ValueError(f"invalid event metadata for {event_id}")
        legs = event["tokens"]
        if not isinstance(legs, list) or len(legs) < 2:
            raise ValueError(f"expected at least two YES tokens for {event_id}")
        for token in legs:
            identity = collect_books.canonical_token_id(token)
            if identity is None or identity in recorded_tokens:
                raise ValueError(f"expected distinct YES tokens for {event_id}")
            # Earlier recordings can use leading zeros in their book keys.
            recorded_tokens[identity] = token
        event_ids.add(event_id)
    return set(recorded_tokens.values())


def check_poll(poll, tokens, last_seq, last_end):
    seq, start, end = poll["seq"], poll["started_ms"], poll["ended_ms"]
    if (
        poll.get("type") != "poll" or not is_integer(seq) or seq <= last_seq
        or not is_integer(start, last_end) or not is_integer(end, start)
    ):
        raise ValueError("poll sequence or read window is out of order")
    books = poll["books"]
    if not isinstance(books, dict) or books.keys() - tokens:
        raise ValueError("poll contains an unknown YES token")
    for token, book in books.items():
        if (
            not is_integer(book["read_ms"], start) or book["read_ms"] > end
            or not is_integer(book["timestamp_ms"])
            or not collect_books.has_book_hash(book)
        ):
            raise ValueError(f"invalid book identity or time for {token}")
        for side in ("bid", "ask"):
            level = book[side]
            if level is not None and (
                not isinstance(level, list) or len(level) != 2
                or not is_integer(level[0]) or level[0] > 1_000_000
                or not is_integer(level[1], 1)
            ):
                raise ValueError(f"invalid {side} for {token}")
    return seq, end


def collect_polls(events, evidence, run):
    """Rebuild finished polls, then use only future slots when resuming a live run."""
    archive = Evidence(evidence.directory, offline=True)
    for timing in run["polls"]:
        yield collect_books.read_poll(events, timing["seq"], archive, timing["attempt"], timing)
    if evidence.offline:
        return

    manifest = evidence.directory / "run.json"
    interval = run["interval"]
    # Each invocation has separate batch labels. A poll cut short by interruption
    # must not mix cached batches and live books from different sampling slots.
    run["attempt"] += 1
    save_json(manifest, run)
    if run["polls"]:
        anchor = time.monotonic() - (collect_books.now_ms() - run["polls"][0]["ended_ms"]) / 1000
        seq = run["polls"][-1]["seq"] + 1
    else:
        anchor = None
        seq = 0
    while True:
        if anchor is not None:
            elapsed = time.monotonic() - anchor
            seq = max(seq, int(elapsed // interval) + 1)
            if seq * interval > run["duration"]:
                break
            time.sleep(max(0, anchor + seq * interval - time.monotonic()))
        poll = collect_books.read_poll(events, seq, evidence, run["attempt"])
        # The caller validates and saves this poll before the journal advances.
        yield poll
        run["polls"].append({"seq": seq, "attempt": run["attempt"], "started_ms": poll["started_ms"],
                             "ended_ms": poll["ended_ms"]})
        save_json(manifest, run)
        if anchor is None:
            anchor = time.monotonic()
        seq += 1
    run["complete"] = True
    save_json(manifest, run)


def capture(path, events, evidence, run, *, resume=False):
    header = {"type": "header", "version": 1, "interval_ms": run["interval"] * 1000, "events": events}
    tokens = roster_tokens(header)
    with (path.open("w" if resume else "x", encoding="utf-8") if path else nullcontext()) as out:
        def write(row):
            if out:
                out.write(json.dumps(row, separators=(",", ":")) + "\n")
                out.flush()

        write(header)

        def polls():
            seq, end = -1, 0
            for poll in collect_polls(events, evidence, run):
                seq, end = check_poll(poll, tokens, seq, end)
                write(poll)
                print(f"poll {seq}: {len(poll['books'])}/{len(tokens)} books", file=sys.stderr)
                yield poll

        return analyze(header, polls())


def replay(path):
    """Read the pinned roster and book versions without contacting either API."""
    with path.open(encoding="utf-8") as stream:
        def rows():
            for number, line in enumerate(stream, 1):
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError("expected an object")
                    yield number, row
                except ValueError as error:
                    raise ValueError(f"{path}, line {number}: {error}") from error

        data = rows()
        _, header = next(data, (0, {}))
        try:
            tokens = roster_tokens(header)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{path}, line 1: {error}") from error

        def polls():
            seq, end = -1, 0
            for number, poll in data:
                try:
                    seq, end = check_poll(poll, tokens, seq, end)
                except (KeyError, TypeError, ValueError) as error:
                    raise ValueError(f"{path}, line {number}: {error}") from error
                yield poll

        return analyze(header, polls())


def file_path(value):
    path = Path(value)
    if path.parent == Path("."):
        return DATA / path
    if path.parts[0] == "data":
        return DATA.parent / path
    return path


@contextmanager
def writer_lock(directory):
    """Keep one live writer per capture. Closing the descriptor releases the lock on exit."""
    with (directory / "writer.lock").open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError(f"Could not lock recording {directory}: {error}") from error
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record", metavar="FILE", help="new JSONL file in the lesson data directory")
    mode.add_argument("--replay", metavar="FILE", help="analyze an existing JSONL file offline")
    mode.add_argument("--offline", metavar="FILE", help="rebuild from the recording's raw evidence")
    mode.add_argument("--resume", metavar="FILE", help="continue an interrupted raw recording")
    parser.add_argument("--write-jsonl", metavar="FILE", help="save the rebuilt JSONL during --offline")
    parser.add_argument("--events", type=int, default=102, help="target event count (default 102)")
    parser.add_argument("--duration", type=int, default=1800, help="seconds after first read (default 1800)")
    parser.add_argument("--interval", type=int, default=30, help="seconds between polls (default 30)")
    args = parser.parse_args()
    try:
        if args.write_jsonl and not args.offline:
            parser.error("--write-jsonl requires --offline")
        if args.replay:
            print(format_report(replay(file_path(args.replay))))
            return
        if args.events < 1 or args.duration < 0 or args.interval < 1:
            parser.error("events and interval must be positive, duration must be nonnegative")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = file_path(args.record or args.offline or args.resume or f"books-{stamp}.jsonl").resolve()
        if DATA not in path.parents:
            parser.error("use a bare filename or a path inside the lesson data directory")
        directory = path.with_name(path.name + ".evidence")
        if not (args.offline or args.resume):
            if path.exists():
                parser.error(f"recording already exists: {path}")
            directory.mkdir(parents=True)
        with (nullcontext() if args.offline else writer_lock(directory)):
            evidence = Evidence(directory, offline=bool(args.offline))
            manifest = directory / "run.json"
            if args.offline or args.resume:
                run = json.loads(manifest.read_bytes())
                if bool(args.offline) != run["complete"]:
                    parser.error("--offline needs a finished run and --resume needs an unfinished run")
            else:
                run = {"events": args.events, "interval": args.interval, "duration": args.duration,
                       "polls": [], "attempt": 0, "complete": False}
                save_json(manifest, run)
            out = path
            if args.offline:
                out = file_path(args.write_jsonl).resolve() if args.write_jsonl else None
                if out and (DATA not in out.parents or out == path or directory in out.parents):
                    parser.error("write the rebuilt JSONL to a separate file in the lesson data directory")
                if out and out.exists():
                    parser.error(f"output file already exists: {out}")
            events = collect_books.discover(run["events"], evidence)
            if not events:
                raise ValueError("no eligible events discovered")
            rates = Counter(event["rate"] for event in events)
            print(f"Selected {len(events)} events by fee rate (millionths): {dict(sorted(rates.items()))}.",
                  file=sys.stderr)
            print(format_report(capture(out, events, evidence, run, resume=bool(args.resume))))
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
