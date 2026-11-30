"""Match strict trade-throughs to resting YES limits and mark them per share."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timezone


MICRO = 1_000_000
CENT = MICRO // 100
DAY_MS = 86_400_000
SPREAD_BANDS = ("width <=0.1c", "width (0.1,1]c", "width >1c")
END_BANDS = ("end <=1d", "end (1,30]d", "end >30d")


def groups_for(width, time_left):
    width_index = bisect_left((CENT // 10, CENT), width)
    end_index = bisect_left((DAY_MS, 30 * DAY_MS), time_left)
    return "all", SPREAD_BANDS[width_index], END_BANDS[end_index]


@dataclass(frozen=True)
class Mark:
    read_ms: int
    midpoint2: int
    drift2: int
    net2: int


@dataclass
class Fill:
    market: str
    side: str
    placed_ms: int
    filled_ms: int
    received_ms: int
    limit: int
    order_size: int
    trade_price: int
    trade_size: int
    tx_hash: str
    midpoint2: int
    spread2: int
    marks: dict = field(default_factory=dict)


@dataclass
class Group:
    orders: int = 0
    fills: list = field(default_factory=list)


@dataclass
class Analysis:
    horizons: tuple
    groups: dict
    started_ms: int
    ended_ms: int
    markets: dict
    polls: int
    trades: int

    @property
    def fills(self):
        return self.groups["all"].fills


def integer(row, key, minimum=0):
    value = row[key]
    if type(value) is not int or value < minimum:
        raise ValueError(f"{key} must be an integer >= {minimum}")
    return value


def usable_books(poll, markets, latest_book_ms, interval):
    """Keep a market's newest seen update time even across gaps and stale polls."""
    books = {}
    read = poll["read_ms"]
    timely = read - poll["start_ms"] <= interval
    for key, book in poll["books"].items():
        if (key not in markets or not book or not isinstance(book.get("hash"), str)
                or not book["hash"].strip()):
            continue
        updated = integer(book, "book_ms")
        if not latest_book_ms.get(key, 0) <= updated <= read:
            continue
        latest_book_ms[key] = updated
        if timely and book["bid"] is not None and book["ask"] is not None:
            if integer(book, "bid") < integer(book, "ask") <= MICRO:
                books[key] = book
    return books


def read_rows(rows):
    rows = iter(rows)
    header = next(rows, {})
    if header.get("type") != "header" or header.get("version") != 1:
        raise ValueError("expected a version 1 recording header")
    interval = integer(header, "interval_ms", 1)
    markets = {}
    for market in header["markets"]:
        key = market["id"]
        if key in markets:
            raise ValueError(f"duplicate market id {key}")
        integer(market, "end_ms", 1)
        if "min_size" in market:
            integer(market, "min_size", 1)
        markets[key] = market
    if not markets:
        raise ValueError("recording has no markets")
    polls = []
    latest_book_ms = {}
    trades = {key: [] for key in markets}
    end = None
    for row in rows:
        if end is not None:
            raise ValueError("unexpected row after recording end")
        kind = row["type"]
        if kind == "poll":
            start, read = integer(row, "start_ms"), integer(row, "read_ms")
            request = integer(row, "request_ms") if "request_ms" in row else start
            if not start <= request <= read or (polls and start < polls[-1]["read_ms"]):
                raise ValueError("book requests overlap or run backwards")
            books = usable_books(row, markets, latest_book_ms, interval)
            polls.append({**row, "request_ms": request, "books": books})
        elif kind == "trade":
            if row["market"] not in markets or row["side"] not in ("BUY", "SELL"):
                raise ValueError("unknown market or taker side in trade")
            integer(row, "timestamp_ms")
            integer(row, "read_ms")
            integer(row, "size", 1)
            if integer(row, "price") > MICRO:
                raise ValueError("trade price exceeds one dollar")
            trades[row["market"]].append(row)
        elif kind == "end":
            if integer(row, "end_ms") <= integer(row, "start_ms"):
                raise ValueError("empty trade coverage interval")
            end = row
        else:
            raise ValueError(f"unexpected recording row type {kind}")
    if not polls or end is None:
        raise ValueError("recording requires book polls and a trade coverage end")
    if "samples" in header and len(polls) != integer(header, "samples", 1):
        raise ValueError("book poll count differs from the recording header")
    for prints in trades.values():
        prints.sort(key=lambda row: (row["timestamp_ms"], row["read_ms"]))
    return interval, markets, polls, trades, end


def mark_fill(fill, horizons, polls, starts, interval, market_end, stream_end):
    sign = 1 if fill.side == "bid" else -1
    for horizon in horizons:
        target = fill.filled_ms + 1000 * horizon
        i = bisect_left(starts, max(target, fill.received_ms))
        if i == len(polls):
            continue
        poll = polls[i]
        read = poll["read_ms"]
        if read >= market_end or read > stream_end or 2 * (read - target) > 3 * interval:
            continue
        book = poll["books"].get(fill.market)
        if book is not None:
            mid2 = book["bid"] + book["ask"]
            drift2 = sign * (mid2 - fill.midpoint2)
            fill.marks[horizon] = Mark(read, mid2, drift2, fill.spread2 + drift2)


