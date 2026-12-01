"""Record batched YES books (PF-14) and public market-channel prints (PF-193)."""

import asyncio
import base64
import gzip
import io
import json
import os
import ssl
import struct
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from pathlib import Path

from capture_evidence import FrameDecoder, StreamEvidence, validate_handshake
from http_evidence import Evidence

GAMMA = "https://gamma-api.polymarket.com/markets"
BOOKS = "https://clob.polymarket.com/books"
WS_HOST = "ws-subscriptions-clob.polymarket.com"
DAY_MS = 86_400_000
MICRO = 1_000_000


def now_ms():
    return time.time_ns() // 1_000_000


def millionths(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"Invalid decimal value: {value!r}") from error
    if not number.is_finite():
        raise ValueError(f"Expected a finite value: {value!r}")
    numerator, denominator = number.as_integer_ratio()
    result, remainder = divmod(numerator * MICRO, denominator)
    if remainder:
        raise ValueError(f"Cannot represent {value!r} in millionths")
    return result


def retry_delay(attempt, retry_after):
    try:
        delay = int(retry_after)
    except (TypeError, ValueError):
        try:
            delay = parsedate_to_datetime(retry_after).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError):
            delay = 0
    return max(2 ** (attempt + 1), delay)


def request_json(url, body=None):
    """Return the first attempt, successful attempt, receipt (ms), and decoded JSON."""
    request = urllib.request.Request(
        url, data=None if body is None else json.dumps(body).encode(),
        headers={"User-Agent": "onchain-arb-lesson-32", "Accept-Encoding": "gzip",
                 "Content-Type": "application/json"},
    )
    for attempt in range(4):
        request_ms = now_ms()
        if attempt == 0:
            start_ms = request_ms
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                raw = response.read()
                read_ms = now_ms()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return start_ms, request_ms, read_ms, json.loads(raw, parse_float=str)
        except urllib.error.HTTPError as exc:
            if attempt == 3 or (exc.code != 429 and not 500 <= exc.code <= 599):
                raise
            time.sleep(retry_delay(attempt, exc.headers.get("Retry-After", "0")))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 3:
                raise
            time.sleep(retry_delay(attempt, "0"))


def as_array(value):
    return json.loads(value) if isinstance(value, str) else value


