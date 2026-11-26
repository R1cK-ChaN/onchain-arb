#!/usr/bin/env python3
"""Lesson 2: replay the gap between two pools from their Sync logs.

Pulls every `Sync` event of the Uniswap V2 and SushiSwap WETH/USDC pools over
a recent window, rebuilds both reserve series in on-chain order, and reports

- how far apart the two prices sit at the end of each block, and
- every excursion: a stretch during which a round trip between the two pools
  was profitable before gas, with the transaction that opened it and the
  transaction that closed it.

Read-only: `eth_getLogs`, `eth_getTransactionReceipt`, `eth_getBlockByNumber`.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import math
import os
import time
import urllib.error
import urllib.request

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"

# PF-2, PF-3: the USDC/WETH pair of each factory. token0 is USDC in both.
POOLS = {
    "Uniswap V2": "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc",
    "SushiSwap": "0x397ff1542f962076d0bfe58ea045ffa2d347aca0",
}
UNI, SUSHI = "Uniswap V2", "SushiSwap"

# PF-5: topic of Sync(uint112 reserve0, uint112 reserve1)
SYNC_TOPIC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"

# PF-4
FEE_NUM = 997
FEE_DEN = 1000

USDC_DECIMALS = 6


class Rpc:
    def __init__(self, url):
        self.url = url
        self.next_id = 1

    def call(self, method, params):
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        ).encode()
        self.next_id += 1
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        # The public endpoint refuses some requests at random; a retry usually works.
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    reply = json.load(response)
                break
            except urllib.error.HTTPError as error:
                detail = error.read()[:300].decode(errors="replace")
                if attempt == 3:
                    raise RuntimeError(f"{method} failed: HTTP {error.code} {detail}") from None
                time.sleep(1 + attempt)
        if "error" in reply:
            raise RuntimeError(f"{method} failed: {reply['error']}")
        return reply["result"]


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4: UniswapV2Library.getAmountOut, including its rounding down."""
    amount_in_with_fee = amount_in * FEE_NUM
    return (amount_in_with_fee * reserve_out) // (reserve_in * FEE_DEN + amount_in_with_fee)


def best_round_trip(buy, sell):
    """(USDC input, USDC profit) of the best round trip, or (0, 0) if none.

    `buy` and `sell` are (USDC reserve, WETH reserve). See lesson 1 for the
    derivation of the optimal input.
    """
    a = FEE_NUM * FEE_NUM * sell[0] * buy[1]
    b = FEE_DEN * FEE_DEN * buy[0] * sell[1]
    c = FEE_NUM * (FEE_DEN * sell[1] + FEE_NUM * buy[1])
    if a <= b:
        return 0, 0
    dx = (math.isqrt(a * b) - b) // c
    if dx <= 0:
        return 0, 0
    profit = amount_out(amount_out(dx, buy[0], buy[1]), sell[1], sell[0]) - dx
    return (dx, profit) if profit > 0 else (0, 0)


def gap_bps(state):
    """SushiSwap price relative to Uniswap V2 price, in basis points."""
    uni, sushi = state[UNI], state[SUSHI]
    return ((sushi[0] * uni[1]) / (sushi[1] * uni[0]) - 1) * 10_000


def opportunity(state):
    """Best round trip in whichever direction the gap points."""
    uni, sushi = state[UNI], state[SUSHI]
    if sushi[0] * uni[1] < uni[0] * sushi[1]:  # SushiSwap cheaper
        return best_round_trip(sushi, uni)
    return best_round_trip(uni, sushi)


