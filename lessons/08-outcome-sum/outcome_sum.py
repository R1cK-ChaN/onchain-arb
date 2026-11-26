#!/usr/bin/env python3
"""Lesson 8: do the YES prices of mutually exclusive outcomes sum to 1?

An event such as "who wins the election" is a group of binary markets, one
per outcome, of which exactly one resolves YES (PF-17). Each market has its
own order book and nothing matches orders across them. This script polls the
books of the most traded such events and measures two sums.

- Best YES bids. 1 pUSD can be turned into one YES of every outcome, so bids
  that sum to more than 1 are a gain before fees, at once.
- Best YES asks. One YES of every outcome pays 1 pUSD when the event
  resolves, so asks that sum to less than 1 are a gain before fees, later,
  and only if the outcomes on offer are all the outcomes there are.

Read-only: `GET /events` on the Gamma API and `POST /books` on the CLOB API
(PF-14, PF-18). No account, no key, no order. Protocol facts are cited by id
from docs/protocol-facts.md.
"""

import argparse
import gzip
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal

GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com"

# Prices, sizes, fee rates and pUSD amounts are integers in millionths.
MICRO = 10**6

# PF-16: fees are kept to 5 decimal places of pUSD.
FEE_STEP = 10

REFERENCE_SETS = 100 * MICRO  # gains and fees are quoted for 100 sets

BOOKS_PER_REQUEST = 500  # PF-14
EVENTS_LISTED = 50  # PF-18: the largest page served without compression


def to_micro(text):
    """A decimal string from the API as an exact integer count of millionths."""
    scaled = Decimal(text) * MICRO
    if scaled != scaled.to_integral_value():
        raise ValueError(f"{text} is finer than one millionth")
    return int(scaled)


def taker_fee(shares, price, rate):
    """PF-16: shares * rate * p * (1 - p), cut off after the fifth decimal."""
    steps = shares * rate * price * (MICRO - price) // (MICRO**3 * FEE_STEP)
    return steps * FEE_STEP


def top_of_book(book):
    """Best bid and best ask as (price, size), or None for an empty side. PF-14."""

    def best(side):
        if not book or not book[side]:
            return None
        level = book[side][-1]  # bids ascend and asks descend: the best is last
        return to_micro(level["price"]), to_micro(level["size"])

    return {"bid": best("bids"), "ask": best("asks")}


def measure_event(legs, complete):
    """Both sums for one state of an event.

    `legs` holds one entry per tradable outcome: its fee rate and its best YES
    bid and ask. Prices are millionths of a pUSD per share; gains and fees are
    millionths of a pUSD for REFERENCE_SETS sets.

    Selling does not need every outcome: an outcome with no bid stays unsold.
    Buying does: `ask_sum` is None unless the outcomes are a complete set
    (`complete`) and every one of them has an ask.
    """
    bids = [(leg["bid"], leg["rate"]) for leg in legs if leg["bid"]]
    bid_sum = sum(price for (price, _), _ in bids)
    sell_fees = sum(taker_fee(REFERENCE_SETS, price, rate) for (price, _), rate in bids)
    result = {
        "bid_sum": bid_sum,
        "bid_legs": len(bids),
        "sell_fees": sell_fees,
        "sell_net": REFERENCE_SETS * (bid_sum - MICRO) // MICRO - sell_fees,
        "sell_size": min((size for (_, size), _ in bids), default=0),
        "ask_sum": None,
    }
    if complete and all(leg["ask"] for leg in legs):
        ask_sum = sum(leg["ask"][0] for leg in legs)
        buy_fees = sum(taker_fee(REFERENCE_SETS, leg["ask"][0], leg["rate"]) for leg in legs)
        result.update(
            ask_sum=ask_sum,
            buy_fees=buy_fees,
            buy_net=REFERENCE_SETS * (MICRO - ask_sum) // MICRO - buy_fees,
            buy_size=min(leg["ask"][1] for leg in legs),
        )
    return result


def is_tradable(market):
    return bool(
        market.get("active")
        and not market.get("closed")
        and market.get("acceptingOrders")
        and market.get("enableOrderBook")
    )


