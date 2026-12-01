"""Compare the November 30 publication with its surviving normalized recording."""

import argparse
import csv
import hashlib
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

from markouts import CENT, DAY_MS, END_BANDS, MICRO, SPREAD_BANDS, analyze, utc
from resting_orders import rows

LESSON = Path(__file__).resolve().parent
RECORDING = LESSON / "data/observed.jsonl"


def mean_cents(values, digits, signed=True):
    """Values are in half-millionths of a dollar per YES share."""
    if not values:
        return "missing"
    amount = Decimal(sum(values)) / (2 * CENT * len(values))
    sign = "+" if signed else ""
    return f"{amount:{sign}.{digits}f}".replace("-", "−")


def delay_range(delays):
    low, high = min(delays), max(delays)
    return f"{low // 1000}.{low % 1000:03d}–{high // 1000}.{high % 1000:03d} s"


def table_rows(readme, prefix):
    observed = readme.split("## Observed on ", 1)[1].split("\n## ", 1)[0]
    return [[field.strip(" *") for field in line.strip("|").split("|")]
            for line in observed.splitlines() if line.startswith(prefix)]


def compare_tables(result, header, readme, figure):
    expected = table_rows(readme, ("| 30 s |", "| 60 s |", "| 180 s |"))
    columns = figure.findall("{*}g")
    for horizon, cells, column in zip(result.horizons, expected, columns, strict=True):
        marked = [f for f in result.fills if horizon in f.marks]
        spread = mean_cents([f.spread2 for f in marked], 5)
        drift = mean_cents([f.marks[horizon].drift2 for f in marked], 5)
        net = mean_cents([f.marks[horizon].net2 for f in marked], 5)
        delay = delay_range([f.marks[horizon].read_ms - f.filled_ms for f in marked])
        computed = [f"{horizon} s", f"{len(marked)} of {len(result.fills)}", delay, spread, drift, net]
        fields = ["target", "marked", "receipt delay", "spread", "markout", "sum"]
        for field, value, actual in zip(fields, cells, computed, strict=True):
            yield f"{horizon}s, {field}", value, actual
        labels = [node.text for node in column.findall("{*}text")]
        computed = [spread, net, f"{horizon} s target", f"{len(marked)} marked fills", delay]
        for field, value, actual in zip(("spread", "sum", "target", "marked", "delay"),
                                        labels, computed, strict=True):
            yield f"Figure {horizon}s, {field}", value, actual
    window = f"{utc(result.started_ms)[:10]} · {utc(result.started_ms)[11:-1]}–{utc(result.ended_ms)[11:-1]} UTC"
    yield "Figure window", figure.findall("{*}text")[1].text, window

    groups = (*SPREAD_BANDS, *END_BANDS)
    for name, cells in zip(groups, table_rows(readme, ("| Width ", "| End ")), strict=True):
        group = result.groups[name]
        yield f"{name}, orders", cells[1], f"{group.orders:,}"
        yield f"{name}, fills", cells[2], len(group.fills)
        yield f"{name}, mean spread", cells[3], mean_cents([f.spread2 for f in group.fills], 4)
        for horizon, cell in zip(result.horizons, cells[4:], strict=True):
            marks = [f.marks[horizon] for f in group.fills if horizon in f.marks]
            drift, net = cell.split(" / ")
            yield f"{name}, {horizon}s markout", drift, mean_cents([m.drift2 for m in marks], 4)
            yield f"{name}, {horizon}s sum", net, mean_cents([m.net2 for m in marks], 4)

    expected = table_rows(readme, ("| Up to ", "| Over "))
    bands = [[], [], []]
    for market in header["markets"]:
        remaining = market["end_ms"] - header["discovery_ms"]
        band = 0 if remaining <= DAY_MS else 1 if remaining <= 30 * DAY_MS else 2
        bands[band].append(market["id"])
    for (name, published), ids in zip(expected, bands, strict=True):
        yield f"{name}, IDs in header order", published, ", ".join(ids)


