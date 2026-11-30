#!/usr/bin/env python3
"""Lesson 7: does YES + NO ever cost less than 1 on Polymarket's order book?

One YES and one NO share of a market merge into 1 pUSD (PF-13). This script
polls the public order books of the most traded binary markets and measures,
for every market at every poll,

- what one YES plus one NO costs at the best asks, against 1 pUSD,
- what one YES plus one NO sells for at the best bids, against 1 pUSD,
- whether the NO book is the YES book seen from the other side (PF-15), and
- the quoted cost, including estimated fees, of buying 100 pairs when the
  best asks show enough shares and the fee rate is known (PF-16).

Read-only: `GET /markets` on the Gamma API and `POST /books` on the CLOB API
(PF-14). No account, no key, no order. Protocol facts are cited by id from
docs/protocol-facts.md.
"""

import argparse
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

GAMMA_URL = "https://gamma-api.polymarket.com"
CLOB_URL = "https://clob.polymarket.com"

# Prices, sizes, fee rates and pUSD amounts are integers in millionths.
# Outcome tokens and pUSD have 6 decimals; no API value seen is finer.
MICRO = 10**6

# PF-16: fees are kept to 5 decimal places of pUSD.
FEE_STEP = 10

REFERENCE_PAIRS = 100 * MICRO  # the published fee table also uses 100 shares


def to_micro(text):
    """A decimal string from the API as an exact integer count of millionths."""
    numerator, denominator = Decimal(text).as_integer_ratio()
    units, remainder = divmod(numerator * MICRO, denominator)
    if remainder:
        raise ValueError(f"{text} is finer than one millionth")
    return units


def levels(side):
    """One side of a book as {price: size}."""
    return {to_micro(level["price"]): to_micro(level["size"]) for level in side}


def mirror_differences(yes, no):
    """Price levels where the NO book is not the YES book seen from the other side.

    PF-15: every YES bid at p should be a NO ask at 1 - p of the same size, and
    every YES ask a NO bid. Returns (NO side, NO price, size the YES book
    implies, size the NO book shows) for each level that disagrees.
    """
    differences = []
    for no_side, yes_side in (("asks", "bids"), ("bids", "asks")):
        implied = {MICRO - price: size for price, size in levels(yes[yes_side]).items()}
        shown = levels(no[no_side])
        for price in sorted(implied.keys() | shown.keys()):
            if implied.get(price, 0) != shown.get(price, 0):
                differences.append((no_side, price, implied.get(price, 0), shown.get(price, 0)))
    return differences


def measure(yes, no):
    """Best prices of both books and what a YES + NO pair costs and sells for.

    An unavailable side has no quote. Returns None when neither sum exists.
    Prices are in millionths of a pUSD per share. The pair size is the depth
    at the two best asks, in millionths of a share.
    """
    yes_bids, yes_asks = levels(yes["bids"]), levels(yes["asks"])
    no_bids, no_asks = levels(no["bids"]), levels(no["asks"])
    has_asks = bool(yes_asks and no_asks)
    has_bids = bool(yes_bids and no_bids)
    if not (has_asks or has_bids):
        return None
    yes_bid, yes_ask = max(yes_bids, default=None), min(yes_asks, default=None)
    no_bid, no_ask = max(no_bids, default=None), min(no_asks, default=None)
    return {
        "yes_bid": yes_bid,
        "yes_ask": yes_ask,
        "no_bid": no_bid,
        "no_ask": no_ask,
        "yes_spread": yes_ask - yes_bid if yes_asks and yes_bids else None,
        "ask_sum": yes_ask + no_ask if has_asks else None,
        "bid_sum": yes_bid + no_bid if has_bids else None,
        "pair_size": min(yes_asks[yes_ask], no_asks[no_ask]) if has_asks else None,
    }


def taker_fee(shares, price, rate):
    """PF-16: shares * rate * p * (1 - p), cut off after the fifth decimal."""
    steps = shares * rate * price * (MICRO - price) // (MICRO**3 * FEE_STEP)
    return steps * FEE_STEP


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
        headers={"Content-Type": "application/json", "User-Agent": "lesson-script"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response, parse_float=Decimal)
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == 3:
                raise RuntimeError(f"{url} failed: {error}") from None
            time.sleep(1 + attempt)


