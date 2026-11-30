#!/usr/bin/env python3
"""Lesson 8: do the YES prices of mutually exclusive outcomes sum to 1?

An event such as "who wins the election" is a group of binary markets, one
per outcome, of which exactly one resolves YES (PF-17). Each market has its
own order book and nothing matches orders across them. This script polls the
books of the most traded such events and measures two sums.

- Best YES bids. Compare the quoted cash from selling the legs that have bids
  with the collateral for a set, assuming a fee-free conversion (PF-17, PF-40).
- Best YES asks. Compare the quoted cost with the payout at resolution only
  when the offered outcomes cover every possible winner.

Read-only: `GET /events` on the Gamma API and `POST /books` on the CLOB API
(PF-14, PF-18). No account, no key, no order. Protocol facts are cited by id
from docs/protocol-facts.md.
"""

import argparse
import gzip
import json
import math
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from pathlib import Path

GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com"

# Prices, sizes, fee rates, pUSD amounts and USDC fees use integer millionths.
MICRO = 10**6

# PF-16 gives a fee step of 10 micro-USDC.
FEE_STEP = 10

REFERENCE_SETS = 100 * MICRO

BOOKS_PER_REQUEST = 500  # PF-14
EVENTS_LISTED = 50  # PF-18: the largest page served without compression


def to_micro(text):
    """A decimal string from the API as an exact integer count of millionths."""
    numerator, denominator = Decimal(text).as_integer_ratio()
    units, remainder = divmod(numerator * MICRO, denominator)
    if remainder:
        raise ValueError(f"{text} is finer than one millionth")
    return units


def taker_fee(shares, price, rate):
    """Modeled fee in micro-USDC, flooring this leg to the PF-16 fee step."""
    steps = shares * rate * price * (MICRO - price) // (MICRO**3 * FEE_STEP)
    return steps * FEE_STEP


def top_of_book(book):
    """Best positive-size bid and ask as (price, size), or None per empty side. PF-14."""

    def best(side, select):
        if not book:
            return None
        levels = (row for row in book[side] if to_micro(row["size"]) > 0)
        level = select(levels, key=lambda row: to_micro(row["price"]), default=None)
        if level is None:
            return None
        return to_micro(level["price"]), to_micro(level["size"])

    return {"bid": best("bids", max), "ask": best("asks", min)}