def window_fills(key, book, min_size, placed, expires, prints, print_times):
    """One live limit per side. An exact duplicate has no second order to fill."""
    used = set()
    for i in range(bisect_right(print_times, placed), bisect_left(print_times, expires)):
        trade = prints[i]
        if not placed < trade["read_ms"] < expires or trade["size"] < min_size:
            continue
        if trade["side"] == "SELL" and trade["price"] < book["bid"]:
            side = "bid"
        elif trade["side"] == "BUY" and trade["price"] > book["ask"]:
            side = "ask"
        else:
            continue
        if side in used:
            continue
        yield Fill(
            market=key, side=side, placed_ms=placed,
            filled_ms=trade["timestamp_ms"], received_ms=trade["read_ms"],
            limit=book[side], order_size=min_size, trade_price=trade["price"], trade_size=trade["size"],
            tx_hash=trade["tx_hash"], midpoint2=book["bid"] + book["ask"],
            spread2=book["ask"] - book["bid"],
        )
        used.add(side)
        if len(used) == 2:
            break


def analyze(rows, horizons=(30, 60, 180)):
    """Replay a complete sequence of decoded JSONL rows. Horizons are seconds."""
    horizons = tuple(horizons)
    if not horizons or any(type(h) is not int or h <= 0 for h in horizons):
        raise ValueError("horizons must be positive integer seconds")
    if len(set(horizons)) != len(horizons):
        raise ValueError("duplicate horizons")
    interval, markets, polls, trades, coverage = read_rows(rows)
    starts = [poll["request_ms"] for poll in polls]
    print_times = {key: [t["timestamp_ms"] for t in prints] for key, prints in trades.items()}
    groups = {name: Group() for name in ("all", *SPREAD_BANDS, *END_BANDS)}
    for poll, next_poll in zip(polls, polls[1:]):
        placed = poll["read_ms"]
        for key, market in markets.items():
            end_ms = market["end_ms"]
            expires = min(placed + interval, next_poll["start_ms"], end_ms)
            if placed < coverage["start_ms"] or not placed < expires <= coverage["end_ms"]:
                continue
            book = poll["books"].get(key)
            if book is None:
                continue
            # Older recordings supply the modeled order size in the header.
            min_size = integer(book if "min_size" in book else market, "min_size", 1)
            names = groups_for(book["ask"] - book["bid"], end_ms - placed)
            for name in names:
                groups[name].orders += 2
            for fill in window_fills(key, book, min_size, placed, expires, trades[key], print_times[key]):
                mark_fill(fill, horizons, polls, starts, interval, end_ms, coverage["end_ms"])
                for name in names:
                    groups[name].fills.append(fill)
    return Analysis(horizons, groups, coverage["start_ms"], coverage["end_ms"],
                    markets, len(polls), sum(map(len, trades.values())))


def utc(ms):
    seconds, millis = divmod(ms, 1000)
    whole = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{whole}.{millis:03d}Z"


def cents(total2, n=1):
    """Amounts are in half-millionths of a dollar. Round only the display."""
    return f"{total2 / (2 * CENT * n):.5f}" if n else "-"


def format_report(result, *, show_fills=False):
    lines = [
        f"Trade stream coverage {utc(result.started_ms)} to {utc(result.ended_ms)}",
        f"{len(result.markets)} markets, {result.polls} book polls, "
        f"{result.trades} YES trade messages in the file (including warm-up and shutdown)",
        "Mean cents per YES share. Each horizon uses the same marked fills for all three means.",
        "group | orders | fills | spread (all fills) | horizon s | marked | missing | spread | drift | net",
    ]
    for name, group in result.groups.items():
        count = len(group.fills)
        spread = cents(sum(fill.spread2 for fill in group.fills), count)
        for horizon in result.horizons:
            marked = [fill for fill in group.fills if horizon in fill.marks]
            n = len(marked)
            values = (
                name, group.orders, count, spread, horizon, n, count - n,
                cents(sum(fill.spread2 for fill in marked), n),
                cents(sum(fill.marks[horizon].drift2 for fill in marked), n),
                cents(sum(fill.marks[horizon].net2 for fill in marked), n),
            )
            lines.append(" | ".join(map(str, values)))
    if show_fills:
        lines.extend(("", "Per-fill audit (UTC, cents per YES share)",
                      "market | side | placed | ms to scheduled end | print | received | tx hash"
                      " | order microshares | print microshares"
                      " | limit | print price | opening mid | spread | horizon s | mark read"
                      " | future mid | drift | net"))
        for fill in result.fills:
            time_left = result.markets[fill.market]["end_ms"] - fill.placed_ms
            base = (fill.market, fill.side, utc(fill.placed_ms), time_left, utc(fill.filled_ms),
                    utc(fill.received_ms), fill.tx_hash, fill.order_size, fill.trade_size,
                    cents(2 * fill.limit), cents(2 * fill.trade_price), cents(fill.midpoint2),
                    cents(fill.spread2))
            for horizon in result.horizons:
                mark = fill.marks.get(horizon)
                values = (utc(mark.read_ms), cents(mark.midpoint2),
                          cents(mark.drift2), cents(mark.net2)) if mark else ("-",) * 4
                lines.append(" | ".join(map(str, (*base, horizon, *values))))
    return "\n".join(lines)