def choose(markets, count, checked_ms):
    """Round-robin three end-date buckets, preserving the Gamma volume ranking."""
    groups = [deque(), deque(), deque()]
    seen_ids = set()
    seen_conditions = set()
    seen_tokens = set()
    for row in markets:
        if not (row.get("active") is True and row.get("closed") is False
                and row.get("acceptingOrders") is True and row.get("enableOrderBook") is True
                and as_array(row.get("outcomes")) == ["Yes", "No"]):
            continue
        id_field = {"v1": "clobTokenIds", "v2": "positionIds"}.get(row.get("version"))
        tokens = as_array(row.get(id_field))
        if not isinstance(tokens, list) or len(tokens) != 2 or not row.get("endDate"):
            continue
        bid, ask = row.get("bestBid"), row.get("bestAsk")
        if bid is None or ask is None or not 0 < millionths(bid) < millionths(ask) < MICRO:
            continue
        end = datetime.fromisoformat(row["endDate"].replace("Z", "+00:00"))
        end_ms = (end - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(milliseconds=1)
        left = end_ms - checked_ms
        token = tokens[0]
        condition = row.get("conditionId")
        if (not isinstance(token, str) or not token.strip() or left <= 0
                or not isinstance(condition, str) or not condition):
            continue
        market_id = str(row["id"])
        if market_id in seen_ids or condition in seen_conditions or token in seen_tokens:
            continue
        seen_ids.add(market_id)
        seen_conditions.add(condition)
        seen_tokens.add(token)
        group = 0 if left <= DAY_MS else 1 if left <= 30 * DAY_MS else 2
        groups[group].append({
            "id": market_id, "question": row["question"], "yes_token": token,
            "condition_id": condition, "end_ms": end_ms,
            "volume24hr": str(row["volume24hr"]),
        })
    selected = []
    while len(selected) < count and any(groups):
        for group in groups:
            if group and len(selected) < count:
                selected.append(group.popleft())
    if not selected:
        raise ValueError("No eligible YES/NO markets")
    return selected


def book_poll(by_token, fetch=None):
    start, request, read, reply = (fetch or request_json)(BOOKS, [{"token_id": t} for t in by_token])
    if not isinstance(reply, list):
        raise ValueError("Invalid batch of books")
    books = {}
    for book in reply:
        market = by_token.get(book["asset_id"])
        if market is None or book.get("market") != market["condition_id"]:
            continue
        book_hash = book.get("hash")
        if not isinstance(book_hash, str) or not book_hash.strip():
            continue
        if market["id"] in books:
            raise ValueError("Duplicate book in response")
        bids = [millionths(level["price"]) for level in book["bids"] if millionths(level["size"]) > 0]
        asks = [millionths(level["price"]) for level in book["asks"] if millionths(level["size"]) > 0]
        if not book.get("timestamp"):
            continue
        bid, ask = max(bids, default=None), min(asks, default=None)
        # Replay needs the update time even when these prices cannot open orders.
        snapshot = {"book_ms": int(book["timestamp"]), "hash": book_hash, "bid": None, "ask": None}
        books[market["id"]] = snapshot
        if any(price is not None and not 0 <= price <= MICRO for price in (bid, ask)):
            continue
        if bid is not None and ask is not None and bid < ask:
            min_size = millionths(book["min_order_size"])
            if min_size <= 0:
                continue
            snapshot["min_size"] = min_size
        snapshot.update(bid=bid, ask=ask)
    return {"type": "poll", "start_ms": start, "request_ms": request, "read_ms": read, "books": books}


# RFC 6455 text frames over TLS. The standard library has no WebSocket client.
async def upgrade_stream():
    reader, writer = await asyncio.open_connection(WS_HOST, 443, ssl=ssl.create_default_context())
    nonce = base64.b64encode(os.urandom(16)).decode()
    try:
        writer.write((
            f"GET /ws/market HTTP/1.1\r\nHost: {WS_HOST}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode())
        await writer.drain()
        return reader, writer, nonce, await reader.readuntil(b"\r\n\r\n")
    except BaseException:
        writer.close()
        raise


async def open_stream(evidence=None):
    for attempt in range(4):
        start = now_ms()
        retry_after = None
        try:
            reader, writer, nonce, response = await asyncio.wait_for(upgrade_stream(), timeout=20)
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError) as error:
            if evidence is not None:
                evidence.handshake(attempt + 1, start, now_ms(), error=error)
            if attempt == 3:
                raise
        else:
            try:
                if evidence is not None:
                    evidence.handshake(attempt + 1, start, now_ms(), nonce, response)
                validate_handshake(WS_HOST, nonce, response)
            except urllib.error.HTTPError as error:
                writer.close()
                if attempt == 3 or (error.code != 429 and not 500 <= error.code <= 599):
                    raise
                retry_after = error.headers.get("Retry-After")
            except BaseException:
                writer.close()
                raise
            else:
                return reader, writer
        await asyncio.sleep(retry_delay(attempt, retry_after))


async def send_frame(writer, opcode, payload):
    mask = os.urandom(4)
    size = len(payload)
    length = bytes([128 | size]) if size < 126 else b"\xfe" + struct.pack("!H", size)
    masked = bytes(value ^ mask[i % 4] for i, value in enumerate(payload))
    writer.write(bytes([128 | opcode]) + length + mask + masked)
    await writer.drain()


async def messages(reader, writer, evidence=None):
    decoder = FrameDecoder()
    while True:
        header = await reader.readexactly(2)
        size = header[1] & 127
        if size >= 126:
            extended = await reader.readexactly(2 if size == 126 else 8)
            size = int.from_bytes(extended, "big")
            header += extended
        decoder.check_size(size)
        frame = header + await reader.readexactly(size)
        if evidence is not None:
            evidence.frame(frame, now_ms())
        opcode, body = decoder.feed(frame)
        if opcode == 9:
            if evidence is not None:
                evidence.sent(10, body, now_ms())
            await send_frame(writer, 10, body)
        elif opcode == 1:
            yield body


def trade_row(event, market, read_ms):
    if event.get("market") != market["condition_id"] or event.get("side") not in ("BUY", "SELL"):
        raise ValueError("Invalid market or side on trade")
    price, size = millionths(event["price"]), millionths(event["size"])
    if not 0 <= price <= MICRO or size <= 0:
        raise ValueError("Invalid trade price or size")
    return {
        "type": "trade", "market": market["id"], "timestamp_ms": int(event["timestamp"]),
        "read_ms": read_ms, "side": event["side"], "price": price, "size": size,
        "tx_hash": event.get("transaction_hash"),
    }


def decode_message(message, by_token, acknowledged, read_ms):
    if message == b"PONG":
        return
    events = json.loads(message, parse_float=str)
    for event in events if isinstance(events, list) else [events]:
        token = event.get("asset_id")
        if token not in by_token:
            continue
        if (event.get("event_type") == "book"
                and event.get("market") == by_token[token]["condition_id"]):
            acknowledged.add(token)
        elif event.get("event_type") == "last_trade_price":
            yield trade_row(event, by_token[token], read_ms)


def numbered_poll(http, by_token, number):
    def fetch(url, body):
        return http.request_json(url, body, sample=f"poll-{number:03d}")
    return book_poll(by_token, fetch)


async def collect(out, selected, interval, samples, evidence=None, http=None):
    def save(row):
        print(json.dumps(row, separators=(",", ":")), file=out, flush=True)

    by_token = {row["yes_token"]: row for row in selected}
    acknowledged = set()
    ready = asyncio.Event()
    last_read = 0
    reader, writer = await (open_stream(evidence) if evidence else open_stream())

    async def listen():
        nonlocal last_read
        async for message in messages(reader, writer, evidence):
            last_read = now_ms() if evidence is None else evidence.frame_ms
            for row in decode_message(message, by_token, acknowledged, last_read):
                save(row)
            if len(acknowledged) == len(by_token):
                ready.set()

    async def send(opcode, payload):
        if evidence is not None:
            evidence.sent(opcode, payload, now_ms())
        await send_frame(writer, opcode, payload)

    async def heartbeat():
        while True:
            await asyncio.sleep(8)
            if last_read and now_ms() - last_read > 25_000:
                raise TimeoutError("No public market messages or heartbeat replies for 25 seconds")
            await send(1, b"PING")

    async def polls():
        await asyncio.wait_for(ready.wait(), timeout=30)
        start = now_ms()
        if evidence is not None:
            evidence.event("start", start)
        next_poll = time.monotonic()
        for seq in range(samples):
            await asyncio.sleep(max(0, next_poll - time.monotonic()))
            if http is None:
                poll = await asyncio.to_thread(book_poll, by_token)
            else:
                poll = await asyncio.to_thread(numbered_poll, http, by_token, seq + 1)
            if evidence is not None:
                evidence.event("poll", seq + 1)
            save(poll)
            if seq % 10 == 0 or seq == samples - 1:
                print(f"Poll {seq + 1}/{samples}: recorded {len(poll['books'])} books", file=sys.stderr)
            # If a read had to back off, do not rapidly replay missed polls.
            next_poll = max(next_poll + interval, time.monotonic() + 1)
        # Wait for a stream message after the final book, then end coverage at that book.
        while last_read <= poll["read_ms"]:
            await asyncio.sleep(0.1)
        return {"type": "end", "start_ms": start, "end_ms": poll["read_ms"]}

    try:
        await send(1, json.dumps({"type": "market", "assets_ids": list(by_token)}).encode())
        poll_task = asyncio.create_task(polls())
        tasks = [asyncio.create_task(listen()), asyncio.create_task(heartbeat()), poll_task]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
            if poll_task not in done:
                raise ConnectionError("Market stream ended before the last poll")
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        save(poll_task.result())
        if evidence is not None:
            evidence.event("end", poll_task.result()["end_ms"])
    finally:
        # Continuous data can still be in flight when the completed window closes.
        with suppress(ConnectionError, ssl.SSLError):
            await send(8, struct.pack("!H", 1000))
        writer.close()
        with suppress(ConnectionError, ssl.SSLError):
            await writer.wait_closed()


DISCOVERY = f"{GAMMA}?active=true&closed=false&order=volume24hr&ascending=false&limit=500"


def recording_header(http, name, markets, samples, interval):
    _, _, checked, reply = http.request_json(DISCOVERY)
    selected = choose(reply, markets, checked)
    if len(selected) != markets:
        raise ValueError(f"Requested {markets} markets, selected {len(selected)}")
    header = {"type": "header", "version": 1, "discovery_ms": checked,
              "interval_ms": interval * 1000, "samples": samples, "markets": selected,
              "discovery_url": DISCOVERY, "discovery_file": name + ".markets.json.gz"}
    return header, reply


def write_discovery(path, header, reply, *, exclusive=False):
    fields = ("id", "question", "active", "closed", "acceptingOrders", "enableOrderBook",
              "outcomes", "version", "clobTokenIds", "positionIds", "conditionId", "endDate",
              "orderMinSize", "bestBid", "bestAsk", "volume24hr")
    with path.open("xb" if exclusive else "wb") as output:
        with gzip.GzipFile(filename=header["discovery_file"], fileobj=output, mode="wb",
                           mtime=header["discovery_ms"] // 1000) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8") as cache:
                json.dump([{k: m[k] for k in fields if k in m} for m in reply], cache,
                          separators=(",", ":"))


def record(path, markets=36, samples=61, interval=30):
    if not 1 <= markets <= 100 or samples < 2 or interval < 2:
        raise ValueError("Use 1–100 markets, at least 2 samples, and an interval of at least 2 seconds")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    directory = path.with_name(path.name + ".raw")
    if path.exists():
        raise FileExistsError(path)
    directory.mkdir()
    settings = dict(name=path.name, markets=markets, samples=samples, interval=interval)
    (directory / "settings.json").write_text(json.dumps(settings) + "\n", encoding="utf-8")
    http = Evidence(directory / "http")
    header, reply = recording_header(http, **settings)
    with path.open("x", encoding="utf-8") as out:
        write_discovery(path.with_name(header["discovery_file"]), header, reply, exclusive=True)
        print(json.dumps(header, separators=(",", ":")), file=out, flush=True)
        with StreamEvidence(directory) as evidence:
            asyncio.run(collect(out, header["markets"], interval, samples, evidence, http))
            evidence.event("complete", now_ms())
