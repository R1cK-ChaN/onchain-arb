"""Capture public Polymarket order books and revisit each broken mirror."""

import gzip
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.parse import urlencode

from evidence import compare, has_paired_quote

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
SIDES = ("yes", "no")
FOLLOW_ROUNDS = 7
FOLLOW_INTERVAL = 0.4


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def retry_delay(header, attempt):
    delay = 2**attempt
    if not header:
        return delay
    try:
        return max(delay, int(header))
    except ValueError:
        try:
            return max(delay, parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return delay


def fetch(url, payload, now_ns):
    """Return JSON and the interval of the attempt that actually supplied it."""
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        url, data=body, headers={
            "User-Agent": "lesson-script",
            "Content-Type": "application/json",
            "Accept-Encoding": "gzip",
        },
    )
    failures = []
    for attempt in range(3):
        meta = {"start_ns": now_ns()}
        if failures:
            meta["retry_errors"] = failures.copy()
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                data = response.read()
                meta["end_ns"] = now_ns()
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    data = gzip.decompress(data)
                meta["http"] = {
                    name: response.headers[name]
                    for name in ("Date", "Age", "CF-Cache-Status", "Cache-Control")
                    if name in response.headers
                }
                return json.loads(data), meta
        except urllib.error.HTTPError as error:
            message = f"HTTP {error.code}"
            retry = error.code == 429 or 500 <= error.code < 600
            delay = retry_delay(error.headers.get("Retry-After"), attempt)
            error.close()
        except (OSError, HTTPException, ValueError, EOFError) as error:
            message = str(error) or type(error).__name__
            retry = True
            delay = 2**attempt
        meta.update(end_ns=now_ns(), error=message)
        if not retry or attempt == 2:
            return None, meta
        failures.append(message)
        time.sleep(delay)


def listed_markets(page_size):
    offset = 0
    while True:
        query = urlencode({
            "active": "true", "closed": "false", "order": "volume24hr",
            "ascending": "false", "limit": page_size, "offset": offset,
        })
        listed, meta = fetch(f"{GAMMA}/markets?{query}", None, lambda: 0)
        if not isinstance(listed, list):
            raise RuntimeError(f"Market selection failed: {meta.get('error', 'expected a list')}")
        yield from listed
        if not listed or len(listed) < page_size:
            return
        offset += len(listed)


def pick_markets(count):
    markets = {}
    for market in listed_markets(min(count * 3, 100)):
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


def read_books(tokens, batch, now_ns):
    if batch:
        payload = [{"token_id": token} for token in tokens]
        rows, meta = fetch(f"{CLOB}/books", payload, now_ns)
    else:
        query = urlencode({"token_id": tokens[0]})
        book, meta = fetch(f"{CLOB}/book?{query}", None, now_ns)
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


def follow(markets, now_ns):
    """Share the follow-up POST across triggers. Each GET has its own clock."""
    tokens = tokens_for(markets)
    rounds = {market["condition"]: [] for market in markets}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for number in range(FOLLOW_ROUNDS):
            start = time.monotonic()
            batch = pool.submit(read_books, tokens, True, now_ns)
            singles = {t: pool.submit(read_books, [t], False, now_ns) for t in tokens}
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
            if number + 1 < FOLLOW_ROUNDS:
                time.sleep(max(0, start + FOLLOW_INTERVAL - time.monotonic()))
    return rounds


def capture(duration, interval, emit, markets=50):
    """Select the cohort once. Emit one poll and its investigations at a time."""
    cohort = pick_markets(markets)
    tokens = tokens_for(cohort)
    origin = time.monotonic_ns()

    def now_ns():
        return time.monotonic_ns() - origin

    emit({
        "type": "header", "started_utc": utc_now(), "markets": cohort,
        "duration_s": duration, "interval_s": interval,
        "follow_rounds": FOLLOW_ROUNDS, "follow_interval_s": FOLLOW_INTERVAL,
    })
    poll = 0
    first_start = None
    while True:
        poll += 1
        start = time.monotonic()
        books, meta = read_books(tokens, True, now_ns)
        if first_start is None:
            first_start = meta["start_ns"]
        samples = {
            market["condition"]: pair_sample(market, books, meta) for market in cohort
        }
        pairs = {condition: poll_summary(sample) for condition, sample in samples.items()}
        emit({"type": "poll", "poll": poll, **meta, "pairs": pairs})
        triggered = [market for market in cohort if samples[market["condition"]]["differences"]]
        if triggered:
            rounds = follow(triggered, now_ns)
            for market in triggered:
                condition = market["condition"]
                emit({
                    "type": "exception", "poll": poll, "condition": condition,
                    "trigger": samples[condition], "rounds": rounds[condition],
                })
        if meta["start_ns"] - first_start >= duration * 1_000_000_000:
            break
        time.sleep(max(0, start + interval - time.monotonic()))
    emit({"type": "end", "ended_utc": utc_now(), "elapsed_ns": now_ns()})
