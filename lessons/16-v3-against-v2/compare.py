"""Compare Uniswap V3 and V2 at one Ethereum block, in USDC per WETH."""

import argparse
from datetime import datetime, timezone
from fractions import Fraction

from chain_state import DEFAULT_BLOCK, SAMPLES, load_snapshot
from sizing import best_size, marginal_rate, round_trip
from v3_math import Pool, Q96, WindowExhausted, quote

# Full route gas after refunds. test/Gas.t.sol, 10,000 USDC at block 19000000.
ROUTE_GAS = {True: 158_592, False: 152_216}
SAMPLE_USDC = 10_000 * 10**6


def units(amount, decimals):
    """Format a token amount without dropping its last unit."""
    whole, remainder = divmod(abs(amount), 10**decimals)
    fraction = f"{remainder:0{decimals}d}".rstrip("0")
    return ("-" if amount < 0 else "") + f"{whole:,}" + (f".{fraction}" if fraction else "")


def quoter_bitmap_count(pool, end_tick):
    """Recount the saved bitmap between the two active ticks as in PF-59."""
    lower, upper = sorted((pool.tick, end_tick))
    spacing = pool.tick_spacing
    # PoolTicksCounter divides signed ticks toward zero.
    first = int(Fraction(lower, spacing))
    last = int(Fraction(upper, spacing))
    if lower != upper and lower % spacing == 0:
        first += 1  # An exactly aligned lower endpoint is excluded in either direction.
    count = 0
    for position in range(first, last + 1):
        word, bit = divmod(position, 256)
        if word not in pool.bitmap:
            raise WindowExhausted(f"bitmap word {word} was not read")
        count += (pool.bitmap[word] >> bit) & 1
    return count


def validate_quotes(pool, rows):
    if [(r["zero_for_one"], r["amount_in"]) for r in rows] != SAMPLES:
        raise ValueError("snapshot does not contain the expected QuoterV2 sample sizes")
    results = []
    crossed = set()
    for row in rows:
        direction, amount = row["zero_for_one"], row["amount_in"]
        result = quote(pool, direction, amount)
        expected = (row["amount_out"], row["sqrt_price_x96"], amount)
        actual = (result.amount_out, result.sqrt_price_x96, result.amount_in_used)
        if expected != actual:
            raise ValueError(f"quote mismatch for {'USDC' if direction else 'WETH'} in {amount}: "
                             f"(out, sqrtPriceX96, spent) = {actual}, expected {expected}")
        count = quoter_bitmap_count(pool, result.tick)
        if count != row["crossings"]:
            raise ValueError(f"bitmap count {count} at input {amount}, QuoterV2 returned {row['crossings']}")
        if result.crossings:
            crossed.add(direction)
        results.append(result)
    if crossed != {True, False}:
        raise ValueError("samples matched, but did not reach an initialized tick in both directions")
    return results


def report(snapshot):
    pool = Pool(**snapshot["pool"])
    results = validate_quotes(pool, snapshot["quotes"])
    reserve0, reserve1 = snapshot["reserve0"], snapshot["reserve1"]
    v2_price = Fraction(reserve0 * 10**12, reserve1)
    v3_price = Fraction(Q96**2 * 10**12, pool.sqrt_price_x96**2)
    base_fee = snapshot["base_fee"]
    timestamp = datetime.fromtimestamp(snapshot["timestamp"], timezone.utc)
    print(f"Block {snapshot['block']} ({timestamp.isoformat()})  {snapshot['block_hash']}")
    print(f"V3 {snapshot['v3_pool']}  sqrtPriceX96 {pool.sqrt_price_x96}, tick {pool.tick}, "
          f"spacing {pool.tick_spacing}, fee {pool.fee}, active liquidity {pool.liquidity}")
    print(f"Bitmap words {sorted(pool.bitmap)}, {len(pool.liquidity_net)} initialized ticks")
    print(f"V2 {snapshot['v2_pair']}  {units(reserve0, 6)} USDC / {units(reserve1, 18)} WETH")
    print(f"USDC per WETH: V3 {float(v3_price):,.6f}, V2 {float(v2_price):,.6f}, "
          f"(V3 / V2 - 1) {float((v3_price / v2_price - 1) * 10_000):+.6f} bps")
    print("\nQuoterV2 matched every output, ending sqrtPriceX96 and bitmap count")
    print("input                         output                    ticks crossed / Quoter count")
    for row, result in zip(snapshot["quotes"], results):
        direction = row["zero_for_one"]
        token_in, token_out = ("USDC", "WETH") if direction else ("WETH", "USDC")
        amount_in = units(row["amount_in"], 6 if direction else 18)
        amount_out = units(result.amount_out, 18 if direction else 6)
        print(f"{amount_in:>12} {token_in}  {amount_out:>24} {token_out}    "
              f"{result.crossings:>3} / {row['crossings']}")

    print(f"\nUSDC -> WETH -> USDC. Base fee {units(base_fee, 9)} gwei, gas valued at the V2 spot.")
    print("Route gas measured for 10,000 USDC at block 19000000.")
    print("No swap earns 0 USDC and uses no gas.")
    v2_revert = "reverts (UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT)"
    for v3_first, gas in ROUTE_GAS.items():
        name = "V3 then V2" if v3_first else "V2 then V3"
        rate = marginal_rate(pool, reserve0, reserve1, v3_first)
        size, gain = best_size(pool, reserve0, reserve1, v3_first)
        # Gas is in wei. Its USDC value uses the reserve ratio at the same block.
        gas_usdc = Fraction(gas * base_fee * reserve0, reserve1 * 10**6)
        net = Fraction(gain, 10**6) - (gas_usdc if size else 0)
        print(f"{name}: marginal return {float(rate):.10f}, input maximizing gross profit "
              f"{units(size, 6)} USDC, gross {units(gain, 6)} USDC, "
              f"estimated net at this input {float(net):,.6f} USDC")
        for neighbor in (size - 1, size + 1):
            if neighbor >= 0:
                out = round_trip(pool, reserve0, reserve1, v3_first, neighbor)
                outcome = v2_revert if out is None else f"gross {units(out - neighbor, 6)} USDC"
                print(f"  neighbor {units(neighbor, 6)} USDC: {outcome}")
        sample_out = round_trip(pool, reserve0, reserve1, v3_first, SAMPLE_USDC)
        if sample_out is None:
            print(f"  10,000 USDC: {v2_revert}")
            continue
        sample_net = Fraction(sample_out - SAMPLE_USDC, 10**6) - gas_usdc
        print(f"  10,000 USDC returns {units(sample_out, 6)} USDC, {gas:,} gas costs "
              f"{float(gas_usdc):,.6f} USDC, net {float(sample_net):,.6f} USDC")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--block", type=int, default=DEFAULT_BLOCK, help="numbered Ethereum block")
    parser.add_argument("--offline", action="store_true", help="rebuild the snapshot from saved RPC replies")
    args = parser.parse_args()
    try:
        report(load_snapshot(args.block, offline=args.offline))
    except (ValueError, RuntimeError, OSError) as error:
        parser.exit(1, f"Block {args.block}: {error}\n")


if __name__ == "__main__":
    main()
