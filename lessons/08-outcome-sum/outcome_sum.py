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
import json
import math
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from evidence import Evidence, write_atomic

GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com"
DATA = Path(__file__).resolve().parent / "data"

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


def select_events(listed, count):
    """The first eligible events from the volume-ranked listing. PF-17, PF-18."""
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


def read_books(tokens, store, poll):
    books = {}
    windows = []
    for start in range(0, len(tokens), BOOKS_PER_REQUEST):
        chunk = [{"token_id": token} for token in tokens[start : start + BOOKS_PER_REQUEST]]
        label = f"books-{poll:04d}-{start:04d}"
        url = f"{CLOB_URL}/books"
        for book in store.json(label, url, chunk):
            books[book["asset_id"]] = book
        windows.append(store.window(label, url, chunk))
    return books, [windows[0][0], windows[-1][1]]


def observe(events, polls, interval, store):
    """Read every book `polls + 1` times; measure each event in the first `polls`.

    Every selected book needs a state hash for the event's sums to be known.
    `held` compares the hashes at two reads (PF-14). The intervening quotes are unknown.
    """
    tokens = [outcome["token"] for event in events for outcome in event["outcomes"]]
    for event in events:
        event["states"] = []
    windows = []
    for poll in range(polls + 1):
        books, window = read_books(tokens, store, poll)
        windows.append(window)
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
        if poll < polls and not store.offline:
            next_start = datetime.fromisoformat(window[0]).timestamp() + interval
            time.sleep(max(0.0, next_start - time.time()))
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


def run_sample(directory, events_requested, polls, interval, offline):
    """Use the same selection, measurement and timing evidence in both modes."""
    if (
        not 1 <= events_requested <= EVENTS_LISTED or polls < 1
        or not math.isfinite(interval) or interval <= 0
    ):
        raise ValueError(f"expected 1..{EVENTS_LISTED} events, positive polls and interval")
    params = {
        "events_requested": events_requested,
        "measured_polls": polls,
        "target_interval_s": interval,
    }
    path = directory / "window.json"
    if path.is_file():
        metadata = json.loads(path.read_bytes())
        if any(metadata.get(key) != value for key, value in params.items()):
            raise ValueError(f"sample parameters differ from {path}")
    else:
        if offline:
            raise FileNotFoundError(path)
        directory.mkdir(parents=True, exist_ok=True)
        if any(directory.iterdir()):
            raise ValueError(f"expected an empty directory to start recording: {directory}")
        write_atomic(path, (json.dumps(params, indent=2) + "\n").encode())
        metadata = params

    store = Evidence(directory, offline=offline)
    url = (
        f"{GAMMA_URL}/events?active=true&closed=false"
        f"&order=volume24hr&ascending=false&limit={EVENTS_LISTED}"
    )
    listed = store.json("events", url)
    events = select_events(listed, events_requested)
    if not events:
        raise ValueError("No eligible negative-risk event in the listing.")
    windows = observe(events, polls, interval, store)
    recorded = {
        **params,
        "listing_start": store.window("events", url)[0],
        "book_read_windows": windows,
    }
    if offline or "book_read_windows" in metadata:
        if metadata != recorded:
            raise ValueError(f"recorded read windows differ from the requests in {directory}")
    else:
        write_atomic(path, (json.dumps(recorded, indent=2) + "\n").encode())
    outcomes = sum(len(event["outcomes"]) for event in events)
    print(
        f"{len(events)} events with {outcomes} selected outcomes, {polls} measured polls"
        f" plus one hash check, {windows[0][0]} .. {windows[-1][1]}"
    )
    print(f"  cached responses and UTC read windows: data/{directory.name}")
    report(events, interval)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", type=int, help="events to watch (default: 15)")
    parser.add_argument("--polls", type=int, help="states to measure (default: 30)")
    parser.add_argument("--interval", type=float, help="seconds between reads (default: 2)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run-dir", type=Path, help="start or resume a recording under data/")
    mode.add_argument("--offline", metavar="RUN_DIR", type=Path, help="replay a saved window")
    args = parser.parse_args(argv)

    directory = args.offline or args.run_dir
    if directory is None:
        directory = DATA / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if not args.offline and DATA not in directory.resolve().parents:
        parser.error("--run-dir must be a directory under this lesson's data/")
    defaults = {"events_requested": 15, "measured_polls": 30, "target_interval_s": 2.0}
    if args.offline or (directory / "window.json").exists():
        defaults = json.loads((directory / "window.json").read_bytes())
    run_sample(
        directory,
        args.events if args.events is not None else defaults["events_requested"],
        args.polls if args.polls is not None else defaults["measured_polls"],
        args.interval if args.interval is not None else defaults["target_interval_s"],
        offline=args.offline is not None,
    )


if __name__ == "__main__":
    main()
