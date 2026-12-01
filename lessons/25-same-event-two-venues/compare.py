#!/usr/bin/env python3
"""Replay a lesson 25 capture. All prices, amounts and sizes use integer millionths."""

import argparse
import gzip
import hashlib
import json
import sys
import textwrap
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

from capture import ROOT, poly_open, run_capture, token_ids

UNIT = 1_000_000
KALSHI_SIZE_STEP = UNIT // 100
CONTRACTS = 100
ROUTES = ("A (P Yes + K No)", "B (P No + K Yes)")


def units(value):
    scaled = Fraction(str(value)) * UNIT
    if scaled.denominator != 1 or scaled < 0:
        raise ValueError(f"Cannot represent {value} in nonnegative millionths")
    return int(scaled)


def stamp(text):
    result = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError(f"Missing UTC offset in {text}")
    return result


def number(amount, places=6):
    sign = "-" if amount < 0 else ""
    whole, fraction = divmod(abs(amount), 10**places)
    return f"{sign}{whole}.{fraction:0{places}d}".rstrip("0").rstrip(".")


def per_share(amount, size=CONTRACTS * UNIT):
    """Display dollars per matched unit to at most eight decimal places."""
    return number(round(Fraction(amount * 10**8, size)), 8)


def read(path, digest=None):
    with gzip.open(path, "rb") as source:
        payload = source.read()
    if digest is not None:
        digest.update(payload)
    return json.loads(payload, parse_float=str)


def ladder(rows):
    levels = []
    for raw_price, raw_size in rows:
        price, size = units(raw_price), units(raw_size)
        if not 0 < price < UNIT:
            raise ValueError(f"Price outside the open unit interval: {raw_price}")
        if size:
            levels.append((price, size))
    return sorted(levels)


@dataclass
class Book:
    bid: int | None
    asks: list
    minimum: int = 0

    def top(self):
        bid = number(self.bid) if self.bid is not None else "-"
        ask = number(self.asks[0][0]) if self.asks else "-"
        return f"{bid}/{ask}"


def poly_book(raw):
    bids = ladder((row["price"], row["size"]) for row in raw["bids"])
    asks = ladder((row["price"], row["size"]) for row in raw["asks"])
    return Book(bids[-1][0] if bids else None, asks, units(raw["min_order_size"]))


def kalshi_books(raw):
    yes, no = (ladder(raw[key]) for key in ("yes_dollars", "no_dollars"))

    def side(bids, opposite):
        asks = [(UNIT - price, size) for price, size in reversed(opposite)]
        return Book(bids[-1][0] if bids else None, asks)

    return side(yes, no), side(no, yes)


def aligned_tokens(market, label):
    labels = market["outcomes"]
    if isinstance(labels, str):
        labels = json.loads(labels)
    if len(labels) != 2 or len(set(labels)) != 2 or label not in labels:
        raise ValueError(f"Review outcome labels for {market['id']}: {labels}")
    yes = labels.index(label)
    identifiers = token_ids(market)
    return identifiers[yes], identifiers[1 - yes]


def poly_rate(market):
    if market["feesEnabled"] is False:
        return 0
    schedule = market.get("feeSchedule")
    if not isinstance(schedule, dict) or schedule.get("exponent") is None or schedule.get("rate") is None:
        raise ValueError("Unknown Polymarket fee schedule")
    if market["feesEnabled"] is not True or units(schedule["exponent"]) != UNIT:
        raise ValueError("Unsupported Polymarket fee schedule")
    return units(schedule["rate"])


def kalshi_multiplier(series, event, market, as_of):
    waiver = market.get("fee_waiver_expiration_time")
    if waiver and as_of < stamp(waiver):
        return 0
    fee_type = event.get("fee_type_override") or series["fee_type"]
    if fee_type not in ("quadratic", "quadratic_with_maker_fees", "quadratic_with_combo_maker_fees"):
        raise ValueError(f"Unsupported Kalshi taker fee type: {fee_type}")
    override = event.get("fee_multiplier_override")
    return units(series["fee_multiplier"] if override is None else override)


