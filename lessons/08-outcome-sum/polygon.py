#!/usr/bin/env python3
"""Re-read the adapters and the identifiable events at the two published Polygon blocks."""

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from outcome_sum import yes_token

DATA = Path(__file__).resolve().parent / "data"
RPC = "https://tenderly.rpc.polygon.community"
# Only the NBA event was named for the later window. The preceding report
# (7b347df) named NBA and PGL for the earlier one.
BLOCKS = {98_223_267: ("nba",), 98_217_516: ("nba", "pgl")}
MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
ENTRY = "0xada2005600dec949baf300f4c6120000bdb6eaab"  # PF-38
ADAPTER = "0xd91e80cf2e7be2e162c6513ced06f1dd0da35296"
PUSD = "0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb"
CTF = "0x4d97dcd97ec945f40cf65f87097ace5ea0476045"
USDCE = "0x2791bca1f2de4661ed88a30c99a7a9449aa84174"
WRAPPED = "0x3a3bd7bb9528e159577f7c2e685cc81a765002e2"
WIRING = [
    ("NEG_RISK_ADAPTER", ENTRY, "f6f88a8d", ADAPTER),
    ("COLLATERAL_TOKEN", ENTRY, "f5f1f1a7", PUSD),
    ("CONDITIONAL_TOKENS", ENTRY, "165d1f36", CTF),
    ("USDCE", ENTRY, "195187e1", USDCE),
    ("WRAPPED_COLLATERAL", ENTRY, "2d277260", WRAPPED),
    ("ctf", ADAPTER, "22a9339f", CTF),
    ("col", ADAPTER, "a78695b0", USDCE),
    ("wcol", ADAPTER, "7e3b74c3", WRAPPED),
    ("decimals", PUSD, "313ce567", 6),
]


def word(value):
    return f"{value:064x}"


