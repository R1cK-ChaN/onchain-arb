#!/usr/bin/env python3
"""Read the adapter and the event's binary conditions in one hash-pinned Multicall3 call."""

import argparse
import json
from pathlib import Path

from evidence import Evidence

DATA = Path(__file__).resolve().parent / "data"
RPC = "https://tenderly.rpc.polygon.community"
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"  # PF-22
ADAPTER = "0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296"  # PF-38
CTF = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045"


def word(value):
    return value.to_bytes(32, "big")


def reads(event):
    market = bytes.fromhex(event["marketId"][2:])
    calls = [
        (ADAPTER, bytes.fromhex(selector) + market)
        for selector in ("b7f75d2c", "7ae2e67b", "2582cb5e")  # getQuestionCount, getDetermined, getFeeBips
    ]
    for question in event["questions"]:
        key = bytes.fromhex(question["questionId"][2:])
        condition = bytes.fromhex(question["conditionId"][2:])
        calls.extend([
            (ADAPTER, bytes.fromhex("04329c03") + key),  # getConditionId
            (ADAPTER, bytes.fromhex("752b5ba5") + key + word(1)),  # getPositionId YES
            (ADAPTER, bytes.fromhex("752b5ba5") + key + word(0)),  # getPositionId NO
            (CTF, bytes.fromhex("dd34de67") + condition),  # payoutDenominator
        ])
    return calls


def aggregate3(calls):
    offsets, bodies = [], []
    offset = 32 * len(calls)
    for target, payload in calls:
        body = (word(int(target, 16)) + word(0) + word(96) + word(len(payload))
                + payload + bytes(-len(payload) % 32))
        offsets.append(word(offset))
        bodies.append(body)
        offset += len(body)
    return "0x82ad56cb" + (word(32) + word(len(calls)) + b"".join(offsets + bodies)).hex()


def result_words(result, count):
    """Each inner call returns exactly one ABI word."""
    raw = bytes.fromhex(result.removeprefix("0x"))
    if len(raw) != 64 + 160 * count or raw[:64] != word(32) + word(count):
        raise ValueError("Unexpected Multicall3 result length or call count")
    values = []
    for i in range(count):
        offset = 32 * count + 128 * i
        start = 64 + offset
        head = 64 + 32 * i
        if (raw[head:head + 32] != word(offset)
                or raw[start:start + 96] != word(1) + word(64) + word(32)):
            raise ValueError(f"Invalid result for Multicall3 item {i}")
        values.append(int.from_bytes(raw[start + 96:start + 128], "big"))
    return values


def measure(event, evidence, rpc):
    calls = reads(event)
    payload = {"jsonrpc": "2.0", "id": 1, "method": "eth_call",
               "params": [{"to": MULTICALL, "data": aggregate3(calls)}, {"blockHash": event["blockHash"]}]}
    reply, _ = evidence.request(rpc, payload)
    if (reply.get("jsonrpc") != "2.0" or type(reply.get("id")) is not int or reply["id"] != 1
            or "result" not in reply or "error" in reply):
        raise ValueError(f"Invalid pinned eth_call reply: {reply.get('error')}")
    count, determined, fee, *positions = result_words(reply["result"], len(calls))
    if count != event["questionCount"] or count != len(event["questions"]) or determined not in (0, 1):
        raise ValueError("Inconsistent question count or invalid determination flag")
    questions = []
    for i, q in enumerate(event["questions"]):
        condition, yes, no, denominator = positions[4 * i:4 * i + 4]
        row = {"questionId": q["questionId"], "conditionId": f"0x{condition:064x}",
               "yesToken": str(yes), "noToken": str(no), "payoutDenominator": denominator}
        if any(row[k] != q[k] for k in ("conditionId", "yesToken", "noToken")):
            raise ValueError(f"Gamma and adapter identifiers differ for question {i}: {row}")
        questions.append(row)
    return {"block": event["block"], "blockHash": event["blockHash"], "eventId": event["eventId"],
            "questionCount": count, "determined": bool(determined), "feeBips": fee, "questions": questions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--candidate", type=Path, default=DATA / "candidates.json")
    parser.add_argument("--data-dir", type=Path, default=DATA / "state")
    parser.add_argument("--rpc-url", default=RPC)
    args = parser.parse_args()
    event = json.loads(args.candidate.read_bytes())
    print(json.dumps(measure(event, Evidence(args.data_dir, args.offline), args.rpc_url), indent=2))