def is_complete(event):
    """Whether the tradable outcomes are all the outcomes that can still win.

    PF-17: an augmented event can gain outcomes, and its unnamed ones are not
    traded, so it never qualifies. Otherwise every outcome must be tradable or
    already resolved NO.
    """
    if event.get("negRiskAugmented"):
        return False
    for market in event["markets"]:
        if market.get("closed"):
            if json.loads(market.get("outcomePrices") or "[]") != ["0", "1"]:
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
    rank = -(-q * len(ordered) // 1)  # ceiling
    return ordered[max(int(rank), 1) - 1]


def fetch_json(url, payload=None):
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
                return json.loads(raw)
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == 3:
                raise RuntimeError(f"{url} failed: {error}") from None
            time.sleep(1 + attempt)


def fee_rate(market):
    """The market's taker fee rate in millionths, or None if it cannot be applied."""
    schedule = market.get("feeSchedule")
    if not market.get("feesEnabled") or not schedule:
        return 0
    if schedule.get("exponent") != 1:
        return None  # PF-16 covers the published formula only
    return to_micro(str(schedule["rate"]))


def yes_token(market):
    """PF-14: the YES identifier is index 0."""
    if market.get("version") == "v2":
        ids = market.get("positionIds") or []
    else:
        ids = json.loads(market.get("clobTokenIds") or "[]")
    return str(ids[0]) if len(ids) == 2 else None


def pick_events(count):
    """The `count` most traded negative-risk events. PF-17, PF-18."""
    listed = fetch_json(
        f"{GAMMA_URL}/events?active=true&closed=false"
        f"&order=volume24hr&ascending=false&limit={EVENTS_LISTED}"
    )
    events = []
    for event in listed:
        if not event.get("negRisk"):
            continue
        outcomes = [
            {"token": yes_token(market), "rate": fee_rate(market)}
            for market in event["markets"]
            if is_tradable(market)
        ]
        if len(outcomes) < 2 or any(o["token"] is None or o["rate"] is None for o in outcomes):
            continue
        events.append(
            {
                "title": event["title"],
                "listed": len(event["markets"]),
                "augmented": bool(event.get("negRiskAugmented")),
                "complete": is_complete(event),
                "outcomes": outcomes,
            }
        )
        if len(events) == count:
            break
    return events


def read_books(tokens):
    books = {}
    for start in range(0, len(tokens), BOOKS_PER_REQUEST):
        chunk = [{"token_id": token} for token in tokens[start : start + BOOKS_PER_REQUEST]]
        for book in fetch_json(f"{CLOB_URL}/books", chunk):
            books[book["asset_id"]] = book
    return books


def observe(events, polls, interval):
    """Read every book `polls + 1` times; measure each event in the first `polls`.

    The books of an event belong to different markets and share no timestamp,
    so one response does not prove they stood side by side. A state counts as
    `held` when every book of the event has the same hash in the next read
    (PF-14): then all of them did stand side by side, for that long.
    """
    tokens = [outcome["token"] for event in events for outcome in event["outcomes"]]
    for event in events:
        event["states"] = []
    previous = {}
    for poll in range(polls + 1):
        started = time.monotonic()
        books = read_books(tokens)
        for index, event in enumerate(events):
            event_books = [books.get(outcome["token"]) for outcome in event["outcomes"]]
            fingerprint = tuple(book and book["hash"] for book in event_books)
            if index in previous:
                earlier = previous.pop(index)
                earlier["held"] = earlier["fingerprint"] == fingerprint
            if poll == polls:
                continue
            legs = [
                {"rate": outcome["rate"], **top_of_book(book)}
                for outcome, book in zip(event["outcomes"], event_books)
            ]
            state = measure_event(legs, event["complete"])
            state["fingerprint"] = fingerprint
            event["states"].append(state)
            previous[index] = state
        if poll < polls:
            time.sleep(max(0.0, interval - (time.monotonic() - started)))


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
    print(f"  {label:<44} {len(chosen):6d} of {len(states)}   ({held} held to the next read)")


def report(events, interval):
    states = [state for event in events for state in event["states"]]
    sets = REFERENCE_SETS // MICRO
    held = sum(1 for state in states if state["held"])
    print(f"  event states read                  {len(states):6d}")
    print(f"  every book the same in the next read {held:4d}")
    print()

    print("selling one YES of every outcome at the best bids; the set is made from 1 pUSD")
    count_line("bids sum to more than 1 pUSD", [s for s in states if s["bid_sum"] > MICRO], states)
    count_line("still a gain after taker fees", [s for s in states if s["sell_net"] > 0], states)
    print(f"  bid sum minus 1:  {spread_line([s['bid_sum'] - MICRO for s in states])} pUSD")
    above = [s for s in states if s["bid_sum"] > MICRO]
    if above:
        print(f"  when above 1, for {sets} sets:")
        gross = [s["sell_net"] + s["sell_fees"] for s in above]
        print(f"    gain before fees  {spread_line(gross, 2)} pUSD")
        print(f"    taker fees        {spread_line([s['sell_fees'] for s in above], 2)} pUSD")
        print(f"    gain after fees   {spread_line([s['sell_net'] for s in above], 2)} pUSD")
        print(f"    sets the bids can take  {spread_line([s['sell_size'] for s in above], 2)}")
    print()

    whole = [state for event in events if event["complete"] for state in event["states"]]
    offered = [s for s in whole if s["ask_sum"] is not None]
    complete = sum(1 for event in events if event["complete"])
    print("buying one YES of every outcome at the best asks; one of them pays 1 pUSD at the end")
    print(f"  events whose tradable outcomes are a complete set   {complete} of {len(events)}")
    print(f"  their states with an ask on every outcome           {len(offered)} of {len(whole)}")
    if offered:
        below = [s for s in offered if s["ask_sum"] < MICRO]
        count_line("asks sum to less than 1 pUSD", below, offered)
        count_line("still a gain after taker fees", [s for s in below if s["buy_net"] > 0], offered)
        print(f"  ask sum minus 1:  {spread_line([s['ask_sum'] - MICRO for s in offered])} pUSD")
    print()

    print("each event")
    print(
        f"  {'event':<36} {'out':>3} {'set':>4} {'rate':>5}  {'bid sum':>17}"
        f"  {'ask sum':>17}  {'>1':>5} {'longest':>7}  {'best net':>8}"
    )
    print(
        f"  {'':<36} {'':>3} {'':>4} {'':>5}  {'median      max':>17}"
        f"  {'min   median':>17}  {'':>5} {'':>7}  {f'/{sets} sets':>8}"
    )
    for event in events:
        observed = event["states"]
        bid_sums = [s["bid_sum"] for s in observed]
        ask_sums = [s["ask_sum"] for s in observed if s["ask_sum"] is not None]
        asks = (
            f"{pusd(min(ask_sums), 3):>7} {pusd(quantile(ask_sums, 0.5), 3):>8}"
            if ask_sums
            else f"{'-':>16}"
        )
        rates = sorted({outcome["rate"] for outcome in event["outcomes"]})
        rate = f"{rates[0] / MICRO:.2f}" if len(rates) == 1 else "mix"
        run = longest_run(s["bid_sum"] > MICRO for s in observed)
        print(
            f"  {event['title'][:36]:<36} {len(event['outcomes']):>3}"
            f" {'yes' if event['complete'] else 'no':>4} {rate:>5}"
            f"  {pusd(quantile(bid_sums, 0.5), 3):>7} {pusd(max(bid_sums), 3):>8}"
            f"  {asks:>17}  {sum(1 for b in bid_sums if b > MICRO):>5}"
            f" {run * interval:>6.0f}s  {pusd(max(s['sell_net'] for s in observed), 2):>8}"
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

    events = pick_events(args.events)
    if not events:
        raise SystemExit("No negative-risk event was listed.")

    started = datetime.now(timezone.utc)
    observe(events, args.polls, args.interval)
    ended = datetime.now(timezone.utc)
    outcomes = sum(len(event["outcomes"]) for event in events)
    print(
        f"{len(events)} events with {outcomes} tradable outcomes,"
        f" {args.polls} states {args.interval:g} s apart,"
        f" {started:%Y-%m-%d %H:%M:%S} .. {ended:%H:%M:%S} UTC"
    )
    report(events, args.interval)


if __name__ == "__main__":
    main()
