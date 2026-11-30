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

# Prices, sizes, fee rates and amounts in pUSD or USDC are integers in millionths.
MICRO = 10**6

# Ten micro-USDC per fee step (PF-16).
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
    """Prices with shares available on one side of the book, and their sizes."""
    available = {}
    for level in side:
        size = to_micro(level["size"])
        if size > 0:
            available[to_micro(level["price"])] = size
    return available


def mirror_differences(yes, no):
    """Price levels where the NO book is not the YES book seen from the other side.

    Flip the YES prices and keep their sizes as the prediction (PF-15).
    For each mismatch return (NO side, NO price, predicted size, displayed size).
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
    """Estimate one leg's fee in micro-USDC, assuming a floor to the PF-16 step."""
    steps = shares * rate * price * (MICRO - price) // (MICRO**3 * FEE_STEP)
    return steps * FEE_STEP


def quantile(values, q):
    """Nearest-rank quantile: always one of the observed values."""
    ordered = sorted(values)
    numerator, denominator = Decimal(str(q)).as_integer_ratio()
    rank = (numerator * len(ordered) + denominator - 1) // denominator
    return ordered[max(rank, 1) - 1]


def retry_delay(header, attempt):
    delay = 1 + attempt
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                return delay
        delay = max(delay, seconds)
    return delay


def fetch_json(url, payload=None, cache_path=None):
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "lesson-script"},
    )
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
            decoded = json.loads(raw, parse_float=Decimal)
            if cache_path is not None:
                cache_path.write_bytes(raw)
            return decoded
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == 3:
                raise RuntimeError(f"{url} failed: {error}") from None
            retry_after = None
            if isinstance(error, urllib.error.HTTPError) and error.code == 429:
                retry_after = (error.headers or {}).get("Retry-After")
            time.sleep(retry_delay(retry_after, attempt))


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


def listed_markets(page_size, cache_dir):
    """Walk the volume-ordered Gamma listing until the caller has enough markets."""
    offset = 0
    while True:
        listed = fetch_json(
            f"{GAMMA_URL}/markets?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit={page_size}&offset={offset}",
            cache_path=cache_dir / f"markets-{offset}.json" if cache_dir is not None else None,
        )
        yield from listed
        if len(listed) < page_size:
            return
        offset += len(listed)


def pick_markets(count, cache_dir=None):
    """Up to `count` distinct binary markets that accept orders, by 24h volume (PF-14)."""
    markets = {}
    for market in listed_markets(min(count * 3, 100), cache_dir):
        if not (market.get("enableOrderBook") and market.get("acceptingOrders")):
            continue
        condition = market.get("conditionId")
        if not condition or condition in markets:
            continue
        version = market.get("version")
        if version == "v2":
            ids = market.get("positionIds")
        elif version == "v1":
            try:
                ids = json.loads(market.get("clobTokenIds"))
            except (TypeError, ValueError):
                continue
        else:
            continue
        if not isinstance(ids, list) or len(ids) != 2:
            continue
        if any(type(token) not in (str, int) for token in ids):
            continue
        ids = [str(token) for token in ids]
        if not all(token.isascii() and token.isdecimal() for token in ids):
            continue
        yes, no = (token.lstrip("0") or "0" for token in ids)
        if yes == no:
            continue
        markets[condition] = {
            "question": market["question"],
            "condition": condition,
            "yes": yes,
            "no": no,
            "rate": fee_rate(market),
        }
        if len(markets) == count:
            break
    return list(markets.values())


def observe(markets, polls, interval, cache_dir=None):
    """Poll the books. Returns (measurements, counts of pairs left out)."""
    request = [{"token_id": market[side]} for market in markets for side in ("yes", "no")]
    measurements = []
    skipped = {"missing": 0, "different_state": 0, "empty_side": 0}
    for poll in range(polls):
        started = time.monotonic()
        cache_path = cache_dir / f"books-{poll + 1}.json" if cache_dir is not None else None
        batch = fetch_json(f"{CLOB_URL}/books", request, cache_path=cache_path)
        books = {book["asset_id"]: book for book in batch}
        for market in markets:
            yes, no = books.get(market["yes"]), books.get(market["no"])
            if any(
                not book or not book.get("timestamp")
                or not isinstance(book.get("hash"), str) or not book["hash"].strip()
                for book in (yes, no)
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
    print("mirror check: displayed NO sizes against YES sizes at complementary prices")
    print(f"  holds at every price level in {count - len(unmirrored)} of {count} measured pairs")
    for m in unmirrored[:10]:
        side, price, implied, shown = m["differences"][0]
        print(
            f"  ! {m['market']['question'][:40]}, state {m['state'][0]}:"
            f" {len(m['differences'])} level(s) differ, first is NO {side} at {pusd(price, 3)}:"
            f" {pusd(shown, 2)} shown, {pusd(implied, 2)} predicted from the YES book"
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
        print("  model assumes 1 USDC = 1 pUSD and floors each leg's fee to a 0.00001 USDC step")
        print(f"  paid above {pairs} pUSD   {spread_line(over, 5)} pUSD")
        print(f"  taker fees            {spread_line(fees, 5)} USDC")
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
    if args.polls < 1 or not math.isfinite(args.interval) or args.interval <= 0:
        parser.error("--polls must be positive and --interval must be finite and positive")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    cache_dir = Path(__file__).resolve().parent / "data" / run_id
    cache_dir.mkdir(parents=True)
    print(f"Raw market listings and book batches: {cache_dir}", flush=True)
    markets = pick_markets(args.markets, cache_dir=cache_dir)
    if not markets:
        raise SystemExit("The listing contained no eligible binary markets.")
    if len(markets) < args.markets:
        print(f"Listing exhausted: selected {len(markets)} of {args.markets} requested markets.")

    started = datetime.now(timezone.utc)
    measurements, skipped = observe(markets, args.polls, args.interval, cache_dir=cache_dir)
    ended = datetime.now(timezone.utc)
    print(
        f"{len(markets)} markets, {args.polls} reads {args.interval:g} s apart,"
        f" {started:%Y-%m-%d %H:%M:%S} .. {ended:%H:%M:%S} UTC"
    )
    report(markets, measurements, skipped, args.polls)


if __name__ == "__main__":
    main()
