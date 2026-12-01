"""Compare each selected event's Gamma fields at discovery and after the last poll."""

import argparse
from collections import Counter
import json
from pathlib import Path
import time
from urllib.parse import urlencode

from band_stats import utc
from book_evidence import Evidence
import collect_books as books


def metadata(event):
    tradable = [market for market in event["markets"] if books.is_tradable(market)]
    return {
        "group": event.get("negRiskMarketID"),
        "eligible": books.event_spec(event, 0) is not None,
        "complete": books.is_complete(event),
        "rates": {books.yes_token(m): books.fee_rate(m) for m in tradable},
        "minima": {books.yes_token(m): m.get("orderMinSize") for m in tradable},
    }


def check(directory, offline):
    run = json.loads((directory / "run.json").read_bytes())
    if not run["complete"] or not run["polls"]:
        raise ValueError("the book sample must finish before the Gamma recheck")
    original = {}
    listed = set()
    rates = Counter()
    discovery_times = []

    def observe(page):
        discovery_times.append(page["discovery_ms"])
        for event in page["events"]:
            event_id = str(event["id"])
            listed.add(event_id)
            if event_id not in original:
                spec = books.event_spec(event, page["discovery_ms"])
                if spec:
                    original[event_id] = metadata(event)
                    rates[spec["rate"]] += 1

    roster = books.discover(run["events"], Evidence(directory, offline=True), on_page=observe)
    ids = [spec["id"] for spec in roster]
    evidence = Evidence(directory / "recheck", offline=offline)
    changes = {}
    read_times = []
    for start in range(0, len(ids), 25):
        if start and not offline:
            time.sleep(books.PAUSE)
        batch = ids[start:start + 25]
        query = urlencode({"id": batch, "limit": len(batch)}, doseq=True)
        reply = evidence.request_json(f"roster-{start:04d}", f"{books.EVENTS_URL}?{query}")
        if not isinstance(reply, list):
            raise ValueError("Gamma did not return an event list")
        read_times.append(evidence.last_read_ms)
        seen = set()
        for event in reply:
            event_id = str(event["id"])
            if event_id not in batch or event_id in seen:
                raise ValueError(f"unexpected or duplicate Gamma event {event_id}")
            seen.add(event_id)
            before = original[event_id]
            after = metadata(event)
            if before != after:
                changes[event_id] = [field for field in before if before[field] != after[field]]
        for missing in set(batch) - seen:
            changes[missing] = ["event missing"]
    if min(read_times) < run["polls"][-1]["ended_ms"]:
        raise ValueError("Gamma recheck predates the last poll")
    return {
        "discovery_page_count": len(discovery_times),
        "discovery_page_receipts_utc": [utc(discovery_times[0]), utc(discovery_times[-1])],
        "distinct_listed": len(listed),
        "eligible_by_fee_millionths": dict(rates),
        "selected_by_fee_millionths": dict(Counter(spec["rate"] for spec in roster)),
        "selected": len(roster),
        "yes_books_per_poll": sum(len(spec["tokens"]) for spec in roster),
        "complete_at_discovery": sum(spec["complete"] for spec in roster),
        "recheck_receipts_utc": [utc(read_times[0]), utc(read_times[-1])],
        "matching_events": len(roster) - len(changes),
        "changed_fields": changes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", help="the recording's filename under data/")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if Path(args.recording).name != args.recording:
        parser.error("use a recording filename")
    directory = Path(__file__).resolve().parent / "data" / (args.recording + ".evidence")
    print(json.dumps(check(directory, args.offline), indent=2, sort_keys=True))
