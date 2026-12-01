"""Read public Gamma event metadata and the matching YES books (PF-14, PF-18)."""

import json
import sys
import time
from collections import deque
from decimal import Decimal, InvalidOperation

from book_evidence import Unavailable

EVENTS_URL = "https://gamma-api.polymarket.com/events"
BOOKS_URL = "https://clob.polymarket.com/books"
MICRO = 1_000_000
RATES = (0, 10_000, 50_000)
PAGE_SIZE = 100
MAX_PAGES = 15
BOOKS_PER_REQUEST = 500
PAUSE = 0.35


def now_ms():
    return time.time_ns() // 1_000_000


def to_micro(value):
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError(f"Not an exact number of millionths: {value!r}")
    numerator, denominator = number.as_integer_ratio()
    units, remainder = divmod(numerator * MICRO, denominator)
    if remainder:
        raise ValueError(f"Not an exact number of millionths: {value!r}")
    return units


def is_tradable(market):
    return (
        market.get("active") is True
        and market.get("closed") is False
        and market.get("acceptingOrders") is True
        and market.get("enableOrderBook") is True
    )


def as_list(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def is_complete(event):
    """Lesson 8: every possible winner must still have a tradable YES."""
    if event.get("negRiskAugmented") is not False:
        return False
    for market in event["markets"]:
        if market.get("closed"):
            if as_list(market.get("outcomePrices")) != ["0", "1"]:
                return False
        elif not is_tradable(market):
            return False
    return True


def fee_rate(market):
    if market.get("feesEnabled") is False:
        return 0
    schedule = market.get("feeSchedule")
    if market.get("feesEnabled") is not True or not isinstance(schedule, dict):
        return None
    exponent = schedule.get("exponent")
    if isinstance(exponent, bool) or exponent != 1:
        return None
    try:
        rate = to_micro(schedule["rate"])
    except (KeyError, ValueError, InvalidOperation):
        return None
    return rate if rate >= 0 else None


def canonical_token_id(token):
    if not isinstance(token, str) or not token.isascii() or not token.isdecimal():
        return None
    return token.lstrip("0") or "0"


def yes_token(market):
    version = market.get("version")
    if version == "v1":
        key = "clobTokenIds"
    elif version == "v2":
        key = "positionIds"
    else:
        return None
    ids = as_list(market.get(key))
    if len(ids) != 2:
        return None
    yes, no = (canonical_token_id(str(token)) for token in ids)
    if yes is None or no is None or yes == no:
        return None
    return yes


def event_spec(event, discovery_ms):
    if (event.get("active") is not True or event.get("closed") is not False
            or event.get("negRisk") is not True):
        return None
    markets = event.get("markets", [])
    group = event.get("negRiskMarketID")
    if not group or any(
        m.get("negRisk") is not True
        or m.get("negRiskMarketID") != group
        or as_list(m.get("outcomes")) != ["Yes", "No"]
        for m in markets
    ):
        return None
    tradable = [m for m in markets if is_tradable(m)]
    if not 2 <= len(tradable) <= BOOKS_PER_REQUEST:
        return None
    rates = {fee_rate(m) for m in tradable}
    tokens = [yes_token(m) for m in tradable]
    if len(rates) != 1 or not rates.issubset(RATES):
        return None
    if None in tokens or len(set(tokens)) != len(tokens):
        return None
    return {
        "id": str(event["id"]),
        "title": event["title"],
        "rate": rates.pop(),
        "complete": is_complete(event),
        "tokens": tokens,
        "discovery_ms": discovery_ms,
    }


def listed_page(offset, evidence):
    page = evidence.request_json(
        f"discovery-{offset:04d}", f"{EVENTS_URL}?active=true&closed=false&order=volume24hr"
        f"&ascending=false&limit={PAGE_SIZE}&offset={offset}", retry_failed=True,
    )
    if not isinstance(page, list):
        raise ValueError("Gamma did not return a list of events")
    return {"discovery_ms": evidence.last_read_ms, "events": page}


def discover(count, evidence, on_page=None):
    """Take the most traded eligible events in each class, sharing slots cyclically."""
    groups = {rate: deque() for rate in RATES}
    seen = set()
    quotas = [count // len(RATES) + (i < count % len(RATES)) for i in range(len(RATES))]
    for page_index in range(MAX_PAGES):
        page = listed_page(page_index * PAGE_SIZE, evidence)
        if on_page is not None:
            on_page(page)
        for event in page["events"]:
            spec = event_spec(event, page["discovery_ms"])
            if spec is not None and spec["id"] not in seen:
                groups[spec["rate"]].append(spec)
                seen.add(spec["id"])
        have_quota = all(len(group) >= quota for group, quota in zip(groups.values(), quotas))
        if have_quota or len(page["events"]) < PAGE_SIZE:
            break
        if not evidence.offline:
            time.sleep(PAUSE)
    chosen = []
    while len(chosen) < count and any(groups.values()):
        for group in groups.values():
            if group and len(chosen) < count:
                chosen.append(group.popleft())
    return chosen


def event_batches(events):
    """Keep a whole event in a single /books response."""
    batch = []
    for event in events:
        tokens = event["tokens"]
        if len(tokens) > BOOKS_PER_REQUEST:
            raise ValueError("Event exceeds the maximum book batch size")
        if len(batch) + len(tokens) > BOOKS_PER_REQUEST:
            yield batch
            batch = []
        batch.extend(tokens)
    if batch:
        yield batch


def top(levels, best_price):
    quotes = []
    for level in levels or ():
        price, size = to_micro(level["price"]), to_micro(level["size"])
        if not 0 <= price <= MICRO or size < 0:
            raise ValueError("Invalid book level")
        if size:
            quotes.append([price, size])
    return best_price(quotes, key=lambda quote: quote[0], default=None)


def has_book_hash(book):
    value = book.get("hash")
    return isinstance(value, str) and bool(value.strip())


def read_poll(events, index, evidence, attempt, timing=None):
    poll = {"type": "poll", "seq": index, "started_ms": timing["started_ms"] if timing else now_ms(), "books": {}}
    for batch_index, batch in enumerate(event_batches(events)):
        if batch_index and not evidence.offline:
            time.sleep(PAUSE)
        try:
            reply = evidence.request_json(f"poll-{index:04d}-{attempt}-batch-{batch_index:03d}",
                                          BOOKS_URL, [{"token_id": token} for token in batch])
        except Unavailable as exc:
            print(f"Poll {index} stopped at batch {batch_index + 1}: {exc}", file=sys.stderr)
            poll["error"] = str(exc)
            break
        read_ms = evidence.last_read_ms
        if not isinstance(reply, list):
            raise ValueError("CLOB did not return a list of books")
        requested = set(batch)
        for book in reply:
            token = book["asset_id"]
            if token not in requested:
                continue
            requested.remove(token)
            if not has_book_hash(book) or not book.get("timestamp"):
                continue
            poll["books"][token] = {
                "bid": top(book["bids"], max),
                "ask": top(book["asks"], min),
                "hash": book["hash"],
                "timestamp_ms": int(book["timestamp"]),
                "read_ms": read_ms,
            }
    poll["ended_ms"] = timing["ended_ms"] if timing else now_ms()
    return poll