def fetch_events(rpc, first_block, last_block, chunk):
    """All Sync events of both pools, in on-chain order."""
    events = []
    for name, pair in POOLS.items():
        low = first_block
        while low <= last_block:
            high = min(low + chunk - 1, last_block)
            logs = rpc.call(
                "eth_getLogs",
                [
                    {
                        "address": pair,
                        "topics": [SYNC_TOPIC],
                        "fromBlock": hex(low),
                        "toBlock": hex(high),
                    }
                ],
            )
            for log in logs:
                data = log["data"][2:]
                events.append(
                    {
                        "block": int(log["blockNumber"], 16),
                        "log_index": int(log["logIndex"], 16),
                        "tx_index": int(log["transactionIndex"], 16),
                        "tx": log["transactionHash"],
                        "pool": name,
                        "usdc": int(data[0:64], 16),
                        "weth": int(data[64:128], 16),
                    }
                )
            low = high + 1
    events.sort(key=lambda e: (e["block"], e["log_index"]))
    return events


def replay(events):
    """Walk the events once. Returns (end-of-block gaps, excursions)."""
    state = {}
    block_gaps = []  # (block, gap in bps after the block's last event)
    excursions = []
    current = None

    for event in events:
        state[event["pool"]] = (event["usdc"], event["weth"])
        if len(state) < 2:
            continue

        gap = gap_bps(state)
        if block_gaps and block_gaps[-1][0] == event["block"]:
            block_gaps[-1] = (event["block"], gap)
        else:
            block_gaps.append((event["block"], gap))

        best_input, profit = opportunity(state)
        if profit > 0:
            if current is None:
                current = {"open": event, "peak_gap": gap, "input": 0, "profit": 0, "close": None}
                excursions.append(current)
            if profit > current["profit"]:
                current["input"], current["profit"], current["peak_gap"] = best_input, profit, gap
            current["uni_at_peak"] = state[UNI]
        elif current is not None:
            current["close"] = event
            current = None

    return block_gaps, excursions


def time_weighted_quantiles(block_gaps, last_block, fee_band_bps):
    """Quantiles of |gap| where each block counts once, carrying gaps forward."""
    weighted = []
    for index, (block, gap) in enumerate(block_gaps):
        until = block_gaps[index + 1][0] if index + 1 < len(block_gaps) else last_block + 1
        weighted.append((abs(gap), until - block))
    weighted.sort()
    total = sum(weight for _, weight in weighted)

    def quantile(q):
        seen = 0
        for value, weight in weighted:
            seen += weight
            if seen >= q * total:
                return value
        return weighted[-1][0]

    outside = sum(weight for value, weight in weighted if value > fee_band_bps)
    return total, [quantile(q) for q in (0.5, 0.9, 0.99)], weighted[-1][0], outside


def describe_transaction(rpc, event, uni_reserves, standalone_gas):
    """Who sent the transaction and what it paid. PF-6 for the fee split."""
    receipt = rpc.call("eth_getTransactionReceipt", [event["tx"]])
    block = rpc.call("eth_getBlockByNumber", [hex(event["block"]), False])
    gas_used = int(receipt["gasUsed"], 16)
    price = int(receipt["effectiveGasPrice"], 16)
    base_fee = int(block["baseFeePerGas"], 16)

    def to_usdc(wei):
        return wei * uni_reserves[0] // uni_reserves[1]

    return {
        "from": receipt["from"],
        "to": receipt["to"],
        "gas_used": gas_used,
        "logs": len(receipt["logs"]),
        "fee": to_usdc(gas_used * price),
        "base_fee_gwei": base_fee / 1e9,
        "priority_gwei": (price - base_fee) / 1e9,
        "standalone": to_usdc(standalone_gas * base_fee),
    }


def print_transaction(label, event, info):
    print(
        f"    {label}  block {event['block']} tx #{event['tx_index']:<4}"
        f" {event['pool']:<11} {event['tx']}"
    )
    if info is None:
        return
    print(
        f"            from {info['from']} to {info['to']}\n"
        f"            {info['gas_used']:,} gas, {info['logs']} logs,"
        f" fee {usdc(info['fee'], 4)} USDC,"
        f" base fee {info['base_fee_gwei']:.4f} gwei,"
        f" priority fee {info['priority_gwei']:.6f} gwei"
    )