def poly_fee(price, size, rate):
    return 10 * (size * rate * price * (UNIT - price) // (10 * UNIT**3))


def ceil_div(value, divisor):
    return -(-value // divisor)


def kalshi_fee(price, size, multiplier, gross, carry):
    """One direct-member fill, with rounding carried across this order (PF-99)."""
    model = size * 7 * multiplier * price * (UNIT - price)
    trade_fee = ceil_div(model, 100 * UNIT**3)
    debit = gross + trade_fee
    rounding = ceil_div(debit, 100) * 100 - debit
    carry += rounding
    rebate = min(carry // 100, (trade_fee + rounding) // 100) * 100
    return trade_fee + rounding - rebate, carry - rebate


def fill_cost(price, size, rate, venue, carry=0):
    gross, remainder = divmod(size * price, UNIT)
    if remainder:
        raise ValueError(f"{venue} fill is finer than a millionth of a dollar")
    if venue == "P":
        return gross, poly_fee(price, size, rate), carry
    fee, carry = kalshi_fee(price, size, rate, gross, carry)
    return gross, fee, carry


def buy(book, rate, venue, contracts=CONTRACTS):
    remaining = contracts * UNIT
    if remaining < book.minimum:
        return None
    cost = fees = carry = 0
    for price, available in book.asks:
        size = min(available, remaining)
        gross, fee, carry = fill_cost(price, size, rate, venue, carry)
        cost += gross
        fees += fee
        remaining -= size
        if not remaining:
            return cost, fees
    return None


@dataclass(frozen=True)
class Total:
    gross: int
    poly_fee: int
    kalshi_fee: int

    @property
    def cost(self):
        return self.gross + self.poly_fee + self.kalshi_fee

    def describe(self):
        gap = per_share(CONTRACTS * UNIT - self.cost)
        return (f"{per_share(self.cost)}  (gross {per_share(self.gross)}, "
                f"P fee {per_share(self.poly_fee)}, K fee {per_share(self.kalshi_fee)}, 1-cost {gap})")


def route(poly, kalshi, rate, multiplier):
    first, second = buy(poly, rate, "P"), buy(kalshi, multiplier, "K")
    if first is None or second is None:
        return None
    return Total(first[0] + second[0], first[1], second[1])


def top_only(poly, kalshi, rate, multiplier):
    if not poly.asks or not kalshi.asks:
        return "-"
    poly_price, poly_size = poly.asks[0]
    kalshi_price, kalshi_size = kalshi.asks[0]
    available = min(CONTRACTS * UNIT, poly_size, kalshi_size)
    size = available - available % KALSHI_SIZE_STEP
    if size == 0 or size < max(poly.minimum, kalshi.minimum):
        return "-"
    p_gross, p_fee, _ = fill_cost(poly_price, size, rate, "P")
    k_gross, k_fee, _ = fill_cost(kalshi_price, size, multiplier, "K")
    cost = p_gross + p_fee + k_gross + k_fee
    return f"{per_share(cost, size)} ({number(size)} units at the top)"


def quote_direction(poly, kalshi, rate, multiplier):
    try:
        best = top_only(poly, kalshi, rate, multiplier)
    except ValueError as error:
        best = f"unpriced ({error})"
    try:
        return best, route(poly, kalshi, rate, multiplier)
    except ValueError as error:
        return f"{best} [{CONTRACTS}-unit order unpriced: {error}]", None


def terms(metadata, pair):
    ticker = pair["kalshi_ticker"]
    payload = metadata["events"][ticker.rsplit("-", 1)[0]]["data"]
    if not payload:
        return None, None, None, None
    event = payload["event"]
    series = metadata["series"][event["series_ticker"]]["data"]["series"]
    poly = next((row for row in metadata["gamma"]["data"] if row["id"] == pair["gamma_id"]), None)
    kalshi = next((row for row in payload["markets"] if row["ticker"] == ticker), None)
    return poly, kalshi, event, series


def columns(left, right, width=55):
    def wrap(value):
        return [line for para in value.splitlines() for line in (textwrap.wrap(para, width) or [""])]

    for first, second in zip_longest(wrap(left), wrap(right), fillvalue=""):
        print(f"{first:<{width}} | {second}".rstrip())


def print_rules(pair, poly, kalshi, event, series, clarifications):
    print(f"Gamma {poly['id']} ({pair['poly_yes']})  |  Kalshi {kalshi['ticker']} ({kalshi['yes_sub_title']})")
    event_ids = {str(row["id"]) for row in poly.get("events", [])}
    notes = {}
    for batch in clarifications.values():
        for row in batch["data"]:
            market_id = row.get("marketId")
            if str(market_id) == poly["id"] or (market_id is None and str(row.get("eventId")) in event_ids):
                notes[row["id"]] = f"Clarification ({row.get('state')}, {row.get('txTimestamp')}): {row['content']}"
    poly_text = "\n\n".join(filter(None, [
        poly["question"], poly["description"], poly.get("resolutionSource"), *notes.values(),
    ]))
    kalshi_text = "\n\n".join(filter(None, [
        kalshi["title"], kalshi["rules_primary"], kalshi.get("rules_secondary"),
        series["contract_terms_url"],
    ]))
    columns("POLYMARKET", "KALSHI")
    columns(poly_text, kalshi_text)
    if event.get("settlement_sources"):
        print("Kalshi event source links:", ", ".join(src["url"] for src in event["settlement_sources"]))
    for key in ("sources", "deadline", "exception", "hedge"):
        print(f"{key.capitalize()}: {pair[key]}")


def duration(start, end):
    delta = end - start
    if delta < timedelta():
        return "marker passed"
    minutes = delta.seconds // 60
    return f"{delta.days}d {minutes // 60}h {minutes % 60}m"


def print_lock(pair, poly, kalshi, as_of):
    reference = stamp(pair["poly_reference"])
    challenge = int(poly.get("customLiveness") or 0) or 7200
    redeem = reference + timedelta(seconds=challenge)
    print(f"P reference {pair['poly_reference']} + {challenge}s ({duration(as_of, redeem)}). "
          f"{pair['reference_basis']}")
    print(f"K trading close {kalshi['close_time']}, latest listed expiry {kalshi['latest_expiration_time']}.")
    expected = kalshi.get("expected_expiration_time")
    if not expected:
        print("K expected expiry unavailable. Combined hold time unknown.")
        return
    timer = kalshi["settlement_timer_seconds"]
    payout = stamp(expected) + timedelta(seconds=timer)
    print(f"K expected_expiration_time {expected} + {timer}s ({duration(as_of, payout)}). "
          f"If determined at that time, the later payout is {duration(as_of, max(redeem, payout))} "
          f"from {as_of.isoformat()}.")


def assess(sample, ids, kalshi, rate, multiplier):
    poly_batch, kalshi_batch = sample["poly"], sample["kalshi"]
    poly_rows = {str(row["asset_id"]): row for row in poly_batch["data"]}
    kalshi_rows = {row["ticker"]: row for row in kalshi_batch["data"]["orderbooks"]}
    raw_yes, raw_no = (poly_rows.get(token) for token in ids)
    raw_kalshi = kalshi_rows.get(kalshi["ticker"])
    if not raw_yes or not raw_no or not raw_kalshi:
        return "Missing book", (None, None)
    if any(not row.get("timestamp") or not row.get("hash") for row in (raw_yes, raw_no)):
        return "Missing P book timestamp or hash", (None, None)
    poly_yes, poly_no = poly_book(raw_yes), poly_book(raw_no)
    kalshi_yes, kalshi_no = kalshi_books(raw_kalshi["orderbook_fp"])
    quotes = (f"bid/ask  P Y {poly_yes.top()} N {poly_no.top()}  "
              f"K Y {kalshi_yes.top()} N {kalshi_no.top()}")
    if raw_yes["timestamp"] != raw_no["timestamp"]:
        return quotes + "  [different P book timestamps]", (None, None)
    if stamp(kalshi_batch["end"]) >= stamp(kalshi["close_time"]):
        return quotes + "  [past K trading close]", (None, None)
    reads = [stamp(batch[key]) for batch in (poly_batch, kalshi_batch) for key in ("start", "end")]
    if max(reads) - min(reads) > timedelta(seconds=10):
        return quotes + "  [read window over 10s]", (None, None)
    best_a, total_a = quote_direction(poly_yes, kalshi_no, rate, multiplier)
    best_b, total_b = quote_direction(poly_no, kalshi_yes, rate, multiplier)
    quotes += f"\n    Best asks only, fees included: A {best_a}, B {best_b}"
    return quotes, (total_a, total_b)


def summarize(name, observations):
    present = [row.cost for row in observations if row is not None]
    if not present:
        print(f"{name}: 0/{len(observations)} priced")
        return
    first, last, low, high = map(per_share, (present[0], present[-1], min(present), max(present)))
    below = sum(cost < CONTRACTS * UNIT for cost in present)
    print(f"{name}: {len(present)}/{len(observations)} priced, first {first}, last {last}, "
          f"range {low} to {high}, below 1 on {below} reads")


def report_pair(pair, metadata, samples, summary):
    poly, kalshi, event, series = terms(metadata, pair)
    if not poly or not kalshi:
        print("Missing market metadata.")
        return
    if not summary:
        print_rules(pair, poly, kalshi, event, series, metadata.get("clarifications", {}))
    if kalshi.get("early_close_condition"):
        print(f"K market timing rule: {kalshi['early_close_condition']}")
    if not (poly_open(poly) and kalshi["status"] == "active"):
        print("Inactive at metadata read.")
        return
    if kalshi["yes_sub_title"] != pair["kalshi_yes"]:
        raise ValueError(f"Review Kalshi outcome label for {kalshi['ticker']}")
    ids, rate = aligned_tokens(poly, pair["poly_yes"]), poly_rate(poly)
    if samples:
        print_lock(pair, poly, kalshi, stamp(samples[0]["kalshi"]["end"]))
    history = []
    for sample in samples:
        as_of = stamp(sample["kalshi"]["end"])
        multiplier = kalshi_multiplier(series, event, kalshi, as_of)
        quotes, totals = assess(sample, ids, kalshi, rate, multiplier)
        history.append(totals)
        if not summary:
            print(f"  P {sample['poly']['start']} to {sample['poly']['end']}  "
                  f"K {sample['kalshi']['start']} to {sample['kalshi']['end']}  {quotes}")
            for name, total in zip(ROUTES, totals):
                print(f"    {name}: {total.describe() if total else 'unpriced'}")
    for index, name in enumerate(ROUTES):
        summarize(name, [observation[index] for observation in history])


def report(directory, summary=False, capture_name=None):
    metadata = read(directory / "metadata.json.gz")
    digest = hashlib.sha256()
    samples = [read(path, digest) for path in sorted(directory.glob("sample-*.json.gz"))]
    clarification_path = directory / "clarifications.json.gz"
    print(f"Replaying {capture_name or directory.name}")
    if clarification_path.exists():
        metadata["clarifications"] = read(clarification_path)
        for key, batch in metadata["clarifications"].items():
            print(f"Gamma {key} clarification search returned {len(batch['data'])} rows, "
                  f"{batch['start']} to {batch['end']}.")
    else:
        print("No clarification lookup in this capture.")
    if samples:
        print(f"{len(samples)} reads from {samples[0]['poly']['start']} to {samples[-1]['kalshi']['end']}.")
        print(f"Book capture SHA-256 {digest.hexdigest()}")
    print(f"Cost per matched unit including fees. Depth quotes use {CONTRACTS} units per venue. "
          "Rule review dated 2026-11-30.")
    for pair in metadata["pairs"]:
        print(f"\n{pair['name']}")
        try:
            report_pair(pair, metadata, samples, summary)
        except (KeyError, ValueError) as error:
            print(f"Unpriced pair: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, help="capture directory (default: newest local capture)")
    parser.add_argument("--summary", action="store_true", help="only show hold scenarios and ranges")
    parser.add_argument("--offline", action="store_true",
                        help="rebuild new captures from raw replies before pricing; old captures use saved books")
    args = parser.parse_args()
    directory = args.directory
    if directory is None:
        data = ROOT / "data"
        runs = {path.parent for path in data.glob("*/metadata.json.gz")}
        if args.offline:
            runs.update(path.parent for path in data.glob("*/run.json"))
        if not runs:
            parser.error("no capture found, run capture.py first")
        directory = max(runs)
    if args.offline and (directory / "run.json").is_file():
        with TemporaryDirectory(dir=directory) as temporary:
            rebuilt = Path(temporary)
            run_capture(directory, offline=True, quiet=True, output_directory=rebuilt)
            report(rebuilt, args.summary, directory.name)
    else:
        report(directory, args.summary)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Cannot price this capture: {error}")
