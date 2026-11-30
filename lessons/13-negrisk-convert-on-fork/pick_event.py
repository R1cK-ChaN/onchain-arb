#!/usr/bin/env python3
"""Choose a live Gamma event and pin a Polygon block for the local fork."""

import argparse
import gzip
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

GAMMA = "https://gamma-api.polymarket.com/events"
PAGE = f"{GAMMA}?active=true&closed=false&order=volume24hr&ascending=false&limit=50"
RPC = "https://polygon-bor-rpc.publicnode.com"
CANDIDATES = Path(__file__).resolve().parent / "data" / "candidates.json"


def fetch(url, payload=None):
    request = urllib.request.Request(
        url,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={
            "Accept-Encoding": "gzip",
            "Content-Type": "application/json",
            "User-Agent": "lesson-script",
        },
    )
    for attempt in range(4):
        delay = 5 * 2**attempt
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except urllib.error.HTTPError as error:
            if attempt == 3 or (error.code != 429 and error.code < 500):
                raise
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdecimal():
                delay = max(delay, int(retry_after))
            elif retry_after:
                try:
                    remaining = parsedate_to_datetime(retry_after).timestamp() - time.time()
                except (ValueError, TypeError, OverflowError):
                    pass  # Keep the backoff when the date is invalid.
                else:
                    delay = max(delay, remaining)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 3:
                raise
        time.sleep(delay)


def eligible(event, replay=False):
    """Keep small, non-augmented CTF events. Check live flags only for discovery."""
    markets = event.get("markets") or []
    if not (
        event.get("negRisk") and event.get("negRiskAugmented") is False and 3 <= len(markets) <= 8
    ):
        return False
    if not all(m.get("version") == "v1" and m.get("negRisk") for m in markets):
        return False
    if replay:
        return True
    return event.get("active") and event.get("closed") is False and all(
        m.get("active") and m.get("closed") is False
        and m.get("acceptingOrders") and m.get("enableOrderBook") for m in markets
    )


def bytes32(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        raise ValueError(f"Expected a 32-byte ID, got {value!r}")
    return value.lower()


def describe_event(event):
    market_id = bytes32(event["negRiskMarketID"])
    questions = []
    for market in event["markets"]:
        if bytes32(market["negRiskMarketID"]) != market_id:
            raise ValueError("A question belongs to another negative-risk market")
        if json.loads(market["outcomes"]) != ["Yes", "No"]:
            raise ValueError("Expected the CTF outcomes in Yes, No order")
        token_ids = json.loads(market["clobTokenIds"])
        if not isinstance(token_ids, list) or len(token_ids) != 2:
            raise ValueError("Expected a two-element array of CTF token IDs")
        yes, no = token_ids
        if not all(isinstance(t, str) and t.isdecimal() and 0 < int(t) < 2**256 for t in (yes, no)):
            raise ValueError("Expected decimal uint256 CTF token IDs")
        questions.append(
            {
                "marketId": str(market["id"]),
                "question": market["question"],
                "questionId": bytes32(market["questionID"]),
                "conditionId": bytes32(market["conditionId"]),
                "yesToken": yes,
                "noToken": no,
            }
        )
    questions.sort(key=lambda q: q["questionId"])
    base = int(market_id, 16)
    if base & 0xff or any(int(q["questionId"], 16) != base + i for i, q in enumerate(questions)):
        raise ValueError("Question IDs must cover consecutive adapter indices starting at zero")
    return {
        "eventId": str(event["id"]),
        "slug": event["slug"],
        "title": event["title"],
        "version": "v1",
        "marketId": market_id,
        "questionCount": len(questions),
        "questions": questions,
    }


def pinned_block(number):
    # JSON-RPC methods read chain metadata. The fork checks the contract state.
    tag = "finalized" if number is None else hex(number)
    methods = [("eth_chainId", []), ("eth_getBlockByNumber", [tag, False])]
    batch = [
        {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        for i, (method, params) in enumerate(methods)
    ]
    replies = fetch(os.environ.get("RPC_URL", RPC), batch)
    by_id = {item["id"]: item for item in replies}
    if len(replies) != len(batch) or by_id.keys() != {request["id"] for request in batch}:
        raise ValueError("Expected one JSON-RPC batch reply per request ID")
    for i, (method, _) in enumerate(methods):
        if "error" in by_id[i] or by_id[i].get("result") is None:
            raise ValueError(f"{method} failed for {tag}: {by_id[i].get('error')}")
    if int(by_id[0]["result"], 16) != 137:
        raise ValueError("Expected Polygon PoS chain ID 137")
    header = by_id[1]["result"]
    height = int(header["number"], 16)
    if number is not None and height != number:
        raise ValueError(f"RPC returned block {height} for requested block {number}")
    timestamp = datetime.fromtimestamp(int(header["timestamp"], 16), timezone.utc)
    return {"block": height, "blockHash": bytes32(header["hash"]), "blockUtc": timestamp.isoformat()}


def acquire(event_id, number):
    url = PAGE if event_id is None else f"{GAMMA}/{event_id}"
    data = fetch(url)
    observed = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if event_id is None:
        for event in data:
            if eligible(event):
                try:
                    candidate = describe_event(event)
                except (KeyError, TypeError, ValueError):
                    continue  # A later event on this page may have complete IDs.
                break
        else:
            raise ValueError("No complete live, small, non-augmented v1 event on this Gamma page")
    else:
        if str(data.get("id")) != str(event_id) or not eligible(data, replay=True):
            raise ValueError(f"Gamma event {event_id} does not match the requested CTF event")
        candidate = describe_event(data)
    return {
        **candidate, **pinned_block(number),
        "gammaUrl": url, "gammaReadUtc": observed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="replace the cached sample with a fresh one")
    parser.add_argument("--event-id", type=int, help="replay this Gamma event together with --block")
    parser.add_argument("--block", type=int, help="the Polygon block for --event-id")
    args = parser.parse_args()
    if (args.event_id is None) != (args.block is None):
        parser.error("--event-id and --block must be used together")
    if args.block is not None and (args.block <= 0 or args.event_id <= 0):
        parser.error("--block and --event-id must be positive integers")

    data = {}
    if CANDIDATES.exists() and not args.refresh:
        data = json.loads(CANDIDATES.read_text())
    matches = args.block is None or (
        data.get("block") == args.block and data.get("eventId") == str(args.event_id)
    )
    if data and matches:
        print(f"Using cached {CANDIDATES.name}")
    else:
        data = acquire(args.event_id, args.block)
        CANDIDATES.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=CANDIDATES.parent, delete=False) as output:
            json.dump(data, output, indent=2)
            output.write("\n")
        os.replace(output.name, CANDIDATES)
    print(f"{data['title']} (Gamma {data['eventId']}), {data['questionCount']} questions, block {data['block']}")


if __name__ == "__main__":
    main()