def usdc(amount, places=2):
    return f"{amount / 10**USDC_DECIMALS:,.{places}f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=9000, help="window length (default: 9000)")
    parser.add_argument("--to-block", type=int, help="last block of the window (default: latest)")
    parser.add_argument(
        "--chunk", type=int, default=3000, help="blocks per eth_getLogs request (default: 3000)"
    )
    parser.add_argument(
        "--gas-units",
        type=int,
        default=200_000,
        help="assumed gas of a separate two-swap transaction (default: 200000)",
    )
    args = parser.parse_args()

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    last_block = args.to_block
    if last_block is None:
        last_block = int(rpc.call("eth_blockNumber", []), 16)
    first_block = last_block - args.blocks + 1

    events = fetch_events(rpc, first_block, last_block, args.chunk)
    block_gaps, excursions = replay(events)
    if not block_gaps:
        raise SystemExit("Not enough Sync events in the window to compare the two pools.")

    pools_by_tx = {}
    for event in events:
        pools_by_tx.setdefault(event["tx"], set()).add(event["pool"])
    both = {tx for tx, pools in pools_by_tx.items() if len(pools) == 2}

    def timestamp(block):
        return int(rpc.call("eth_getBlockByNumber", [hex(block), False])["timestamp"], 16)

    hours = (timestamp(last_block) - timestamp(first_block)) / 3600
    print(f"blocks {first_block}..{last_block} ({args.blocks:,} blocks, {hours:.1f} hours)")
    for name in POOLS:
        count = sum(1 for e in events if e["pool"] == name)
        print(f"  {name:<11} {count:5d} reserve changes")
    print(f"  {len(pools_by_tx):,} transactions, {len(both)} of them change both pools")
    print()

    fee_band = (FEE_DEN * FEE_DEN / (FEE_NUM * FEE_NUM) - 1) * 10_000
    total, (p50, p90, p99), largest, outside = time_weighted_quantiles(
        block_gaps, last_block, fee_band
    )
    print("gap between the two prices at the end of each block")
    print(f"  median {p50:.1f} bps   90% {p90:.1f} bps   99% {p99:.1f} bps   max {largest:.1f} bps")
    print(
        f"  outside the {fee_band:.1f} bps fee band in {outside} of {total:,} blocks"
        f" ({outside / total:.2%})"
    )
    print()

    print(f"excursions (a round trip was profitable before gas): {len(excursions)}")
    for number, excursion in enumerate(excursions, start=1):
        opened, closed = excursion["open"], excursion["close"]
        print()
        print(
            f"#{number}  peak gap {excursion['peak_gap']:+.1f} bps"
            f"   best input {usdc(excursion['input'])} USDC"
            f"   gross profit {usdc(excursion['profit'], 4)} USDC"
        )

        def describe(event):
            try:
                return describe_transaction(
                    rpc, event, excursion["uni_at_peak"], args.gas_units
                )
            except (RuntimeError, KeyError, TypeError) as error:
                print(f"    transaction details unavailable: {error}")
                return None

        opener = describe(opened)
        print_transaction("opened", opened, opener)
        if closed is None:
            print("    still open at the end of the window")
            continue
        closer = describe(closed)
        print_transaction("closed", closed, closer)

        lasted = closed["block"] - opened["block"]
        when = "in the same block" if lasted == 0 else f"{lasted} block(s) later"
        kind = "changes both pools" if closed["tx"] in both else "changes one pool only"
        notes = [f"closed {when}", f"closing transaction {kind}"]
        if opener and closer and opener["from"] == closer["from"]:
            notes.append("same sender opened and closed it")
        print("    " + "; ".join(notes))
        if closer:
            print(
                f"    a separate {args.gas_units:,}-gas round trip at that block's base fee"
                f" would cost {usdc(closer['standalone'], 4)} USDC"
            )


if __name__ == "__main__":
    main()
