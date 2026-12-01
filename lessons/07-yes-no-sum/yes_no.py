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
import fcntl
import json
import math
import os
import re
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from evidence import Evidence, atomic_write

DATA = Path(__file__).resolve().parent / "data"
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


def listed_markets(page_size, request_json, cached_before):
    """Walk the volume-ordered Gamma listing until the caller has enough markets."""
    offset = 0
    while True:
        listed = request_json(
            f"markets-{offset}",
            f"{GAMMA_URL}/markets?active=true&closed=false"
            f"&order=volume24hr&ascending=false&limit={page_size}&offset={offset}",
            cached_only=offset < cached_before,
        )
        yield from listed
        if len(listed) < page_size:
            return
        offset += len(listed)


def pick_markets(count, request_json, cached_before=-1):
    """Up to `count` distinct binary markets that accept orders, by 24h volume (PF-14)."""
    markets = {}
    for market in listed_markets(min(count * 3, 100), request_json, cached_before):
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


def book_batches(markets, polls, interval, store, last_recorded):
    """Read each numbered batch and expose its recorded UTC request window."""
    request = [{"token_id": market[side]} for market in markets for side in ("yes", "no")]
    for poll in range(1, polls + 1):
        batch = store.request_json(
            f"books-{poll:04d}", f"{CLOB_URL}/books", request, cached_only=poll < last_recorded
        )
        started, ended = store.last_started_utc, store.last_ended_utc
        yield batch, started, ended
        if not store.offline and poll < polls:
            elapsed = (datetime.now(timezone.utc) - started).total_seconds()
            if elapsed < interval:
                time.sleep(interval - max(0, elapsed))


def observe(markets, batches):
    """Apply the same book and state checks to each pair in every batch."""
    measurements = []
    skipped = {"missing": 0, "different_state": 0, "empty_side": 0}
    windows = []
    for batch, started, ended in batches:
        if windows and started < windows[-1][1]:
            raise ValueError("Book requests are out of time order.")
        windows.append((started, ended))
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
    return measurements, skipped, windows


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


def validate_settings(markets, polls, interval):
    if type(markets) is not int or not 1 <= markets <= 250:
        raise ValueError("--markets must be between 1 and 250 (one request carries all books)")
    if type(polls) is not int or polls < 1:
        raise ValueError("--polls must be positive")
    if type(interval) not in (int, float) or not math.isfinite(interval) or interval <= 0:
        raise ValueError("--interval must be finite and positive")


def run_settings(args, guards):
    """Lock the named run and read its settings before opening any request."""
    if args.offline and not args.run:
        raise ValueError("--offline needs --run NAME")
    name = args.run or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        raise ValueError("--run must be a directory name under data/")
    directory = DATA / name
    config = directory / "run.json"
    defaults = {"markets": 20, "polls": 30, "interval": 2.0}
    supplied = {key: getattr(args, key) for key in defaults if getattr(args, key) is not None}
    settings = {**defaults, **supplied}
    validate_settings(**settings)
    if not args.offline:
        directory.mkdir(parents=True, exist_ok=True)
    handle = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    guards.callback(os.close, handle)
    mode = fcntl.LOCK_SH if args.offline else fcntl.LOCK_EX
    try:
        fcntl.flock(handle, mode | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError(f"Another process is using {directory}") from None
    if config.is_file():
        settings = json.loads(config.read_bytes())
        if not isinstance(settings, dict) or set(settings) != set(defaults):
            raise ValueError(f"Invalid settings in {config}")
        validate_settings(**settings)
        for key, value in supplied.items():
            if value != settings[key]:
                raise ValueError(f"--{key} conflicts with the recorded settings in {config}")
    else:
        if args.offline:
            raise ValueError(f"Missing run settings: {config}")
        if any(directory.iterdir()):
            raise ValueError(f"Run directory has files but no run settings: {directory}")
        atomic_write(config, (json.dumps(settings, indent=2) + "\n").encode())
    return directory, settings


def last_request(directory, host, prefix):
    """The next live request can only follow the already recorded prefix."""
    names = (path.name[len(prefix):] for path in (directory / "raw" / host).glob(f"{prefix}*"))
    return max((int(name) for name in names if name.isascii() and name.isdecimal()), default=-1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markets", type=int, help="markets to watch (default: 20)")
    parser.add_argument("--polls", type=int, help="reads of every book (default: 30)")
    parser.add_argument("--interval", type=float, help="target seconds between reads (default: 2)")
    parser.add_argument("--run", help="directory name under data/ (default: new UTC timestamp)")
    parser.add_argument("--offline", action="store_true", help="only use saved replies from --run")
    args = parser.parse_args()
    with ExitStack() as guards:
        try:
            directory, settings = run_settings(args, guards)
        except (ValueError, OSError) as error:
            parser.error(str(error))
        sample(
            directory, args.offline, settings["markets"], settings["polls"], settings["interval"]
        )


def sample(directory, offline, count, polls, interval):
    store = Evidence(directory, offline=offline)
    print(f"Raw market listings and book batches: data/{directory.name}", flush=True)
    last_poll = last_request(directory, "clob.polymarket.com", "books-")
    last_page = last_request(directory, "gamma-api.polymarket.com", "markets-")
    # After polling starts, every page selecting the markets must already exist.
    markets = pick_markets(count, store.request_json, math.inf if last_poll >= 1 else last_page)
    if not markets:
        raise SystemExit("The listing contained no eligible binary markets.")
    if len(markets) < count:
        print(f"Listing exhausted: selected {len(markets)} of {count} requested markets.")

    batches = book_batches(markets, polls, interval, store, last_poll)
    measurements, skipped, windows = observe(markets, batches)
    started, ended = windows[0][0], windows[-1][1]
    print(
        f"{len(markets)} markets, {polls} reads, target interval {interval:g} s,"
        f" {started:%Y-%m-%d %H:%M:%S} .. {ended:%Y-%m-%d %H:%M:%S} UTC"
    )
    if len(windows) > 1:
        gaps = [(b[0] - a[0]).total_seconds() for a, b in zip(windows, windows[1:])]
        print(f"Largest gap between book request starts: {max(gaps):.3f} s")
    report(markets, measurements, skipped, polls)


if __name__ == "__main__":
    main()
