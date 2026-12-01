#!/usr/bin/env python3
"""Capture public market descriptions and timestamped pairs of order-book reads."""

import argparse
import gzip
import json
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from evidence import Evidence, json_bytes, write_atomic

ROOT = Path(__file__).resolve().parent
GAMMA = "https://gamma-api.polymarket.com/markets"
BOOKS = "https://clob.polymarket.com/books"
KALSHI = "https://external-api.kalshi.com/trade-api/v2"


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


def fetch_metadata(pairs, read):
    query = urllib.parse.urlencode([("id", pair["gamma_id"]) for pair in pairs])
    gamma = read(f"{GAMMA}?{query}")
    requested = [pair["gamma_id"] for pair in pairs]
    found = {row["id"] for row in gamma["data"]}
    missing = [identifier for identifier in requested if identifier not in found]
    if missing:
        query = urllib.parse.urlencode({"id": missing, "closed": "true"}, doseq=True)
        archived = read(f"{GAMMA}?{query}")
        gamma = {"start": gamma["start"], "end": archived["end"], "data": gamma["data"] + archived["data"]}
    ids = [row["id"] for row in gamma["data"]]
    if len(ids) != len(set(ids)) or set(ids).difference(requested):
        raise ValueError("Gamma returned an unexpected or repeated market ID")
    events, series = {}, {}
    for pair in pairs:
        ticker = pair["kalshi_ticker"]
        event_id = ticker.rsplit("-", 1)[0]
        if event_id not in events:
            events[event_id] = read(f"{KALSHI}/events/{event_id}", allow_missing=True)
        event = events[event_id]["data"]
        if not event:
            continue
        series_id = event["event"]["series_ticker"]
        if series_id not in series:
            series[series_id] = read(f"{KALSHI}/series/{series_id}")
    return {"pairs": pairs, "gamma": gamma, "events": events, "series": series}


def fetch_clarifications(metadata, read):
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
        start = None
        while True:
            query = urllib.parse.urlencode({key: identifiers, "limit": 100, "offset": len(rows)}, doseq=True)
            page = read(f"https://gamma-api.polymarket.com/market-clarifications?{query}")
            if start is None:
                start = page["start"]
            rows.extend(page["data"])
            if len(page["data"]) < 100:
                break
        result[key] = {"start": start, "end": page["end"], "data": rows}
    return result


def book_requests(metadata, quiet=False):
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
        elif not quiet:
            print(f"Skipping {pair['name']} (missing or no longer open on both venues).")
    body = [{"token_id": token} for token in tokens]
    return body, urllib.parse.urlencode({"tickers": tickers}, doseq=True)


def save(path, value):
    write_atomic(path, gzip.compress(json_bytes(value), mtime=0))


def run_capture(directory, *, offline=False, samples=None, interval=None, quiet=False, output_directory=None):
    manifest_path = directory / "run.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_bytes())
        for key, requested in (("samples", samples), ("interval", interval)):
            if requested is not None and requested != manifest[key]:
                raise ValueError(f"Saved {key} is {manifest[key]}, requested {requested}. Use a new directory.")
    elif offline:
        raise ValueError(f"No raw capture manifest at {manifest_path}")
    else:
        directory.mkdir(parents=True, exist_ok=True)
        if any(directory.iterdir()):
            raise ValueError(f"Capture directory {directory} already contains other files")
        manifest = {"pairs": json.loads((ROOT / "pairs.json").read_bytes()),
                    "samples": 5 if samples is None else samples,
                    "interval": 60 if interval is None else interval}
        write_atomic(manifest_path, json_bytes(manifest))

    output = output_directory if output_directory is not None else directory
    output.mkdir(parents=True, exist_ok=True)
    read = Evidence(directory, offline).read
    metadata = fetch_metadata(manifest["pairs"], read)
    save(output / "metadata.json.gz", metadata)
    save(output / "clarifications.json.gz", fetch_clarifications(metadata, read))
    body, query = book_requests(metadata, quiet=quiet)
    if not quiet:
        print(f"Capture: {directory.name}", flush=True)
    if not body:
        return

    previous_end = None
    for index in range(1, manifest["samples"] + 1):
        if previous_end and not offline:
            earliest = datetime.fromisoformat(previous_end.replace("Z", "+00:00")).timestamp() + manifest["interval"]
            wait = earliest - time.time()
            if wait > 0:
                time.sleep(wait)
        slot = f"sample-{index:03}"
        sample = {
            "poly": read(BOOKS, body, slot=slot),
            "kalshi": read(f"{KALSHI}/markets/orderbooks?{query}", slot=slot),
        }
        save(output / f"{slot}.json.gz", sample)
        previous_end = sample["kalshi"]["end"]
        if not quiet:
            print(f"{index:2}/{manifest['samples']}  {sample['poly']['start']} to {previous_end}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, help="number of paired snapshots (1 to 60, default 5)")
    parser.add_argument("--interval", type=int, help="seconds between samples (at least 20, default 60)")
    parser.add_argument("--directory", type=Path, help="capture directory under this lesson's data/ (resumable)")
    parser.add_argument("--offline", action="store_true", help="rebuild from the saved request records only")
    parser.add_argument("--output-directory", type=Path,
                        help="write the rebuilt .json.gz files separately under data/ (offline only)")
    args = parser.parse_args()
    if ((args.samples is not None and not 1 <= args.samples <= 60)
            or (args.interval is not None and args.interval < 20)):
        parser.error("use 1 to 60 samples and an interval of at least 20 seconds")
    directory = args.directory
    if directory is None:
        if args.offline:
            runs = sorted((ROOT / "data").glob("*/run.json"))
            if not runs:
                parser.error("no raw capture found under data/")
            directory = runs[-1].parent
        else:
            directory = ROOT / "data" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if directory.resolve().parent != (ROOT / "data").resolve():
        parser.error("--directory must name a capture directly under this lesson's data/")
    if args.output_directory and (not args.offline or
                                 (ROOT / "data").resolve() not in args.output_directory.resolve().parents):
        parser.error("--output-directory requires --offline and a destination under this lesson's data/")
    run_capture(directory, offline=args.offline, samples=args.samples, interval=args.interval,
                output_directory=args.output_directory)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as error:
        sys.exit(f"Capture stopped: {error}")
