"""Capture public Polymarket order books and revisit each broken mirror."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from evidence import compare, has_paired_quote

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
SIDES = ("yes", "no")
FOLLOW_ROUNDS = 7
FOLLOW_INTERVAL = 0.4


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def utc_instant(value):
    if not isinstance(value, str):
        raise ValueError("expected a UTC timestamp")
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() != timedelta(0):
        raise ValueError("expected a UTC timestamp")
    return instant


def listed_markets(page_size, archive):
    offset = 0
    while True:
        query = urlencode({
            "active": "true", "closed": "false", "order": "volume24hr",
            "ascending": "false", "limit": page_size, "offset": offset,
        })
        listed, meta = archive.fetch(f"{GAMMA}/markets?{query}", None, time.monotonic_ns,
                                     key=f"listing-{offset}")
        if not isinstance(listed, list):
            raise RuntimeError(f"Market selection failed: {meta.get('error', 'expected a list')}")
        yield from listed
        if not listed or len(listed) < page_size:
            return
        offset += len(listed)


def pick_markets(count, archive):
    markets = {}
    for market in listed_markets(min(count * 3, 100), archive):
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
        if any(type(token) not in (str, int) or not str(token).strip() for token in ids):
            continue
        yes, no = map(str, ids)
        if yes == no:
            continue
        markets[condition] = {
            "question": market["question"], "condition": condition, "yes": yes, "no": no,
        }
        if len(markets) == count:
            return list(markets.values())
    raise RuntimeError(f"Only {len(markets)} of {count} requested binary markets were listed")


def read_books(tokens, batch, now_ns, archive, key):
    if batch:
        payload = [{"token_id": token} for token in tokens]
        rows, meta = archive.fetch(f"{CLOB}/books", payload, now_ns, key=key)
    else:
        query = urlencode({"token_id": tokens[0]})
        book, meta = archive.fetch(f"{CLOB}/book?{query}", None, now_ns, key=key)
        rows = [book]
    if "error" in meta:
        return {}, meta
    if not isinstance(rows, list):
        return {}, {**meta, "error": "Expected an array of books"}
    books = {}
    for book in rows:
        if not isinstance(book, dict) or book.get("asset_id") not in tokens:
            return {}, {**meta, "error": "Unexpected book or asset_id"}
        state_hash = book.get("hash")
        if not (isinstance(state_hash, str) and state_hash.strip()
                and str(book.get("timestamp")).isdigit()
                and all(isinstance(book.get(side), list) for side in ("bids", "asks"))):
            return {}, {**meta, "error": "Missing book depth or state"}
        if book["asset_id"] in books:
            return {}, {**meta, "error": "Duplicate asset_id"}
        books[book["asset_id"]] = book
    return books, meta


def tokens_for(markets):
    return [market[side] for market in markets for side in SIDES]


def pair_sample(market, books, meta):
    yes, no = (books.get(market[side]) for side in SIDES)
    differences = compare(yes, no) if yes is not None and no is not None else None
    return {**meta, "yes": yes, "no": no, "differences": differences}


def poll_summary(sample):
    states = {}
    empty = False
    for side in SIDES:
        book = sample[side]
        states[side] = None if book is None else [book["timestamp"], book["hash"]]
        if book is not None and (not book["bids"] or not book["asks"]):
            empty = True
    yes, no = sample["yes"], sample["no"]
    paired_quote = yes is not None and no is not None and has_paired_quote(yes, no)
    return {**states, "empty": empty, "paired_quote": paired_quote,
            "differences": sample["differences"]}


def follow(markets, now_ns, archive, poll):
    """Share the follow-up POST across triggers. Each GET has its own clock."""
    tokens = tokens_for(markets)
    rounds = {market["condition"]: [] for market in markets}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for number in range(FOLLOW_ROUNDS):
            start = time.monotonic()
            key = f"scan-{poll}-round-{number + 1}"
            batch = pool.submit(read_books, tokens, True, now_ns, archive, f"{key}-batch")
            singles = {
                token: pool.submit(read_books, [token], False, now_ns, archive, f"{key}-single-{i}")
                for i, token in enumerate(tokens)
            }
            batch_books, batch_meta = batch.result()
            for market in markets:
                books = {}
                meta = {}
                for side in SIDES:
                    single_books, meta[side] = singles[market[side]].result()
                    books.update(single_books)
                combined = {
                    "start_ns": min(reply["start_ns"] for reply in meta.values()),
                    "end_ns": max(reply["end_ns"] for reply in meta.values()),
                    "responses": meta,
                }
                rounds[market["condition"]].append({
                    "batch": pair_sample(market, batch_books, batch_meta),
                    "single": pair_sample(market, books, combined),
                })
            if not archive.offline and number + 1 < FOLLOW_ROUNDS:
                time.sleep(max(0, start + FOLLOW_INTERVAL - time.monotonic()))
    return rounds


def capture(duration, interval, archive, *, markets=50, min_scans=1, timing=None,
            checkpoint=None, partial_polls=None, continuation=None):
    """Reconstruct every row from the listing and book replies in request order."""
    cohort = pick_markets(markets, archive)
    tokens = tokens_for(cohort)
    origin = time.monotonic_ns()

    def now_ns():
        return time.monotonic_ns() - origin

    started = timing["started_utc"] if archive.offline else utc_now()
    start_utc = utc_instant(started)
    if checkpoint:
        checkpoint(started, 0)
    yield {
        "type": "header", "started_utc": started, "markets": cohort,
        "duration_s": duration, "interval_s": interval,
        "follow_rounds": FOLLOW_ROUNDS, "follow_interval_s": FOLLOW_INTERVAL,
        **({"continuation": continuation} if continuation else {}),
    }
    poll = 0
    first_start = None
    last_reply_ns = 0
    while partial_polls is None or poll < partial_polls:
        poll += 1
        start = time.monotonic()
        books, meta = read_books(tokens, True, now_ns, archive, f"scan-{poll}")
        if meta["start_ns"] < last_reply_ns:
            raise ValueError(f"scan {poll} starts before the preceding scan finished")
        last_reply_ns = meta["end_ns"]
        if first_start is None:
            first_start = meta["start_ns"]
        samples = {
            market["condition"]: pair_sample(market, books, meta) for market in cohort
        }
        pairs = {condition: poll_summary(sample) for condition, sample in samples.items()}
        yield {"type": "poll", "poll": poll, **meta, "pairs": pairs}
        triggered = [market for market in cohort if samples[market["condition"]]["differences"]]
        if triggered:
            rounds = follow(triggered, now_ns, archive, poll)
            for market in triggered:
                condition = market["condition"]
                for row in rounds[condition]:
                    last_reply_ns = max(last_reply_ns, row["batch"]["end_ns"], row["single"]["end_ns"])
                yield {
                    "type": "exception", "poll": poll, "condition": condition,
                    "trigger": samples[condition], "rounds": rounds[condition],
                }
        if checkpoint:
            checkpoint(started, poll)
        if poll >= min_scans and meta["start_ns"] - first_start >= duration * 1_000_000_000:
            if partial_polls is not None and poll != partial_polls:
                raise ValueError("partial recording exceeds its capture parameters")
            break
        if not archive.offline:
            time.sleep(max(0, start + interval - time.monotonic()))
    if partial_polls is not None:
        # The next scan may have stopped midway through its requests.
        return
    archive.finish()
    ended = timing["ended_utc"] if archive.offline else utc_now()
    elapsed_ns = timing["elapsed_ns"] if archive.offline else now_ns()
    if utc_instant(ended) < start_utc:
        raise ValueError("recording ended before it started")
    if type(elapsed_ns) is not int or elapsed_ns < last_reply_ns:
        raise ValueError("elapsed time ends before the last recorded reply")
    yield {"type": "end", "ended_utc": ended, "elapsed_ns": elapsed_ns}