def compare_prose(records, result):
    header = records[0]
    markets = header["markets"]
    polls = [r for r in records if r["type"] == "poll"]
    prints = [r for r in records if r["type"] == "trade"]
    books = [book for poll in polls for book in poll["books"].values()]
    yield "Start UTC", "2026-11-30T11:32:46.143Z", utc(result.started_ms)
    yield "End UTC", "2026-11-30T12:02:46.516Z", utc(result.ended_ms)
    yield "Discovery UTC", "2026-11-30T11:32:43.733Z", utc(header["discovery_ms"])
    yield "Interval ms", 30_000, header["interval_ms"]
    for field in ("id", "condition_id", "yes_token"):
        yield f"Distinct {field}", 36, len({m[field] for m in markets})
    yield "Book polls", 61, result.polls
    yield "Placement polls", 60, len(polls[:-1])
    yield "Hypothetical orders", 4320, result.groups["all"].orders
    yield "Filled orders", 26, len(result.fills)
    yield "Distinct markets with fills", 14, len({f.market for f in result.fills})
    yield "Bid fills", 7, sum(f.side == "bid" for f in result.fills)
    yield "Ask fills", 19, sum(f.side == "ask" for f in result.fills)
    yield "Recorded YES prints", 211, len(prints)
    yield "Prints inside coverage on both clocks", 211, sum(
        all(result.started_ms <= t[key] <= result.ended_ms for key in ("timestamp_ms", "read_ms"))
        for t in prints)
    yield "Markets with 5-share header minimum", 36, sum(m["min_size"] == 5 * MICRO for m in markets)
    yield "All-fill half-spread, cents/share", "0.23654", mean_cents([f.spread2 for f in result.fills], 5, False)
    fill_spreads = [f.spread2 * f.order_size // MICRO for f in result.fills]
    yield "All-fill half-spread, cents/order", "1.18269", mean_cents(fill_spreads, 5, False)
    yield "Observed books", 2196, len(books)
    yield "Two-sided books", 2196, sum(b["bid"] is not None and b["ask"] is not None for b in books)
    yield "Nonblank book hashes", 2196, sum(isinstance(b["hash"], str) and bool(b["hash"].strip()) for b in books)
    backwards = 0
    for market in result.markets:
        updates = [p["books"][market]["book_ms"] for p in polls if market in p["books"]]
        backwards += any(later < earlier for earlier, later in zip(updates, updates[1:]))
    yield "Markets whose book time went backwards", 0, backwards
    for label, expected, times in [
        ("First attempt to book receipt, ms", (218, 1550), [p["read_ms"] - p["start_ms"] for p in polls]),
        ("Trade receipt minus event, ms", (205, 664), [t["read_ms"] - t["timestamp_ms"] for t in prints]),
    ]:
        yield label + ", minimum", expected[0], min(times)
        yield label + ", maximum", expected[1], max(times)
    yield "Polls with distinct successful-attempt field", 0, sum("request_ms" in p for p in polls)
    yield "Books with per-poll minimum", 0, sum("min_size" in b for b in books)

    late, = [f for f in result.fills if f.market == "1193094" and len(f.marks) == 1]
    yield "1193094 maker side", "ask", late.side
    yield "1193094 print UTC", "12:01:46.779", utc(late.filled_ms)[11:-1]
    yield "1193094 ms to window end", 59737, result.ended_ms - late.filled_ms
    yield "1193094 marked targets, s", "30", ",".join(map(str, late.marks))
    yield "1193094 ms from placement to event", 265, late.filled_ms - late.placed_ms
    for horizon in (60, 180):
        for band, n, spread in ((SPREAD_BANDS[0], 4, "0.0500"), (END_BANDS[-1], 5, "0.1900")):
            marked = [f for f in result.groups[band].fills if horizon in f.marks]
            yield f"{band}, {horizon}s marked", n, len(marked)
            yield f"{band}, {horizon}s spread", spread, mean_cents([f.spread2 for f in marked], 4, False)

    example = min(result.fills, key=lambda f: f.filled_ms)
    mark = example.marks[30]
    yield "Example market", "7217538", example.market
    yield "Example maker side", "ask", example.side
    yield "Example placement UTC", "11:32:46.552", utc(example.placed_ms)[11:-1]
    yield "Example limit, cents", "1.20", mean_cents([2 * example.limit], 2, False)
    yield "Example opening midpoint, cents", "1.10", mean_cents([example.midpoint2], 2, False)
    yield "Example print UTC", "11:32:54.977", utc(example.filled_ms)[11:-1]
    yield "Example trade size, microshares", 100 * MICRO, example.trade_size
    yield "Example order size, microshares", 5 * MICRO, example.order_size
    yield "Example print price, cents", "1.30", mean_cents([2 * example.trade_price], 2, False)
    yield "Example 30s receipt UTC", "11:33:46.523", utc(mark.read_ms)[11:-1]
    yield "Example 30s midpoint, cents", "1.25", mean_cents([mark.midpoint2], 2, False)
    yield "Example half-spread, cents", "0.10", mean_cents([example.spread2], 2, False)
    yield "Example signed move, cents", "−0.15", mean_cents([mark.drift2], 2, False)
    yield "Example sum, cents", "−0.05", mean_cents([mark.net2], 2, False)
    middle = result.groups[END_BANDS[1]].fills
    yield "Middle band fills from 7217538", 8, sum(f.market == "7217538" for f in middle)

    shifted = analyze([{**r, "timestamp_ms": r["timestamp_ms"] - 266} if r["type"] == "trade" else r
                       for r in records])
    yield "Trade event timestamps shifted by −266 ms, fills", 25, len(shifted.fills)
    for horizon in result.horizons:
        yield f"Shifted {horizon}s marks", 25, sum(horizon in f.marks for f in shifted.fills)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="read the saved November 30 recording")
    parser.parse_args()
    records = list(rows(RECORDING))
    result = analyze(records)
    readme = (LESSON / "README.md").read_text(encoding="utf-8")
    figure = ET.parse(LESSON / "figures/maker-value.svg")
    checks = [
        ("Recording SHA-256", "5b95c048e40980a5238787a0afd11f3b0c9093d34a666b8119ae201270d01ccf",
         hashlib.sha256(RECORDING.read_bytes()).hexdigest()),
        *compare_tables(result, records[0], readme, figure),
        *compare_prose(records, result),
    ]
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("measurement", "published", "replay", "result", "evidence"))
    mismatches = 0
    for label, published, replay in checks:
        match = str(published) == str(replay)
        writer.writerow((label, published, replay, "match" if match else "mismatch", "data/observed.jsonl"))
        mismatches += not match
    for label, published in [("Start UTC", "12:37:05.219"), ("End UTC", "13:07:05.463"),
                             ("Markets", 36), ("Polls", 61), ("File messages", 485), ("Fills", 16),
                             ("180s marked", 15), ("180s sum, cents/share", "−0.44000")]:
        writer.writerow(("Previous window, " + label, published, "", "no recording", ""))
    return int(bool(mismatches))


if __name__ == "__main__":
    sys.exit(main())
