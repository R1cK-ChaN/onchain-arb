#!/usr/bin/env python3
"""Follow a two-pool gap from its opening reserve write to its closing receipt."""

import argparse
from collections import Counter, defaultdict
import json

from attribution import classify_closers, receipt_hashes
from chain import FIRST, LAST, WETH, load_receipts, load_window
from replay import best_trade, replay_window


def receipt_plan(window, episodes):
    pools = defaultdict(dict)
    for address, pool in window["pools"].items():
        pools[pool["symbol"]][address] = pool
    hashes = {}
    for symbol, pair in pools.items():
        closes = {e["closing"]["tx_hash"] for e in episodes if e["symbol"] == symbol and e["closing"]}
        hashes[symbol] = receipt_hashes(window["logs"], closes, pair)
    return pools, hashes


def attribute(episodes, pools, hashes, receipts):
    classified = {}
    for symbol, pair in pools.items():
        slots = {address: (p["token0"], p["token1"]) for address, p in pair.items()}
        selected = {h: receipts[h] for h in hashes[symbol]}
        classified[symbol] = classify_closers(selected, slots, pair)

    for e in episodes:
        close = e["closing"]
        if close is None:
            continue
        h = close["tx_hash"]
        receipt = receipts[h]
        match = classified[e["symbol"]][h]
        close.update(sender=receipt["from"].lower(), target=(receipt["to"] or "").lower() or None)
        close["pool_count"] = match["pool_count"]
        close["classification"] = match["classification"]
        close["cycle"] = None
        if match["gain_token"] is None:
            continue
        pair = pools[e["symbol"]]
        first_venue = pair[match["input_pools"][WETH]]["venue"]
        in_weth = match["gain_token"] == WETH
        quote = None
        same_direction = None
        if e["opening"]:
            same_direction = first_venue == e["direction"]
            if in_weth:
                quote = e["gain_wei"]
            else:
                # Rotate the opening route to start and finish in the surplus token.
                state = e["opening_state"]
                weth, token = state[e["direction"]]
                other = next(venue for venue in state if venue != e["direction"])
                other_weth, other_token = state[other]
                _, quote = best_trade(other_token, other_weth, weth, token)
        close["cycle"] = {
            "token": "WETH" if in_weth else e["symbol"],
            "gain_raw": match["gain_raw"],
            "opening_quote_raw": quote,
            "same_opening_direction": same_direction,
        }


def frequencies(values):
    return dict(sorted(Counter(values).items()))


def summarize(episodes):
    opened = [e for e in episodes if e["opening"]]
    closed = [e["closing"] for e in episodes if e["closing"]]
    complete = [e for e in opened if e["closing"]]
    same = [e for e in complete if e["opening"]["block"] == e["closing"]["block"]]
    crossing = [e for e in complete if e["opening"]["block"] < e["closing"]["block"]]
    transactions = {c["tx_hash"]: c for c in closed}
    return {
        "opened": len(opened),
        "inherited_from_parent": len(episodes) - len(opened),
        "closed_in_window": len(closed),
        "open_at_end": len(episodes) - len(closed),
        "both_endpoints_observed": len(complete),
        "same_block": len(same),
        "same_transaction": sum(e["opening"]["tx_hash"] == e["closing"]["tx_hash"] for e in same),
        "same_block_log_distance_counts": frequencies(
            e["closing"]["log_index"] - e["opening"]["log_index"] for e in same
        ),
        "cross_block": len(crossing),
        "cross_block_distance_counts": frequencies(
            e["closing"]["block"] - e["opening"]["block"] for e in crossing
        ),
        "opened_and_visible_at_a_block_end": sum(e["block_ends_outside"] > 0 for e in opened),
        "outside_pair_block_ends": sum(e["block_ends_outside"] for e in episodes),
        "opening_triggers": frequencies(e["opening"]["trigger"] for e in opened),
        "closing_watched_pool_counts": frequencies(c["pool_count"] for c in closed),
        "closing_classifications": frequencies(c["classification"] for c in closed),
        "unique_closing_transactions": len(transactions),
        "sender_transaction_counts": frequencies(c["sender"] for c in transactions.values()),
        "target_transaction_counts": frequencies(
            c["target"] or "contract creation" for c in transactions.values()
        ),
    }


def measure(first, last, offline):
    window = load_window(first, last, offline=offline)
    episodes = replay_window(window)
    pools, needed = receipt_plan(window, episodes)
    receipts = load_receipts(window, set().union(*needed.values()), offline=offline)
    attribute(episodes, pools, needed, receipts)
    episodes.sort(key=lambda e: (
        (e["opening"] or {}).get("block", first - 1),
        (e["opening"] or {}).get("log_index", -1), e["symbol"],
    ))
    return {
        "first": first, "last": last, "headers": window["headers"], "pools": window["pools"],
        "logs": len(window["logs"]), "receipts": len(receipts),
        "summary": summarize(episodes),
        "by_pair": {symbol: summarize([e for e in episodes if e["symbol"] == symbol])
                    for symbol in sorted(pools)},
        "episodes": episodes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, nargs=2, metavar=("FIRST", "LAST"),
                        default=(FIRST, LAST), help="inclusive finalized block range")
    parser.add_argument("--offline", action="store_true", help="verify and replay this window's saved raw RPC replies")
    parser.add_argument("--summary", action="store_true", help="omit the individual episodes from JSON")
    args = parser.parse_args()
    report = measure(*args.blocks, args.offline)
    if args.summary:
        del report["episodes"]
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
