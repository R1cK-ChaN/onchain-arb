#!/usr/bin/env python3
"""Capture public market descriptions and timestamped pairs of order-book reads."""

import argparse
import gzip
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GAMMA = "https://gamma-api.polymarket.com/markets"
BOOKS = "https://clob.polymarket.com/books"
KALSHI = "https://external-api.kalshi.com/trade-api/v2"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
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


def public_read(url, body=None, allow_missing=False):
    headers = {"User-Agent": "onchain-arb-lesson-25", "Accept-Encoding": "gzip"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, headers=headers, data=None if body is None else json.dumps(body).encode()
    )
    for attempt in range(4):
        start = now()
        retry_after = None
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                raw = response.read()
                end = now()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return {"start": start, "end": end, "data": json.loads(raw, parse_float=str)}
        except urllib.error.HTTPError as error:
            if allow_missing and error.code == 404:
                return {"start": start, "end": now(), "data": None}
            if error.code in (401, 403) and url.startswith(KALSHI):
                raise RuntimeError(f"Kalshi denied an anonymous read (HTTP {error.code}).") from error
            if error.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After")
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(retry_delay(retry_after, attempt))


def token_ids(market):
    """Read the two identifiers in the order of the outcome labels (PF-14)."""
    key = {"v1": "clobTokenIds", "v2": "positionIds"}[market["version"]]
    identifiers = market[key]
    if isinstance(identifiers, str):
        identifiers = json.loads(identifiers)
    if not isinstance(identifiers, list) or len(identifiers) != 2:
        raise ValueError(f"Expected two tokens for {market['id']}")
    if any(type(token) not in (str, int) or not str(token).strip() for token in identifiers):
        raise ValueError(f"Invalid token ID for {market['id']}")
    first, second = map(str, identifiers)
    if first == second:
        raise ValueError(f"Expected two distinct tokens for {market['id']}")
    return [first, second]


def poly_open(market):
    return market["active"] and not market["closed"] and market["acceptingOrders"]


def fetch_metadata(pairs):
    query = urllib.parse.urlencode([("id", pair["gamma_id"]) for pair in pairs])
    gamma = public_read(f"{GAMMA}?{query}")
    events, series = {}, {}
    for pair in pairs:
        ticker = pair["kalshi_ticker"]
        event_id = ticker.rsplit("-", 1)[0]
        if event_id not in events:
            events[event_id] = public_read(f"{KALSHI}/events/{event_id}", allow_missing=True)
        event = events[event_id]["data"]
        if not event:
            continue
        series_id = event["event"]["series_ticker"]
        if series_id not in series:
            series[series_id] = public_read(f"{KALSHI}/series/{series_id}")
    return {"pairs": pairs, "gamma": gamma, "events": events, "series": series}


def fetch_clarifications(metadata):
    markets = metadata["gamma"]["data"]
    filters = {
        "market_id": [market["id"] for market in markets],
        "event_id": sorted({event["id"] for market in markets for event in market.get("events", [])}),
    }
    result = {}
    for key, identifiers in filters.items():
        if not identifiers:
            continue
        rows = []
        start = now()
        while True:
            query = urllib.parse.urlencode({key: identifiers, "limit": 100, "offset": len(rows)}, doseq=True)
            page = public_read(f"https://gamma-api.polymarket.com/market-clarifications?{query}")
            rows.extend(page["data"])
            if len(page["data"]) < 100:
                break
        result[key] = {"start": start, "end": page["end"], "data": rows}
    return result


def book_requests(metadata):
    markets = {market["id"]: market for market in metadata["gamma"]["data"]}
    tokens, tickers = [], []
    for pair in metadata["pairs"]:
        ticker = pair["kalshi_ticker"]
        event = metadata["events"][ticker.rsplit("-", 1)[0]]["data"]
        active = event and any(
            row["ticker"] == ticker and row["status"] == "active" for row in event["markets"]
        )
        market = markets.get(pair["gamma_id"])
        if market and poly_open(market) and active:
            tokens.extend(token_ids(market))
            tickers.append(ticker)
        else:
            print(f"Skipping {pair['name']} (missing or no longer open on both venues).")
    body = [{"token_id": token} for token in tokens]
    return body, urllib.parse.urlencode({"tickers": tickers}, doseq=True)


def save(path, value):
    temporary = path.with_suffix(".tmp")
    with gzip.open(temporary, "wt", encoding="utf-8") as output:
        json.dump(value, output, separators=(",", ":"))
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=5, help="number of paired snapshots (1 to 60)")
    parser.add_argument("--interval", type=int, default=60, help="seconds between samples (at least 20)")
    args = parser.parse_args()
    if not (1 <= args.samples <= 60 and args.interval >= 20):
        parser.error("use 1 to 60 samples and an interval of at least 20 seconds")
    pairs = json.loads((ROOT / "pairs.json").read_text(encoding="utf-8"))
    metadata = fetch_metadata(pairs)
    directory = ROOT / "data" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    directory.mkdir(parents=True)
    save(directory / "metadata.json.gz", metadata)
    body, query = book_requests(metadata)
    print(f"Capture: {directory}", flush=True)
    if not body:
        return
    save(directory / "clarifications.json.gz", fetch_clarifications(metadata))
    for index in range(args.samples):
        if index:
            time.sleep(args.interval)
        sample = {
            "poly": public_read(BOOKS, body),
            "kalshi": public_read(f"{KALSHI}/markets/orderbooks?{query}"),
        }
        save(directory / f"sample-{index + 1:03}.json.gz", sample)
        print(f"{index + 1:2}/{args.samples}  {sample['poly']['start']} to {sample['kalshi']['end']}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        sys.exit(f"Capture stopped: {error}")