def aggregate(calls):
    """Encode PF-22 aggregate3 with allowFailure=false for each read."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        size = len(data) // 2
        tail = word(int(target, 16)) + word(0) + word(96) + word(size) + data + "00" * (-size % 32)
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    return "0x82ad56cb" + word(32) + word(len(calls)) + "".join(heads + tails)


def single_words(result, count):
    """Each getter returns one word. Check the entire canonical ABI layout."""
    if not isinstance(result, str) or not result.startswith("0x"):
        raise ValueError("missing Multicall3 result bytes")
    raw = bytes.fromhex(result[2:])
    if len(raw) != 32 * (2 + 5 * count):
        raise ValueError("invalid Multicall3 reply size")
    fields = [int.from_bytes(raw[i:i + 32], "big") for i in range(0, len(raw), 32)]
    if fields[:2] != [32, count]:
        raise ValueError("wrong Multicall3 result count or array offset")
    values = []
    for i in range(count):
        item = 2 + count + i * 4
        if fields[2 + i] != 32 * (count + 4 * i) or fields[item:item + 3] != [1, 64, 32]:
            raise ValueError(f"invalid or failed Multicall3 result {i}")
        values.append(fields[item + 3])
    return values


def rpc(store, label, method, params):
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    reply = store.json(label, RPC, request)
    if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
            or type(reply.get("id")) is not int or reply["id"] != 1 or reply.get("result") is None
            or "error" in reply):
        raise ValueError(f"{method} failed for {label}: {reply!r}")
    return reply["result"]


def bytes32(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        raise ValueError("expected a 32-byte hash or identifier")
    return value.lower()


def event_questions(event):
    """Extract current CTF identifiers, including questions that have since closed."""
    market_id = bytes32(event["negRiskMarketID"])
    if event.get("negRisk") is not True or int(market_id, 16) & 255:
        raise ValueError("invalid negative-risk event")
    questions = {}
    for market in event["markets"]:
        question = bytes32(market["questionID"])
        token_id = yes_token(market)
        if (bytes32(market["negRiskMarketID"]) != market_id or market.get("version") != "v1"
                or question[:-2] + "00" != market_id or token_id is None):
            raise ValueError(f"unexpected CTF identifiers for market {market['id']}")
        index = int(question[-2:], 16)
        if index in questions:
            raise ValueError(f"repeated CTF question index {index}")
        questions[index] = (question, bytes32(market["conditionId"]), token_id)
    if not questions:
        raise ValueError("missing event questions")
    return market_id, questions


def pinned_reads(store, height, block_hash, label, calls):
    values = []
    # Bounded batches keep public provider call data and computation modest.
    for start in range(0, len(calls), 75):
        batch = calls[start:start + 75]
        params = [{"to": MULTICALL, "data": aggregate(batch)},
                  {"blockHash": block_hash, "requireCanonical": True}]
        raw = rpc(store, f"{height}-{label}-{start}", "eth_call", params)
        values.extend(single_words(raw, len(batch)))
    return values


def state_at(store, height, events):
    header = rpc(store, f"{height}-header", "eth_getBlockByNumber", [hex(height), False])
    if int(header["number"], 16) != height:
        raise ValueError("wrong Polygon block number")
    block_hash = bytes32(header["hash"])
    block_time = datetime.fromtimestamp(int(header["timestamp"], 16), timezone.utc).isoformat()
    calls = [(contract, data) for _, contract, data, _ in WIRING]
    descriptions = [(event, *event_questions(event)) for event in events]
    for _, group, _ in descriptions:
        for selector in ("b7f75d2c", "2582cb5e", "7ae2e67b"):  # count, fee bps, determined
            calls.append((ADAPTER, selector + group[2:]))
    values = pinned_reads(store, height, block_hash, "events", calls)
    wiring = {}
    for (name, _, _, expected), value in zip(WIRING, values):
        actual = f"0x{value:040x}" if isinstance(expected, str) else value
        wiring[name] = {"actual": actual, "matchesPF38": actual == expected}

    rows = []
    for i, (event, group, questions) in enumerate(descriptions):
        start = len(WIRING) + i * 3
        count, fee, determined = values[start:start + 3]
        if count > 256 or determined not in (0, 1):
            raise ValueError("invalid negative-risk adapter metadata")
        checks = []
        pinned = [(index, questions[index]) for index in sorted(questions) if index < count]
        for _, (question, condition, _) in pinned:
            checks.extend([
                (ADAPTER, "04329c03" + question[2:]),  # getConditionId(bytes32)
                (ADAPTER, "752b5ba5" + question[2:] + word(1)),  # getPositionId(bytes32,bool)
                (CTF, "dd34de67" + condition[2:]),  # payoutDenominator(bytes32)
            ])
        got = pinned_reads(store, height, block_hash, f"market-{event['id']}", checks)
        conditions, tokens, resolved = 0, 0, {}
        mismatches = []
        for j, (index, (_, condition, yes)) in enumerate(pinned):
            got_condition, got_yes, denominator = got[3 * j:3 * j + 3]
            conditions += got_condition == int(condition, 16)
            tokens += got_yes == int(yes)
            if got_condition != int(condition, 16) or got_yes != int(yes):
                mismatches.append({"index": index, "gammaCondition": condition, "gammaYes": yes,
                                   "adapterCondition": "0x" + word(got_condition), "adapterYes": str(got_yes)})
            if denominator:
                resolved[index] = denominator
        payouts = pinned_reads(store, height, block_hash, f"payouts-{event['id']}", [
            (CTF, "0504c814" + questions[index][1][2:] + word(slot))  # payoutNumerators
            for index in resolved for slot in (0, 1)
        ])
        resolutions = []
        for j, (index, denominator) in enumerate(resolved.items()):
            numerators = payouts[2 * j:2 * j + 2]
            if sum(numerators) != denominator:
                raise ValueError(f"inconsistent payout denominator for question {index}")
            resolutions.append({"index": index, "numerators": numerators, "denominator": denominator})
        rows.append({"title": event["title"], "gammaId": str(event["id"]), "negRiskMarketID": group,
                     "feeBps": fee, "determined": bool(determined), "questionCount": count,
                     "gammaQuestionCount": len(questions), "pinnedQuestionsChecked": len(pinned),
                     "matchingConditions": conditions, "matchingYesIds": tokens,
                     "resolvedQuestions": resolutions, "identifierDifferences": mismatches})
    return {"block": height, "blockHash": block_hash, "blockUtc": block_time,
            "adapterGetters": wiring, "identifiedEvents": rows}


def main():
    from evidence import Evidence
    from historical import HISTORICAL, named_events

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    # Reuse the same Gamma responses as the price history check.
    events = named_events(Evidence(HISTORICAL, offline=args.offline))
    store = Evidence(DATA / "polygon", offline=args.offline)
    if int(rpc(store, "chain", "eth_chainId", []), 16) != 137:
        raise ValueError("expected Polygon PoS chain ID 137")
    result = [state_at(store, height, [events[name] for name in names]) for height, names in BLOCKS.items()]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
