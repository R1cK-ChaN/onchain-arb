#!/usr/bin/env python3
"""Count executed atomic swap cycles in an inclusive Ethereum mainnet window."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
import json

import chain
import detect


# Chosen at the finalized head, before inspecting the receipts.
SAMPLE_FIRST = 26_527_839
SAMPLE_LAST = 26_527_888
SAMPLE_HASH = "0xb57c8cb92afce4ab3111e28eb2d5920f2d0f254ce5837c2f4e29fc9328c35afe"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"  # PF-1


def units(amount, decimals):
    """Format integer base units exactly, also for a median ending in half a wei."""
    whole, fraction = divmod(abs(amount), 10**decimals)
    digits = f"{fraction:0{decimals}d}".rstrip("0")
    sign = "-" if amount < 0 else ""
    return sign + str(whole) + ("." + digits if digits else "")


def transaction(block, receipt, cycle):
    gas_used = int(receipt["gasUsed"], 16)
    price = int(receipt["effectiveGasPrice"], 16)
    return {
        "hash": receipt["transactionHash"],
        "block": block["number"],
        "position": int(receipt["transactionIndex"], 16) + 1,
        "transactions_in_block": len(block["receipts"]),
        "sender": receipt["from"].lower(),
        "target": receipt["to"].lower() if receipt["to"] else None,
        "pools": len(cycle.legs),
        "start_token": cycle.start_token,
        "gross_raw": cycle.profit,
        "gross_weth": units(cycle.profit, 18) if cycle.start_token == WETH else None,
        "gas_used": gas_used,
        "effective_gas_price_wei": price,
        "fee_wei": gas_used * price,  # PF-6
        "legs": [asdict(leg) for leg in cycle.legs],
    }


def summarize(matches):
    pools = Counter()
    senders = Counter()
    targets = Counter()
    gross = defaultdict(list)
    first = first_three = first_tenth = 0
    for row in matches:
        pools[row["pools"]] += 1
        senders[row["sender"]] += 1
        targets[row["target"] or "(contract creation)"] += 1
        gross[row["start_token"]].append(row["gross_raw"])
        position = row["position"]
        first += position == 1
        first_three += position <= 3
        first_tenth += 10 * (position - 1) < row["transactions_in_block"]

    weth = sorted(gross.get(WETH, ()))
    median_weth = None
    if weth:
        # Mean of the two middle values, expressed in tenths of a wei.
        middle = len(weth) // 2
        median_weth = units(5 * (weth[(len(weth) - 1) // 2] + weth[middle]), 19)
    return {
        "arbitrages": len(matches),
        "blocks_with_arbitrage": len({row["block"] for row in matches}),
        "transactions_by_pool_count": dict(sorted(pools.items())),
        "gross_by_start_token": {
            token: {"transactions": len(values), "total_raw": sum(values)}
            for token, values in sorted(gross.items())
        },
        "total_gross_weth": units(sum(weth), 18),
        "median_gross_weth": median_weth,
        "weth_gross_above_own_fee": sum(
            row["start_token"] == WETH and row["gross_raw"] > row["fee_wei"] for row in matches
        ),
        "total_execution_fee_wei": sum(row["fee_wei"] for row in matches),
        "transactions_by_sender": dict(senders.most_common()),
        "transactions_by_target": dict(targets.most_common()),
        "position_counts": {"first": first, "first_three": first_three, "first_tenth": first_tenth},
    }


def block_stamp(block):
    timestamp = datetime.fromtimestamp(block["timestamp"], timezone.utc).isoformat()
    return {"number": block["number"], "hash": block["hash"], "utc": timestamp}


def scan(first, last, offline=False, end_hash=None):
    if not 0 <= first <= last:
        raise ValueError("the inclusive range must satisfy 0 <= FIRST <= LAST")
    outcomes = Counter()
    matches = []
    previous = None
    checked_blocks = checked_pairs = 0
    for height in range(first, last + 1):
        block = chain.get_block(height, offline=offline)
        if block["number"] != height or (previous and previous != block["parentHash"]):
            raise ValueError(f"block {height} does not continue the pinned range")
        if height == last and end_hash and block["hash"] != end_hash:
            raise ValueError(f"block {height} does not have the pinned end hash")
        previous = block["hash"]
        pair_count = block["final_receipt_pairs_checked"]
        checked_blocks += pair_count > 0
        checked_pairs += pair_count
        if height == first:
            start = block_stamp(block)
        receipts = block["receipts"]
        pools = set()
        for receipt in receipts:
            pools.update(detect.candidate_pools(receipt))
        pairs = chain.get_pairs(height, block["hash"], pools, offline=offline)
        results = detect.classify_block(receipts, pairs)
        for receipt, (reason, cycle) in zip(receipts, results, strict=True):
            outcomes[reason] += 1
            if cycle is not None:
                matches.append(transaction(block, receipt, cycle))

    return {
        "first_block": start,
        "last_block": block_stamp(block),
        "blocks": last - first + 1,
        "receipts": sum(outcomes.values()),
        "final_log_check_blocks": checked_blocks,
        "final_receipt_pairs_checked": checked_pairs,
        "receipts_by_result": dict(sorted(outcomes.items())),
        **summarize(matches),
        "transactions": matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    window = parser.add_mutually_exclusive_group()
    window.add_argument("--blocks", nargs=2, type=int, metavar=("FIRST", "LAST"),
                        help="inclusive block numbers (default: the window in the README)")
    window.add_argument("--recent", type=int, metavar="N",
                        help="pin the last N blocks ending at the finalized head")
    parser.add_argument("--offline", action="store_true", help="read only from this lesson's cache")
    parser.add_argument("--summary", action="store_true", help="omit individual transaction rows")
    args = parser.parse_args()
    first, last = args.blocks or (SAMPLE_FIRST, SAMPLE_LAST)
    end_hash = SAMPLE_HASH if last == SAMPLE_LAST else None
    try:
        if args.recent is not None:
            if args.offline or args.recent < 1:
                parser.error("--recent requires a positive count and a live endpoint")
            last, end_hash = chain.finalized_head()
            first = last - args.recent + 1
        report = scan(first, last, args.offline, end_hash)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"census incomplete: {error}\n")
    if args.summary:
        del report["transactions"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
