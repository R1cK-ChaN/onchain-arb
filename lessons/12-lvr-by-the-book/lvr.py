#!/usr/bin/env python3
"""Compare a block-opening arbitrage trade with the markout of actual swaps."""

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction

from band import FEE_DEN, FEE_FACTOR, WETH_UNIT, band_edge_trade
from data_source import FIRST_BLOCK, LAST_BLOCK, RPC, load_window

USDC_UNIT = 10**6
FEE_NUM = FEE_DEN - FEE_FACTOR
GAMMA = -(Decimal(FEE_FACTOR) / FEE_DEN).ln()


@dataclass
class Markout:
    swaps: int = 0
    other: int = 0
    fees: int = 0
    pool_net: int = 0

    @property
    def before_fees(self):
        return self.fees - self.pool_net

    def record(self, swap, price):
        """Value the Swap paired with a Sync, using lesson 6's integer rounding."""
        if swap is None:
            self.other += 1
            return
        usdc_in, weth_in, usdc_out, weth_out = swap
        self.swaps += 1
        self.pool_net += usdc_in - usdc_out + (weth_in - weth_out) * price // WETH_UNIT
        inputs = usdc_in * WETH_UNIT + weth_in * price
        self.fees += inputs * FEE_NUM // (WETH_UNIT * FEE_DEN)


@dataclass
class Reading:
    profit: Fraction = Fraction(0)
    arb_blocks: int = 0
    arb_without_sync: int = 0
    full: Markout = field(default_factory=Markout)


def last_close(prices, timestamp):
    """At an integer timestamp the latest complete one-second candle opened at t - 1 (PF-84)."""
    return prices[timestamp - 1]


def compare(initial_reserves, timestamps, syncs, prices):
    """timestamps includes the parent. syncs contains only in-window events."""
    by_block = defaultdict(list)
    for block, _, usdc, weth, swap in sorted(syncs):
        by_block[block].append((usdc, weth, swap))

    readings = {name: Reading() for name in ("parent", "block", "1s later")}
    reserves = initial_reserves
    for block in range(min(timestamps) + 1, max(timestamps) + 1):
        marks = {
            "parent": last_close(prices, timestamps[block - 1]),
            "block": last_close(prices, timestamps[block]),
            "1s later": last_close(prices, timestamps[block] + 1),
        }
        changes = by_block.get(block, ())
        for name, totals in readings.items():
            trade = band_edge_trade(*reserves, marks[name])
            if trade is not None:
                totals.profit += trade.profit
                totals.arb_blocks += 1
                if not changes:
                    totals.arb_without_sync += 1

        # Only observed Syncs advance the pool, including non-swap updates (PF-5).
        for usdc, weth, swap in changes:
            for name, totals in readings.items():
                totals.full.record(swap, marks[name])
            reserves = usdc, weth
    return readings


def block_volatility(timestamps, prices):
    """Realized log-price volatility per sqrt(second) and mean block interval."""
    first, last = min(timestamps), max(timestamps)
    elapsed = timestamps[last] - timestamps[first]
    squared_returns = Decimal(0)
    previous = last_close(prices, timestamps[first])
    for block in range(first + 1, last + 1):
        current = last_close(prices, timestamps[block])
        log_return = (Decimal(current) / previous).ln()
        squared_returns += log_return**2
        previous = current
    return (squared_returns / elapsed).sqrt(), Decimal(elapsed) / (last - first)


def model_share(sigma, dt, gamma=GAMMA):
    """The stationary probability from Milionis et al., Theorem 1."""
    move = sigma * (dt / Decimal(2)).sqrt()
    if move == 0:
        return Decimal(0)
    return move / (gamma + move)


def money(micro):
    return f"{float(micro / USDC_UNIT):,.2f}"


def share(part, total):
    return f"{float(part / total):.2%}" if total else "n/a"


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--to-block", type=int, default=LAST_BLOCK, help="last block, inclusive")
    parser.add_argument("--blocks", type=int, default=LAST_BLOCK - FIRST_BLOCK + 1)
    parser.add_argument("--offline", action="store_true", help="replay the saved raw HTTP replies")
    parser.add_argument("--log-rpc", help="use one public Ethereum endpoint for eth_getLogs")
    parser.add_argument("--state-rpc", default=RPC, help="public Ethereum endpoint for pinned reserves")
    args = parser.parse_args()
    first = args.to_block - args.blocks + 1
    if args.blocks < 1 or first < 1:
        parser.error("the window must contain at least one block and have a parent")

    try:
        reserves, timestamps, syncs, prices = load_window(
            first, args.to_block, offline=args.offline, log_rpc=args.log_rpc, state_rpc=args.state_rpc
        )
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    readings = compare(reserves, timestamps, syncs, prices)
    print(f"Uniswap V2 WETH/USDC, blocks {first}..{args.to_block} ({args.blocks:,} blocks)")
    print(f"UTC {utc(timestamps[first])} to {utc(timestamps[args.to_block])}")
    at_block = readings["block"]
    print(f"{len(syncs):,} Syncs, {at_block.full.swaps:,} swaps, {at_block.full.other:,} other changes")
    final_reserves = syncs[-1][2:4] if syncs else reserves
    print(f"Replayed reserves match getReserves() at block {args.to_block}: "
          f"{final_reserves[0]}, {final_reserves[1]}.")
    print()
    print("Each price is the last fully closed Binance one-second candle as of the indicated time.")
    print("As of           band profit    actual fees   profit/fees   arb blocks   block share"
          "    markout*  pool net   markout*/fees")
    for name, r in readings.items():
        print(f"{name:12} {money(r.profit):>13} {money(r.full.fees):>14}"
              f" {share(r.profit, r.full.fees):>13} {r.arb_blocks:>12,}"
              f" {share(r.arb_blocks, args.blocks):>13} {money(r.full.before_fees):>11}"
              f" {money(r.full.pool_net):>9} {share(r.full.before_fees, r.full.fees):>14}")
    print("* Before-fee give-away on actual swaps = actual fees minus signed pool net. Amounts in USDC.")
    print(f"At the block timestamp, {at_block.arb_without_sync:,} profitable blocks had no Sync.")
    markout = at_block.full
    print(f"Lesson 6 values all {markout.swaps:,} swaps at the block timestamp."
          f" Their before-fee give-away was {share(markout.before_fees, markout.fees)} of fees.")
    sigma, dt = block_volatility(timestamps, prices)
    print(f"Block-sampled volatility {sigma:.8f} /sqrt(s), mean interval {dt:.4f} s,"
          f" log half-width {GAMMA:.7f}, model share {model_share(sigma, dt):.2%}.")


if __name__ == "__main__":
    main()
