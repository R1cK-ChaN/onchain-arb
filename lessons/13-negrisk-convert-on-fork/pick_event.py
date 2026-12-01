#!/usr/bin/env python3
"""Choose a live Gamma event and pin a Polygon block for the local fork."""

import argparse
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from evidence import Evidence

GAMMA = "https://gamma-api.polymarket.com/events"
PAGE = f"{GAMMA}?active=true&closed=false&order=volume24hr&ascending=false&limit=50"
RPC = "https://polygon-bor-rpc.publicnode.com"
DATA = Path(__file__).resolve().parent / "data"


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


def pinned_block(number, evidence, rpc_url=RPC):
    # JSON-RPC methods read chain metadata. The fork checks the contract state.
    tag = "finalized" if number is None else hex(number)
    methods = [("eth_chainId", []), ("eth_getBlockByNumber", [tag, False])]
    batch = [
        {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        for i, (method, params) in enumerate(methods)
    ]
    replies, _ = evidence.request(rpc_url, batch)
    if not isinstance(replies, list) or not all(
        isinstance(item, dict) and item.get("jsonrpc") == "2.0" and type(item.get("id")) is int
        for item in replies
    ):
        raise ValueError("Expected a JSON-RPC 2.0 batch with integer response IDs")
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


def acquire(event_id, number, evidence, rpc_url=RPC):
    url = PAGE if event_id is None else f"{GAMMA}/{event_id}"
    data, observed = evidence.request(url)
    if event_id is None:
        if not isinstance(data, list):
            raise ValueError("Expected a Gamma events page")
        candidate = {"eventId": None}
        for rank, event in enumerate(data, 1):
            if eligible(event):
                try:
                    candidate = describe_event(event)
                except (KeyError, TypeError, ValueError):
                    continue  # A later event on this page may have complete IDs.
                candidate["pageRank"] = rank
                break
        candidate["eventsOnPage"] = len(data)
    else:
        if str(data.get("id")) != str(event_id) or not eligible(data, replay=True):
            raise ValueError(f"Gamma event {event_id} does not match the requested CTF event")
        candidate = describe_event(data)
    return {
        **candidate, **pinned_block(number, evidence, rpc_url),
        "gammaUrl": url, "gammaReadUtc": observed,
    }


def request_directory(data_dir, event_id, number, refresh, offline):
    scope = "discovery" if event_id is None else f"event-{event_id}-block-{number}"
    directory = data_dir / "requests" / scope
    # A refresh gets its own directory. Resume the latest run, including a
    # partially recorded run, without asking Gamma for a different page.
    generations = sorted(directory.glob("sample-*"))
    if not refresh and generations:
        return generations[-1]
    if offline:
        raise FileNotFoundError(f"No saved selector requests in {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return Path(tempfile.mkdtemp(prefix=f"sample-{stamp}-", dir=directory))


def recorded_rpc(directory):
    hosts = set()
    for path in directory.glob("*/*/request.json"):
        record = json.loads(path.read_bytes())
        if record["request"]["method"] == "POST" and any(attempt["accepted"] for attempt in record["attempts"]):
            hosts.add(record["request"]["host"])
    if not hosts:
        raise FileNotFoundError(f"No recorded Polygon RPC response in {directory}")
    if len(hosts) != 1:
        raise ValueError("Multiple recorded Polygon providers. Select one with --rpc-url.")
    return "https://" + hosts.pop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true", help="start a new sample and keep the earlier replies")
    mode.add_argument("--offline", action="store_true", help="rebuild the selection using only recorded replies")
    parser.add_argument("--data-dir", type=Path, default=DATA, help="directory for this sample and its evidence")
    parser.add_argument("--rpc-url", help="public Polygon RPC origin (offline default: the recorded provider)")
    parser.add_argument("--output", type=Path, help="write the candidate JSON here (default: DATA_DIR/candidates.json)")
    parser.add_argument("--event-id", type=int, help="look up this Gamma event together with --block")
    parser.add_argument("--block", type=int, help="the Polygon block for --event-id")
    args = parser.parse_args(argv)
    if (args.event_id is None) != (args.block is None):
        parser.error("--event-id and --block must be used together")
    if args.block is not None and (args.block <= 0 or args.event_id <= 0):
        parser.error("--block and --event-id must be positive integers")

    directory = request_directory(args.data_dir, args.event_id, args.block, args.refresh, args.offline)
    rpc_url = args.rpc_url
    if rpc_url is None:
        rpc_url = recorded_rpc(directory) if args.offline else os.environ.get("RPC_URL", RPC)
    data = acquire(args.event_id, args.block, Evidence(directory, offline=args.offline), rpc_url)
    destination = args.output or args.data_dir / "candidates.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=destination.parent, delete=False) as output:
        json.dump(data, output, indent=2)
        output.write("\n")
    os.replace(output.name, destination)
    if data["eventId"] is None:
        print(f"No complete eligible event among {data['eventsOnPage']} events, block {data['block']}")
    else:
        print(f"{data['title']} (Gamma {data['eventId']}), {data['questionCount']} questions, block {data['block']}")


if __name__ == "__main__":
    main()