def measure_event(legs, complete):
    """Both sums for one state of an event.

    `legs` holds one entry per tradable outcome: its fee rate and its best YES
    bid and ask. At the smaller of best-level depth and REFERENCE_SETS,
    cash is in micro-pUSD and fees in micro-USDC. Net values count 1 USDC
    of fees as 1 pUSD. Selling assumes fee-free conversion.

    Selling does not need every outcome: an outcome with no bid stays unsold.
    Buying does: `ask_sum` is None unless the outcomes are a complete set
    (`complete`) and every one of them has an ask.
    """
    bids = [(leg["bid"], leg["rate"]) for leg in legs if leg["bid"]]
    bid_sum = sum(price for (price, _), _ in bids)
    sell_size = min((size for (_, size), _ in bids), default=0)
    sell_sets = min(REFERENCE_SETS, sell_size)
    proceeds = sum(sell_sets * price // MICRO for (price, _), _ in bids)
    sell_fees = sum(taker_fee(sell_sets, price, rate) for (price, _), rate in bids)
    result = {
        "bid_sum": bid_sum,
        "bid_legs": len(bids),
        "sell_fees": sell_fees,
        "sell_net": proceeds - sell_sets - sell_fees,
        "sell_size": sell_size,
        "ask_sum": None,
    }
    if complete and all(leg["ask"] for leg in legs):
        ask_sum = sum(leg["ask"][0] for leg in legs)
        buy_size = min(leg["ask"][1] for leg in legs)
        buy_sets = min(REFERENCE_SETS, buy_size)
        cost = sum((buy_sets * leg["ask"][0] + MICRO - 1) // MICRO for leg in legs)
        buy_fees = sum(taker_fee(buy_sets, leg["ask"][0], leg["rate"]) for leg in legs)
        result.update(
            ask_sum=ask_sum,
            buy_fees=buy_fees,
            buy_net=buy_sets - cost - buy_fees,
            buy_size=buy_size,
        )
    return result


def is_tradable(market):
    return (
        market.get("active") is True
        and market.get("closed") is False
        and market.get("acceptingOrders") is True
        and market.get("enableOrderBook") is True
    )


def binary_pair(value):
    """Gamma fields can hold an array or its JSON encoding."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) and len(value) == 2 else []


def yes_index(market):
    labels = binary_pair(market.get("outcomes"))
    if labels == ["Yes", "No"]:
        return 0
    if labels == ["No", "Yes"]:
        return 1
    return None


def is_complete(event):
    """Whether the tradable outcomes are all the outcomes that can still win.

    PF-17: an augmented event can gain outcomes, so it never qualifies.
    Otherwise every outcome must pass the trading flags or already be resolved NO.
    """
    if event.get("negRiskAugmented") is not False:
        return False
    for market in event["markets"]:
        if market.get("closed"):
            index = yes_index(market)
            prices = binary_pair(market.get("outcomePrices"))
            if index is None or not prices or prices[index] != "0" or prices[1 - index] != "1":
                return False
        elif not is_tradable(market):
            return False
    return True


def longest_run(flags):
    """Length of the longest stretch of consecutive true values."""
    longest = current = 0
    for flag in flags:
        current = current + 1 if flag else 0
        longest = max(longest, current)
    return longest


def quantile(values, q):
    """Nearest-rank quantile: always one of the observed values."""
    ordered = sorted(values)
    rank = math.ceil(Decimal(str(q)) * len(ordered))
    return ordered[max(rank, 1) - 1]


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        delay = max(delay, seconds)
    return delay


def fetch_json(url, payload=None, cache_file=None):
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "lesson-script",
        },
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                if cache_file is not None:
                    with gzip.open(cache_file, "wb", compresslevel=1) as saved:
                        saved.write(raw)
                return json.loads(raw, parse_float=Decimal)
        except (urllib.error.URLError, TimeoutError) as error:
            retry_after = None
            if isinstance(error, urllib.error.HTTPError):
                if 400 <= error.code < 500 and error.code != 429:
                    raise
                retry_after = error.headers.get("Retry-After")
            if attempt == 3:
                raise RuntimeError(f"{url} failed: {error}") from None
            time.sleep(retry_delay(retry_after, attempt))


def fee_rate(market):
    """The market's taker fee rate in millionths, or None if it cannot be applied."""
    if market.get("feesEnabled") is False:
        return 0
    schedule = market.get("feeSchedule")
    if market.get("feesEnabled") is not True or not isinstance(schedule, dict):
        return None
    exponent = schedule.get("exponent")
    if isinstance(exponent, bool) or exponent != 1:
        return None
    try:
        rate = to_micro(str(schedule.get("rate")))
    except (InvalidOperation, ValueError, OverflowError):
        return None
    return rate if rate >= 0 else None


def yes_token(market):
    """PF-14: locate YES by label in the identifier field for this version."""
    version = market.get("version")
    if version == "v1":
        field = "clobTokenIds"
    elif version == "v2":
        field = "positionIds"
    else:
        return None
    index = yes_index(market)
    if index is None:
        return None
    ids = [str(token) for token in binary_pair(market.get(field))]
    if not ids or not all(token.isascii() and token.isdecimal() for token in ids):
        return None
    ids = [token.lstrip("0") or "0" for token in ids]
    return ids[index] if ids[0] != ids[1] else None


def pick_events(count, cache_dir=None):
    """The `count` most traded negative-risk events. PF-17, PF-18."""
    listed = fetch_json(
        f"{GAMMA_URL}/events?active=true&closed=false"
        f"&order=volume24hr&ascending=false&limit={EVENTS_LISTED}",
        cache_file=cache_dir / "events.json.gz" if cache_dir is not None else None,
    )
    events = []
    for event in listed:
        group = event.get("negRiskMarketID")
        if event.get("negRisk") is not True or not group or any(
            market.get("negRisk") is not True or market.get("negRiskMarketID") != group
            for market in event["markets"]
        ):
            continue
        outcomes = [
            {"token": yes_token(market), "rate": fee_rate(market)}
            for market in event["markets"]
            if is_tradable(market)
        ]
        if len(outcomes) < 2 or any(o["token"] is None or o["rate"] is None for o in outcomes):
            continue
        if len({outcome["token"] for outcome in outcomes}) != len(outcomes):
            continue
        events.append(
            {
                "title": event["title"],
                "listed": len(event["markets"]),
                "augmented": event.get("negRiskAugmented"),
                "complete": is_complete(event),
                "outcomes": outcomes,
            }
        )
        if len(events) == count:
            break
    return events


def read_books(tokens, cache_dir=None, poll=0):
    books = {}
    for start in range(0, len(tokens), BOOKS_PER_REQUEST):
        chunk = [{"token_id": token} for token in tokens[start : start + BOOKS_PER_REQUEST]]
        cache_file = (
            cache_dir / f"books-{poll:04d}-{start:04d}.json.gz" if cache_dir is not None else None
        )
        for book in fetch_json(f"{CLOB_URL}/books", chunk, cache_file=cache_file):
            books[book["asset_id"]] = book
    return books


def observe(events, polls, interval, cache_dir=None):
    """Read every book `polls + 1` times; measure each event in the first `polls`.

    Every selected book needs a state hash for the event's sums to be known.
    `held` compares the hashes at two reads (PF-14). The intervening quotes are unknown.
    """
    tokens = [outcome["token"] for event in events for outcome in event["outcomes"]]
    for event in events:
        event["states"] = []
    windows = []
    for poll in range(polls + 1):
        started = time.monotonic()
        read_start = datetime.now(timezone.utc).isoformat()
        books = read_books(tokens, cache_dir, poll)
        windows.append((read_start, datetime.now(timezone.utc).isoformat()))
        for event in events:
            event_books = [books.get(outcome["token"]) for outcome in event["outcomes"]]
            fingerprint = tuple(
                book.get("hash") if book is not None else None for book in event_books
            )
            pinned = all(isinstance(h, str) and h.strip() for h in fingerprint)
            if poll:
                earlier = event["states"][-1]
                earlier["held"] = pinned and earlier["fingerprint"] == fingerprint
            if poll == polls:
                continue
            if not pinned:
                state = {"bid_sum": None, "ask_sum": None}
            else:
                legs = [
                    {"rate": outcome["rate"], **top_of_book(book)}
                    for outcome, book in zip(event["outcomes"], event_books)
                ]
                state = measure_event(legs, event["complete"])
            state["fingerprint"] = fingerprint
            event["states"].append(state)
        if poll < polls:
            time.sleep(max(0.0, interval - (time.monotonic() - started)))
    return windows


def pusd(amount, places=4):
    return f"{amount / MICRO:,.{places}f}"


def spread_line(values, places=4):
    return (
        f"median {pusd(quantile(values, 0.5), places)}"
        f"   90% {pusd(quantile(values, 0.9), places)}"
        f"   max {pusd(max(values), places)}"
    )


def count_line(label, chosen, states):
    held = sum(1 for state in chosen if state["held"])
    print(f"  {label:<44} {len(chosen):6d} of {len(states)}   ({held} matched the next read)")


def report(events, interval):
    attempts = [state for event in events for state in event["states"]]
    states = [state for state in attempts if state["bid_sum"] is not None]
    sets = REFERENCE_SETS // MICRO
    held = sum(1 for state in states if state["held"])
    print(f"  event polls with a hash for every selected book   {len(states)} of {len(attempts)}")
    print(f"  all hashes matched at the next read    {held} of {len(states)}")
    print()

    print("Fee model floors each leg to 0.00001 USDC and values 1 USDC at 1 pUSD.")
    print(f"selling at best bids, up to {sets} sets, assuming fee-free conversion")
    above = [s for s in states if s["bid_sum"] > MICRO]
    count_line("bids sum to more than 1 pUSD", above, states)
    count_line("cash above split cost after taker fees", [s for s in above if s["sell_net"] > 0], above)
    if states:
        print(f"  bid sum minus 1:  {spread_line([s['bid_sum'] - MICRO for s in states])} pUSD")
    if above:
        at_cap = [state for state in above if state["sell_size"] >= REFERENCE_SETS]
        count_line(f"bid sizes cover {sets} sets", at_cap, above)
        print("  when above 1, at the size quoted for each poll:")
        gross = [s["sell_net"] + s["sell_fees"] for s in above]
        print(f"    cash less split cost  {spread_line(gross, 6)} pUSD")
        print(f"    modeled taker fees    {spread_line([s['sell_fees'] for s in above], 6)} USDC")
        print(f"    cash less cost and fees  {spread_line([s['sell_net'] for s in above], 6)} pUSD")
        print(f"    smallest size at a quoted bid  {spread_line([s['sell_size'] for s in above], 6)} sets")
    print()

    whole = [state for event in events if event["complete"] for state in event["states"]]
    offered = [s for s in whole if s["ask_sum"] is not None]
    complete = sum(1 for event in events if event["complete"])
    print(f"buying complete sets at best asks, up to {sets} sets, for 1 pUSD per set at resolution")
    print(f"  events whose tradable outcomes are a complete set   {complete} of {len(events)}")
    print(f"  their states with an ask on every outcome           {len(offered)} of {len(whole)}")
    if offered:
        below = [s for s in offered if s["ask_sum"] < MICRO]
        count_line("asks sum to less than 1 pUSD", below, offered)
        count_line("still a gain after taker fees", [s for s in below if s["buy_net"] > 0], offered)
        print(f"  ask sum minus 1:  {spread_line([s['ask_sum'] - MICRO for s in offered])} pUSD")
    print()

    print(f"each event, longest run in measured polls (target interval {interval:g} s)")
    print(
        f"  {'event':<36} {'out':>3} {'set':>4} {'rate':>5}  {'bid sum':>17}"
        f"  {'ask sum':>17}  {'>1':>5} {'longest':>7}  {'best net':>8}"
    )
    print(
        f"  {'':<36} {'':>3} {'':>4} {'':>5}  {'median      max':>17}"
        f"  {'min   median':>17}  {'polls':>5} {'polls':>7}  {'pUSD':>8}"
    )
    for event in events:
        observed = event["states"]
        bid_sums = [s["bid_sum"] for s in observed if s["bid_sum"] is not None]
        bids = (
            f"{pusd(quantile(bid_sums, 0.5), 3):>7} {pusd(max(bid_sums), 3):>8}"
            if bid_sums
            else "-"
        )
        ask_sums = [s["ask_sum"] for s in observed if s["ask_sum"] is not None]
        asks = (
            f"{pusd(min(ask_sums), 3):>7} {pusd(quantile(ask_sums, 0.5), 3):>8}"
            if ask_sums
            else f"{'-':>16}"
        )
        rates = sorted({outcome["rate"] for outcome in event["outcomes"]})
        rate = f"{rates[0] / MICRO:.2f}" if len(rates) == 1 else "mix"
        run = longest_run(s["bid_sum"] is not None and s["bid_sum"] > MICRO for s in observed)
        nets = [s["sell_net"] for s in observed if s.get("sell_size")]
        best = pusd(max(nets), 6) if nets else "-"
        print(
            f"  {event['title'][:36]:<36} {len(event['outcomes']):>3}"
            f" {'yes' if event['complete'] else 'no':>4} {rate:>5}"
            f"  {bids:>17}"
            f"  {asks:>17}  {sum(1 for b in bid_sums if b > MICRO):>5}"
            f" {run:>7}  {best:>8}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", type=int, default=15, help="events to watch (default: 15)")
    parser.add_argument("--polls", type=int, default=30, help="states to measure (default: 30)")
    parser.add_argument(
        "--interval", type=float, default=2.0, help="seconds between reads (default: 2)"
    )
    args = parser.parse_args()
    if not 1 <= args.events <= EVENTS_LISTED:
        parser.error(f"--events must be between 1 and {EVENTS_LISTED}")
    if args.polls < 1 or not math.isfinite(args.interval) or args.interval <= 0:
        parser.error("--polls and --interval must be positive")

    listing_start = datetime.now(timezone.utc)
    cache_dir = Path(__file__).resolve().parent / "data" / listing_start.strftime("%Y%m%dT%H%M%S%fZ")
    cache_dir.mkdir(parents=True)
    events = pick_events(args.events, cache_dir)
    if not events:
        raise SystemExit("No eligible negative-risk event in the listing.")

    windows = observe(events, args.polls, args.interval, cache_dir)
    metadata = {
        "listing_start": listing_start.isoformat(),
        "events_requested": args.events,
        "target_interval_s": args.interval,
        "book_read_windows": windows,
    }
    (cache_dir / "window.json").write_text(json.dumps(metadata, indent=2) + "\n")
    outcomes = sum(len(event["outcomes"]) for event in events)
    print(
        f"{len(events)} events with {outcomes} selected outcomes, {args.polls} measured polls"
        f" plus one hash check, {windows[0][0]} .. {windows[-1][1]}"
    )
    print(f"  cached responses and UTC read windows: data/{cache_dir.name}")
    report(events, args.interval)


if __name__ == "__main__":
    main()