def fee_rate(market):
    """The market's taker fee rate in millionths, or None if it cannot be applied."""
    enabled = market.get("feesEnabled")
    if enabled is False:
        return 0
    schedule = market.get("feeSchedule")
    if enabled is not True or not isinstance(schedule, dict):
        return None
    exponent = schedule.get("exponent")
    if isinstance(exponent, bool) or exponent != 1:
        return None
    try:
        rate = to_micro(str(schedule.get("rate")))
    except (InvalidOperation, ValueError, OverflowError):
        return None
    return rate if rate >= 0 else None


def pick_markets(count):
    """The `count` most traded binary markets that accept orders. PF-14."""
    listed = fetch_json(
        f"{GAMMA_URL}/markets?active=true&closed=false"
        f"&order=volume24hr&ascending=false&limit={count * 3}"
    )
    markets = []
    for market in listed:
        if not (market.get("enableOrderBook") and market.get("acceptingOrders")):
            continue
        version = market.get("version")
        if version == "v2":
            ids = market.get("positionIds") or []
        elif version == "v1":
            ids = json.loads(market.get("clobTokenIds") or "[]")
        else:
            continue
        if len(ids) != 2:
            continue
        markets.append(
            {
                "question": market["question"],
                "condition": market["conditionId"],
                "yes": str(ids[0]),
                "no": str(ids[1]),
                "rate": fee_rate(market),
            }
        )
        if len(markets) == count:
            break
    return markets


def observe(markets, polls, interval):
    """Poll the books. Returns (measurements, counts of pairs left out)."""
    request = [{"token_id": market[side]} for market in markets for side in ("yes", "no")]
    measurements = []
    skipped = {"missing": 0, "different_state": 0, "empty_side": 0}
    for poll in range(polls):
        started = time.monotonic()
        books = {book["asset_id"]: book for book in fetch_json(f"{CLOB_URL}/books", request)}
        for market in markets:
            yes, no = books.get(market["yes"]), books.get(market["no"])
            if any(
                not book or not book.get("timestamp") or not book.get("hash") for book in (yes, no)
            ):
                skipped["missing"] += 1
                continue
            # The two views are compared only as one state of the book: the
            # timestamp is the time of the book's last change (PF-14).
            if yes["timestamp"] != no["timestamp"]:
                skipped["different_state"] += 1
                continue
            result = measure(yes, no)
            if result is None:
                skipped["empty_side"] += 1
                continue
            result["market"] = market
            result["state"] = (yes["timestamp"], yes["hash"], no["hash"])
            result["differences"] = mirror_differences(yes, no)
            measurements.append(result)
        if poll + 1 < polls:
            time.sleep(max(0.0, interval - (time.monotonic() - started)))
    return measurements, skipped


def pusd(amount, places=4):
    if amount is None:
        return "–"
    return f"{amount / MICRO:,.{places}f}"


def spread_line(values, places=4):
    return (
        f"median {pusd(quantile(values, 0.5), places)}   90% {pusd(quantile(values, 0.9), places)}"
        f"   max {pusd(max(values), places)}"
    )


