#!/usr/bin/env python3
"""Lesson 20: follow Polymarket order books when YES and NO disagree."""

import argparse
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from evidence import NS_PER_MS, classify, compare, has_paired_quote, request_window_ns


DATA = Path(__file__).resolve().parent / "data"
KINDS = ("gone", "lag", "stable", "endpoints", "unresolved")


def summarize(records):
    """Count market-poll triggers once. Keep the states that identify repeats."""
    rows = iter(records)
    header = next(rows, {})
    if header.get("type") != "header":
        raise ValueError("recording has no header")
    markets = {m["condition"]: m for m in header["markets"]}
    stats = {
        "header": header, "end": None, "counts": Counter(),
        "kinds": dict.fromkeys(KINDS, 0), "events": [],
        "first_poll_ns": None, "last_poll_ns": None,
    }
    counts = stats["counts"]
    pending = {}
    states = {}
    previous_poll = None
    for row in rows:
        if stats["end"] is not None:
            raise ValueError("unexpected records after end")
        if row["type"] == "end":
            stats["end"] = row
        elif row["type"] == "poll":
            poll = row["poll"]
            if previous_poll is not None and poll <= previous_poll:
                raise ValueError(f"out-of-order poll {poll}")
            previous_poll = poll
            start, end = request_window_ns(row)
            if stats["first_poll_ns"] is None:
                stats["first_poll_ns"] = start
            stats["last_poll_ns"] = start
            counts["polls"] += 1
            counts["poll_errors"] += bool(row.get("error"))
            counts["requested"] += len(markets)
            for condition in markets:
                pair = row["pairs"].get(condition)
                if not pair or pair["yes"] is None or pair["no"] is None:
                    counts["missing"] += 1
                    continue
                same_time = str(pair["yes"][0]) == str(pair["no"][0])
                counts["different_time"] += not same_time
                counts["empty"] += pair["empty"]
                # Older polls only recorded whether any of the four sides was empty.
                paired_quote = pair.get("paired_quote", None if pair["empty"] else True)
                comparable = same_time and paired_quote
                if pair["differences"]:
                    at_best = [d for d in pair["differences"] if d["best"]]
                    counts["best_at_trigger"] += bool(at_best)
                    counts["price_at_trigger"] += any(0 in (d["implied"], d["shown"]) for d in at_best)
                    pending[poll, condition] = pair, comparable
                    key = condition, tuple(pair["yes"]), tuple(pair["no"])
                    first_end = states.setdefault(key, end)
                    counts["max_repeat_ms"] = max(counts["max_repeat_ms"], (start - first_end) // NS_PER_MS)
                else:
                    counts["lesson7_pairs"] += comparable is True
                    counts["unknown_pairs"] += comparable is None
        elif row["type"] == "exception":
            key = (row["poll"], row["condition"])
            if key not in pending:
                raise ValueError(f"follow-up without a matching poll trigger: {key}")
            pair, comparable = pending.pop(key)
            trigger = row["trigger"]
            if compare(trigger["yes"], trigger["no"]) != pair["differences"]:
                raise ValueError(f"trigger levels disagree with poll {key}")
            for side in ("yes", "no"):
                book = trigger[side]
                if book["asset_id"] != markets[row["condition"]][side]:
                    raise ValueError(f"trigger {side} asset_id disagrees with market roster {key}")
                if (str(book["timestamp"]), book["hash"]) != (str(pair[side][0]), pair[side][1]):
                    raise ValueError(f"trigger state disagrees with poll {key}")
            eligible = (str(trigger["yes"]["timestamp"]) == str(trigger["no"]["timestamp"])
                        and has_paired_quote(trigger["yes"], trigger["no"]))
            if comparable is not None and eligible != comparable:
                raise ValueError(f"trigger quote availability disagrees with poll {key}")
            comparable = eligible
            event = classify(trigger, row["rounds"])
            counts["rounds"] += len(row["rounds"])
            counts["cross_depth_rounds"] += event["cross_depth_rounds"]
            counts["reproduced_lesson7"] += comparable and event["reproduced_on_both"]
            counts["reappeared"] += event["reappeared"]
            for follow in row["rounds"]:
                for endpoint in ("batch", "single"):
                    sample = follow[endpoint]
                    counts[f"incomplete_{endpoint}"] += any(sample[s] is None for s in ("yes", "no"))
            stats["events"].append(dict(event, poll=key[0], condition=key[1], lesson7=comparable))
        else:
            raise ValueError(f"unknown record type {row['type']!r}")

    if stats["end"] and pending:
        raise ValueError("finished recording has triggers without follow-ups")
    for (poll, condition), (pair, comparable) in pending.items():
        stats["events"].append({
            "poll": poll, "condition": condition, "kind": "unresolved",
            "best": any(d["best"] for d in pair["differences"]),
            "best_price_differs": any(d["best"] and 0 in (d["shown"], d["implied"])
                                      for d in pair["differences"]),
            "lesson7": comparable,
            "last_seen_ms": 0, "first_clear_ms": None,
        })
    for event in stats["events"]:
        stats["kinds"][event["kind"]] += 1
        counts["lesson7_pairs"] += event["lesson7"] is True
        counts["lesson7_triggers"] += event["lesson7"] is True
        counts["unknown_pairs"] += event["lesson7"] is None
        counts["unknown_triggers"] += event["lesson7"] is None
    counts["distinct_triggers"] = len(states)
    return stats


def limits(values):
    return f"{min(values)}..{max(values)}" if values else "-"


def count_range(known, unknown):
    return f"{known}..{known + unknown}" if unknown else str(known)


def report(stats):
    header, end, counts = stats["header"], stats["end"], stats["counts"]
    print(f"{len(header['markets'])} markets | {header['started_utc']} .. "
          f"{end['ended_utc'] if end else 'no end marker (partial recording)'}")
    if counts["polls"]:
        seconds = (stats["last_poll_ns"] - stats["first_poll_ns"]) / 1_000_000_000
        print(f"{counts['polls']} polls over {seconds:.3f} s from first to last poll start")
    print(f"{counts['requested']} pairs requested | {counts['missing']} missing | "
          f"{counts['poll_errors']} poll errors")
    print(f"Among returned pairs: {counts['different_time']} with different timestamps, "
          f"{counts['empty']} with an empty side (can overlap)")
    triggers = count_range(counts["lesson7_triggers"], counts["unknown_triggers"])
    pairs = count_range(counts["lesson7_pairs"], counts["unknown_pairs"])
    print(f"Lesson 7 subset: {triggers} mismatches in {pairs} same-timestamp pairs "
          f"with bids on both books or asks on both books | "
          f"both endpoints repeated the original mismatched states in {counts['reproduced_lesson7']}")
    if counts["unknown_pairs"]:
        print("Subset ranges include older summaries with an empty side and no saved books.")
    print(f"{len(stats['events'])} triggers | {counts['distinct_triggers']} distinct pinned "
          f"pairs | {counts['rounds']} follow-up rounds | incomplete pairs: "
          f"batch {counts['incomplete_batch']}, single {counts['incomplete_single']}")
    print(f"Complete follow-up rounds showing different depth across routes, "
          f"including different timestamps: {counts['cross_depth_rounds']}")
    print(f"At detection: {counts['best_at_trigger']} touched the best level, "
          f"{counts['price_at_trigger']} differed in best price | "
          f"investigations showing a mismatch again after a clear round: {counts['reappeared']}")
    if counts["max_repeat_ms"]:
        print(f"Longest span between scans returning the same mismatched state: "
              f"{counts['max_repeat_ms']} ms or more")
    print("kind          count   lesson 7   at best   price differs   "
          "last seen, ms    next clear, ms   no clear after last mismatch")
    for kind, count in stats["kinds"].items():
        events = [e for e in stats["events"] if e["kind"] == kind]
        clears = [e["first_clear_ms"] for e in events if e["first_clear_ms"] is not None]
        seen = [e["last_seen_ms"] for e in events]
        members = [e["lesson7"] for e in events]
        print(f"{kind:12} {count:6} {count_range(members.count(True), members.count(None)):>10} "
              f"{sum(e['best'] for e in events):9} {sum(e['best_price_differs'] for e in events):15} "
              f"{limits(seen):>15} {limits(clears):>18} {count - len(clears):15}")
    if stats["events"]:
        print("\npoll condition kind best_level best_price_differs last_seen_ms "
              "clear_after_last_mismatch_ms evidence")
    for event in stats["events"]:
        clear = event["first_clear_ms"]
        detail = ""
        if event.get("endpoint"):
            conflict = event["endpoint"]
            detail = f"{conflict['outcome']} {conflict['method']}"
        elif event["kind"] == "stable":
            detail = f"same states for >= {event['stable_span_ms']} ms"
        elif event["kind"] == "lag":
            detail = f"{event['lagging'].upper()} caught up"
        print(event["poll"], event["condition"], event["kind"], "yes" if event["best"] else "no",
              "yes" if event["best_price_differs"] else "no", event["last_seen_ms"],
              clear if clear is not None else "unseen", detail)


def replay(path):
    with path.open(encoding="utf-8") as stream:
        return summarize(json.loads(line) for line in stream)


def data_file(path):
    return DATA / path if path.parent == Path(".") else path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record", type=Path, metavar="FILE", help="write a new JSONL recording")
    mode.add_argument("--replay", type=Path, metavar="FILE", help="analyze a recording offline")
    parser.add_argument("--duration", type=float, default=1800,
                        help="minimum seconds from first to last scan start (default 1800)")
    parser.add_argument("--interval", type=float, default=2, help="seconds between polls (default 2)")
    args = parser.parse_args()
    if args.replay:
        return report(replay(data_file(args.replay)))
    for value in (args.duration, args.interval):
        if not math.isfinite(value) or value <= 0:
            parser.error("duration and interval must be finite positive seconds")
    from capture import capture
    path = data_file(args.record or Path(datetime.now(timezone.utc).strftime("books-%Y%m%dT%H%M%SZ.jsonl")))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        print(f"Recording to {path}", file=sys.stderr, flush=True)

        def emit(row):
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
            stream.flush()

        capture(args.duration, args.interval, emit)
    report(replay(path))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
