#!/usr/bin/env python3
"""Count receipt-visible atomic arbitrages in a finalized Base block range."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
import json
from statistics import median

import chain
import detect
import evidence
import pools


SAMPLE_FIRST = 64_255_484
SAMPLE_LAST = 64_255_783
SAMPLE_HASH = "0x9fdb6d537dd60e45fe262e1f93806cba542ab01c41cf0999e3d22a0e1490b045"
EARLIER_LAST = 64_234_672
EARLIER_HASH = "0x079af2f29ea3ef3fdbf3c998ddec2bf8a8cc648265e5f441ab40fae4d154d708"
WETH = "0x4200000000000000000000000000000000000006"  # PF-181
USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
TOKEN_UNITS = {WETH: ("WETH", 18), USDC: ("USDC", 6)}


def fee_parts(receipt, timestamp):
    """Calculate Base execution, L1 data and operator fees in wei (PF-64)."""
    if int(receipt["type"], 16) == 0x7e:
        return 0, 0, 0
    gas = int(receipt["gasUsed"], 16)
    execution = gas * int(receipt["effectiveGasPrice"], 16)
    data = int(receipt["l1Fee"], 16)
    if ("operatorFeeScalar" in receipt) != ("operatorFeeConstant" in receipt):
        raise ValueError("incomplete operator fee parameters")
    scalar = int(receipt.get("operatorFeeScalar", "0x0"), 16)
    constant = int(receipt.get("operatorFeeConstant", "0x0"), 16)
    if timestamp >= chain.JOVIAN:
        operator = gas * scalar * 100 + constant
    else:
        operator = gas * scalar // 1_000_000 + constant
    return execution, data, operator


def decimal_text(value, places):
    """Format a nonnegative integer or fraction, rounding only for display."""
    scaled = round(value * 10**places)
    whole, fraction = divmod(scaled, 10**places)
    digits = f"{fraction:0{places}d}".rstrip("0")
    return f"{whole}.{digits}" if digits else str(whole)


def transaction(block, receipt, cycle):
    execution, data, operator = fee_parts(receipt, block["timestamp"])
    return {
        "block": block["number"], "hash": receipt["transactionHash"],
        "position": int(receipt["transactionIndex"], 16) + 1,
        "transactions_in_block": len(block["receipts"]),
        "sender": receipt["from"].lower(), "target": receipt["to"].lower() if receipt["to"] else None,
        "pools": len(cycle.legs), "legs": [asdict(leg) for leg in cycle.legs],
        "start_token": cycle.start_token, "gross_raw": cycle.profit,
        "gross_weth": (decimal_text(Fraction(cycle.profit, 10**18), 18)
                       if cycle.start_token == WETH else None),
        "gross_usdc": (decimal_text(Fraction(cycle.profit, 10**6), 6)
                       if cycle.start_token == USDC else None),
        "l2_execution_wei": execution, "l1_data_wei": data, "operator_wei": operator,
        "total_fee_wei": execution + data + operator,
    }


def median_text(values):
    # Fraction keeps both middle integers exact, even above 2**53.
    return decimal_text(median(Fraction(x) for x in values), 1) if values else None


def token_gains(token, amounts):
    total = sum(amounts)
    middle = median(map(Fraction, amounts))
    result = {"count": len(amounts), "total_raw": total, "median_raw": decimal_text(middle, 1)}
    if token in TOKEN_UNITS:
        symbol, decimals = TOKEN_UNITS[token]
        result.update(symbol=symbol, total=decimal_text(Fraction(total, 10**decimals), decimals),
                      median=decimal_text(middle / 10**decimals, decimals + 1))
    return result


def summarize(matches, blocks, elapsed_ms):
    by_block = Counter(row["block"] for row in matches)
    block_counts = Counter(by_block.values())
    block_counts[0] = blocks - len(by_block)
    gains = defaultdict(list)
    for row in matches:
        gains[row["start_token"]].append(row["gross_raw"])
    weth = [row for row in matches if row["start_token"] == WETH]
    weth_gross = sum(row["gross_raw"] for row in weth)
    weth_fees = sum(row["total_fee_wei"] for row in weth)
    fee_shares = [Fraction(row["total_fee_wei"] * 100, row["gross_raw"]) for row in weth]
    return {
        "arbitrages": len(matches),
        "arbitrages_per_block": decimal_text(Fraction(len(matches), blocks), 6),
        "arbitrages_per_minute": decimal_text(Fraction(60_000 * len(matches), elapsed_ms), 6),
        "blocks_by_arbitrage_count": dict(sorted(block_counts.items())),
        "transactions_by_pool_count": dict(sorted(Counter(row["pools"] for row in matches).items())),
        "gains_by_start_token": {
            token: token_gains(token, values) for token, values in sorted(gains.items())
        },
        "fee_totals_wei": {key: sum(row[key] for row in matches) for key in
                           ("l2_execution_wei", "l1_data_wei", "operator_wei", "total_fee_wei")},
        "median_fee_wei": median_text([row["total_fee_wei"] for row in matches]),
        "weth_routes": {
            "count": len(weth), "total_fee_wei": weth_fees,
            "gross_above_own_fee": sum(row["gross_raw"] > row["total_fee_wei"] for row in weth),
            "fees_as_pct_of_total_gain": (decimal_text(Fraction(weth_fees * 100, weth_gross), 4)
                                          if weth else None),
            "median_fee_as_pct_of_own_gain": decimal_text(median(fee_shares), 4) if weth else None,
        },
        "transactions_by_sender": dict(Counter(row["sender"] for row in matches).most_common()),
        "transactions_by_target": dict(Counter(row["target"] or "(creation)" for row in matches).most_common()),
        "position_counts": {
            "first": sum(row["position"] == 1 for row in matches),
            "first_three": sum(row["position"] <= 3 for row in matches),
            "first_tenth": sum(10 * (row["position"] - 1) < row["transactions_in_block"] for row in matches),
        },
    }


def stamp(block):
    utc = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=block["timestampMs"])
    return {"number": block["number"], "hash": block["hash"], "utc": utc.isoformat(timespec="milliseconds")}


def scan(first, last, offline=False, rpc_url=chain.RPC_URL):
    rpc = evidence.Rpc(chain.DATA, rpc_url, offline=offline).batch
    end_hash = {SAMPLE_LAST: SAMPLE_HASH, EARLIER_LAST: EARLIER_HASH}.get(last)
    parent, blocks = chain.load_window(first, last, offline=offline, expected_end_hash=end_hash, rpc=rpc)
    matches = []
    outcomes = Counter()
    unverified_by_result = Counter()
    leading_deposits = unofficial_v4 = losing_openings = 0
    signature_groups = Counter()
    for block in blocks:
        receipts = block["receipts"]
        if len(receipts) >= 2 and all(int(r["type"], 16) == 0x7e for r in receipts[:2]):
            leading_deposits += 1
        emitters_by_receipt = [detect.candidate_pools(receipt) for receipt in receipts]
        known = pools.get_pools(block, set().union(*emitters_by_receipt), rpc)
        results = detect.classify_block(receipts, known)
        for receipt, emitters, (reason, cycle) in zip(receipts, emitters_by_receipt, results, strict=True):
            outcomes[reason] += 1
            if any(address not in known for address in emitters):
                unverified_by_result[reason] += 1
            if reason == "no_gain":
                # This classification also includes cycles that break even.
                _, opening = detect.receipt_cycle(receipt, known)
                if opening is not None and opening.profit < 0:
                    losing_openings += 1
            if reason == "unresolved_v4":
                managers = [log["address"].lower() for log in pools.swap_logs(receipt["logs"])
                            if log["topics"][0].lower() == pools.V4_SWAP]
                if len(managers) == 1 and managers[0] != pools.V4_MANAGER:
                    unofficial_v4 += 1
            if cycle is not None:
                topics = {log["topics"][0].lower() for log in pools.swap_logs(receipt["logs"])}
                if pools.V4_SWAP in topics:
                    group = "v4"
                elif topics <= {pools.V2_SWAP, pools.V3_SWAP}:
                    group = "v2_v3_only"
                else:
                    group = "other_base"
                signature_groups[group] += 1
                matches.append(transaction(block, receipt, cycle))
    elapsed_ms = blocks[-1]["timestampMs"] - parent["timestampMs"]
    return {
        "parent": stamp(parent), "first_block": stamp(blocks[0]), "last_block": stamp(blocks[-1]),
        "blocks": len(blocks), "elapsed_ms": elapsed_ms, "receipts": sum(outcomes.values()),
        "blocks_with_two_leading_deposits": leading_deposits,
        "unresolved_with_only_unofficial_v4": unofficial_v4,
        "losing_openings": losing_openings,
        "matched_signature_groups": dict(sorted(signature_groups.items())),
        "receipts_by_result": dict(sorted(outcomes.items())),
        "candidates_with_unverified_pool_by_result": dict(sorted(unverified_by_result.items())),
        **summarize(matches, len(blocks), elapsed_ms), "transactions": matches,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", nargs=2, type=int, metavar=("FIRST", "LAST"),
                        default=(SAMPLE_FIRST, SAMPLE_LAST), help="inclusive finalized block numbers")
    parser.add_argument("--summary", action="store_true", help="omit individual transaction rows")
    parser.add_argument("--offline", action="store_true", help="replay a previously cached window")
    parser.add_argument("--rpc-url", default=chain.RPC_URL, help="public Base RPC endpoint")
    args = parser.parse_args()
    try:
        report = scan(*args.blocks, offline=args.offline, rpc_url=args.rpc_url)
    except (ValueError, OSError, KeyError, RuntimeError) as error:
        parser.exit(1, f"census incomplete: {error}\n")
    if args.summary:
        del report["transactions"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