def report(markets, measurements, skipped, polls):
    total = len(markets) * polls
    states = {(m["market"]["condition"], m["state"]) for m in measurements}
    print(f"  pairs of books requested       {total:6d}")
    print(f"  book or state ID missing       {skipped['missing']:6d}")
    print(f"  two views at different states  {skipped['different_state']:6d}")
    print(f"  neither pair quote available   {skipped['empty_side']:6d}")
    print(
        f"  measured                       {len(measurements):6d}"
        f"  ({len(states)} distinct pair states)"
    )
    print()
    if not measurements:
        raise SystemExit("Nothing was measured.")
    count = len(measurements)

    unmirrored = [m for m in measurements if m["differences"]]
    print("the NO book is the YES book with every price p turned into 1 - p")
    print(f"  holds at every price level in {count - len(unmirrored)} of {count} measured pairs")
    for m in unmirrored[:10]:
        side, price, implied, shown = m["differences"][0]
        print(
            f"  ! {m['market']['question'][:40]}, state {m['state'][0]}:"
            f" {len(m['differences'])} level(s) differ, first is NO {side} at {pusd(price, 3)}:"
            f" {pusd(shown, 2)} shown, {pusd(implied, 2)} implied by the YES book"
            f" (best NO bid/ask {pusd(m['no_bid'], 3)}/{pusd(m['no_ask'], 3)})"
        )
    print()

    asks = [m for m in measurements if m["ask_sum"] is not None]
    bids = [m for m in measurements if m["bid_sum"] is not None]
    both = [m for m in asks if m["bid_sum"] is not None]
    below = [m for m in asks if m["ask_sum"] < MICRO]
    above = [m for m in bids if m["bid_sum"] > MICRO]
    as_spread = sum(
        m["ask_sum"] - MICRO == m["yes_spread"] == MICRO - m["bid_sum"]
        for m in both
    )
    print("one YES + one NO against the 1 pUSD they merge into")
    print(f"  quoted at the best asks for less than 1 pUSD   {len(below)} of {len(asks)}")
    print(f"  quoted at the best bids for more than 1 pUSD   {len(above)} of {len(bids)}")
    print(f"  both sums miss 1 by exactly the YES spread     {as_spread} of {len(both)}")
    if asks:
        print(f"  asks sum to 1 plus: {spread_line([m['ask_sum'] - MICRO for m in asks])} pUSD")
    for m in below + above:
        print(
            f"  ! {m['market']['question'][:50]}: asks {pusd(m['ask_sum'])},"
            f" bids {pusd(m['bid_sum'])}, state {m['state'][0]}"
        )
    print()

    deep = [m for m in asks if m["pair_size"] >= REFERENCE_PAIRS]
    priced = [m for m in deep if m["market"]["rate"] is not None]
    pairs = REFERENCE_PAIRS // MICRO
    print(f"quoted cost to buy {pairs} YES + {pairs} NO and merge into {pairs} pUSD")
    print(f"  both best asks hold {pairs} shares in {len(deep)} of {len(asks)} ask pairs")
    print(
        f"  fee rate unknown or unsupported in {len(deep) - len(priced)}"
        f" of {len(deep)} with enough depth"
    )
    print(f"  priced at both best asks with a known fee: {len(priced)} of {len(asks)} ask pairs")
    if priced:
        over = [REFERENCE_PAIRS * (m["ask_sum"] - MICRO) // MICRO for m in priced]
        fees = [
            taker_fee(REFERENCE_PAIRS, m["yes_ask"], m["market"]["rate"])
            + taker_fee(REFERENCE_PAIRS, m["no_ask"], m["market"]["rate"])
            for m in priced
        ]
        loss = [a + b for a, b in zip(over, fees)]
        print(f"  paid above {pairs} pUSD   {spread_line(over, 5)} pUSD")
        print(f"  taker fees            {spread_line(fees, 5)} pUSD")
        print(f"  loss, before gas      {spread_line(loss, 5)} pUSD")
        print(f"  smallest loss         {pusd(min(loss), 5)} pUSD")
    print()

    last = {}
    for m in measurements:
        last[m["market"]["condition"]] = m
    seen = {}
    for condition, _ in states:
        seen[condition] = seen.get(condition, 0) + 1
    print("last measured state of each market")
    print(
        f"  {'market':<44} {'rate':>5}  {'YES bid/ask':>13}  {'NO bid/ask':>13}"
        f"  {'ask sum':>7}  states"
    )
    for market in markets:
        m = last.get(market["condition"])
        if m is None:
            print(f"  {market['question'][:44]:<44} never measured")
            continue
        rate = "?" if market["rate"] is None else f"{market['rate'] / MICRO:.2f}"
        print(
            f"  {market['question'][:44]:<44} {rate:>5}"
            f"  {pusd(m['yes_bid'], 3):>6}/{pusd(m['yes_ask'], 3):<6}"
            f"  {pusd(m['no_bid'], 3):>6}/{pusd(m['no_ask'], 3):<6}"
            f"  {pusd(m['ask_sum'], 3):>7}  {seen[market['condition']]:6d}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markets", type=int, default=20, help="markets to watch (default: 20)")
    parser.add_argument("--polls", type=int, default=30, help="reads of every book (default: 30)")
    parser.add_argument(
        "--interval", type=float, default=2.0, help="seconds between reads (default: 2)"
    )
    args = parser.parse_args()
    if not 1 <= args.markets <= 250:
        parser.error("--markets must be between 1 and 250 (one request carries all books)")

    markets = pick_markets(args.markets)
    if not markets:
        raise SystemExit("No market that accepts orders was listed.")

    started = datetime.now(timezone.utc)
    measurements, skipped = observe(markets, args.polls, args.interval)
    ended = datetime.now(timezone.utc)
    print(
        f"{len(markets)} markets, {args.polls} reads {args.interval:g} s apart,"
        f" {started:%Y-%m-%d %H:%M:%S} .. {ended:%H:%M:%S} UTC"
    )
    report(markets, measurements, skipped, args.polls)


if __name__ == "__main__":
    main()
