#!/usr/bin/env python3
"""Compare a block-opening arbitrage trade with the markout of actual swaps."""

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction

from band import FEE_DEN, FEE_FACTOR, WETH_UNIT, band_edge_trade
from data_source import FIRST_BLOCK, LAST_BLOCK, load_window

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

    def record(self, usdc, weth, price):
        """Value one observed reserve change with lesson 6's signs and rounding."""
        if usdc * weth >= 0:
            self.other += 1
            return
        self.swaps += 1
        self.pool_net += usdc + weth * price // WETH_UNIT
        if usdc > 0:
            self.fees += usdc * FEE_NUM // FEE_DEN
        else:
            self.fees += (weth * FEE_NUM // FEE_DEN) * price // WETH_UNIT


@dataclass
class Reading:
    profit: Fraction = Fraction(0)
    arb_blocks: int = 0
    arb_without_sync: int = 0
    full: Markout = field(default_factory=Markout)
    lesson6: Markout = field(default_factory=Markout)


def compare(initial_reserves, timestamps, syncs, prices):
    """timestamps includes the parent. syncs contains only in-window events."""
    by_block = defaultdict(list)
    for block, _, usdc, weth in sorted(syncs):
        by_block[block].append((usdc, weth))

    readings = {name: Reading() for name in ("parent", "block", "1s later")}
    reserves = initial_reserves
    seen_sync = False
    for block in range(min(timestamps) + 1, max(timestamps) + 1):
        seconds = {
            "parent": timestamps[block - 1],
            "block": timestamps[block],
            "1s later": timestamps[block] + 1,
        }
        changes = by_block.get(block, ())
        for name, totals in readings.items():
            trade = band_edge_trade(*reserves, prices[seconds[name]])
            if trade is not None:
                totals.profit += trade.profit
                totals.arb_blocks += 1
                if not changes:
                    totals.arb_without_sync += 1

        # Only observed Syncs advance the pool. Each delta uses the preceding
        # Sync, even when several events occur in the same block (PF-5).
        for after in changes:
            usdc, weth = after[0] - reserves[0], after[1] - reserves[1]
            for name, totals in readings.items():
                price = prices[seconds[name]]
                totals.full.record(usdc, weth, price)
                if seen_sync:  # Lesson 6 starts its deltas at the first Sync.
                    totals.lesson6.record(usdc, weth, price)
            reserves = after
            seen_sync = True
    return readings


def block_volatility(timestamps, prices):
    """Realized log-price volatility per sqrt(second) and mean block interval."""
    first, last = min(timestamps), max(timestamps)
    elapsed = timestamps[last] - timestamps[first]
    squared_returns = Decimal(0)
    previous = prices[timestamps[first]]
    for block in range(first + 1, last + 1):
        current = prices[timestamps[block]]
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
    parser.add_argument("--offline", action="store_true", help="use only previously cached data")
    args = parser.parse_args()
    first = args.to_block - args.blocks + 1
    if args.blocks < 1 or first < 1:
        parser.error("the window must contain at least one block and have a parent")

    try:
        reserves, timestamps, syncs, prices = load_window(first, args.to_block, offline=args.offline)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    readings = compare(reserves, timestamps, syncs, prices)
    print(f"Uniswap V2 WETH/USDC, blocks {first}..{args.to_block} ({args.blocks:,} blocks)")
    print(f"UTC {utc(timestamps[first])} to {utc(timestamps[args.to_block])}")
    at_block = readings["block"]
    print(f"{len(syncs):,} Syncs, {at_block.full.swaps:,} swaps, {at_block.full.other:,} other changes")
    print()
    print("Binance close   band profit    actual fees   profit/fees   arb blocks   block share"
          "    markout*    LP net   markout*/fees")
    for name, r in readings.items():
        print(f"{name:12} {money(r.profit):>13} {money(r.full.fees):>14}"
              f" {share(r.profit, r.full.fees):>13} {r.arb_blocks:>12,}"
              f" {share(r.arb_blocks, args.blocks):>13} {money(r.full.before_fees):>11}"
              f" {money(r.full.pool_net):>9} {share(r.full.before_fees, r.full.fees):>14}")
    print("* Before-fee give-away on actual swaps = actual fees minus signed LP net. Amounts in USDC.")
    print(f"At the block timestamp, {at_block.arb_without_sync:,} profitable blocks had no Sync.")
    legacy = at_block.lesson6
    print(f"Lesson 6's first-Sync baseline: {legacy.swaps:,} swaps, {legacy.other:,} other changes,"
          f" {money(legacy.fees)} fees, {money(legacy.before_fees)} before fees,"
          f" {money(legacy.pool_net)} LP net, {share(legacy.before_fees, legacy.fees)} of fees.")
    sigma, dt = block_volatility(timestamps, prices)
    print(f"Block-sampled volatility {sigma:.8f} /sqrt(s), mean interval {dt:.4f} s,"
          f" log half-width {GAMMA:.7f}, model share {model_share(sigma, dt):.2%}.")


if __name__ == "__main__":
    main()
