#!/usr/bin/env python3
"""Compare Curve 3pool with Uniswap V2 at either published Ethereum block."""

import argparse
import json
import math
import os
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from curve_math import CurvePool, FEE_DENOMINATOR
from routes import DAI, USDC, V2_FEE_DEN, V2_FEE_NUM, Route, amount_out
from snapshot import BLOCK, BLOCK_HASHES, DECIMALS, RPC, quote_inputs, snapshot

# Both fork tests check these settled gas counts at this block and input.
FORK = json.loads(Path(__file__).with_name("fork-gas.json").read_text())
FORK_INPUT = FORK["inputUsdcUnits"]
FORK_GAS = {True: FORK["curveFirstGas"], False: FORK["v2FirstGas"]}


def decimal(value):
    """Only for display. All quotes, comparisons and search use integers."""
    return Decimal(value.numerator) / Decimal(value.denominator)


def token(raw, decimals=6):
    return format(Decimal(raw).scaleb(-decimals), "f")


def check_quotes(pool, quotes):
    if [tuple(q[:3]) for q in quotes] != list(quote_inputs()):
        raise ValueError("missing or unexpected get_dy sample")
    for i, j, dx, expected in quotes:
        actual = pool.get_dy(i, j, dx)
        if actual != expected:
            raise ValueError(f"get_dy({i}, {j}, {dx}) returned {expected}, Python gave {actual}")


def marginal_prices(pool, dai_reserve, usdc_reserve):
    """Smooth DAI per USDC before fees. PF-120 and the V2 reserve ratio."""
    product_term = Fraction(pool.d**4, 27 * math.prod(pool.xp))
    curve = (pool.ann + product_term / pool.xp[USDC]) / (pool.ann + product_term / pool.xp[DAI])
    v2 = Fraction(dai_reserve * 10**6, usdc_reserve * 10**18)
    return curve, v2


def fee_hurdle(pool):
    """Fee-free gap in basis points needed to break even at the margin."""
    curve_after_fee = Fraction(FEE_DENOMINATOR - pool.fee, FEE_DENOMINATOR)
    after_fees = curve_after_fee * Fraction(V2_FEE_NUM, V2_FEE_DEN)
    return (1 / after_fees - 1) * 10_000


def quote_rates(pool, dai, usdc, size):
    """Average output per whole input token in the report's column order."""
    u, d = size * 10**6, size * 10**18
    return (
        Fraction(pool.get_dy(USDC, DAI, u), d), Fraction(amount_out(u, usdc, dai), d),
        Fraction(pool.get_dy(DAI, USDC, d), u), Fraction(amount_out(d, dai, usdc), u),
    )


def gas_cost(gas, base_fee, usdc_weth):
    """Mark ETH at the pinned reserve ratio. Round up once to a micro-USDC."""
    usdc, weth = usdc_weth
    return (gas * base_fee * usdc + weth - 1) // weth


def report(state):
    if (state["block"], state["block_hash"]) not in BLOCK_HASHES.items():
        raise ValueError("expected a published block number and hash")
    pool = CurvePool(state["balances"], state["amplification"], state["fee"])
    check_quotes(pool, state["quotes"])
    dai, usdc = state["dai_usdc"]
    when = datetime.fromtimestamp(state["timestamp"], timezone.utc)
    print(f"Ethereum block {state['block']} ({when.isoformat()}) {state['block_hash']}")
    balances = ", ".join(token(b, d) for b, d in zip(state["balances"], DECIMALS))
    print(f"3pool balances (DAI, USDC, USDT): {balances}")
    print(f"A = {state['amplification']}, fee = {state['fee']}/{FEE_DENOMINATOR}, D = {pool.d}")
    print(f"V2 reserves = {token(dai, 18)} DAI, {token(usdc)} USDC")
    print(f"All {len(state['quotes'])} get_dy calls matched to the last raw output unit.")

    curve, v2 = marginal_prices(pool, dai, usdc)
    gap_bp = 10_000 * (curve / v2 - 1)
    print(f"Fee-free DAI/USDC: Curve {decimal(curve):.8f}, V2 {decimal(v2):.8f}")
    print(f"Gap {decimal(gap_bp):.5f} bp, fee hurdle {decimal(fee_hurdle(pool)):.5f} bp")
    print("Input tokens      Curve DAI/USDC    V2 DAI/USDC   Curve USDC/DAI    V2 USDC/DAI")
    for size in (1, 1_000, 10_000, 100_000, 1_000_000, 10_000_000, 40_000_000, 100_000_000):
        rates = quote_rates(pool, dai, usdc, size)
        print(f"{size:>12,}" + "".join(f"{decimal(rate):16.8f}" for rate in rates))

    base_fee = state["base_fee"]
    ru, rw = state["usdc_weth"]
    mark = Fraction(ru * 10**12, rw)
    print(f"Base fee {token(base_fee, 9)} gwei, zero tip, 1 ETH marked at {decimal(mark):.8f} USDC.")
    best_gross = 0
    for curve_first, name in ((True, "Curve -> V2"), (False, "V2 -> Curve")):
        route = Route(pool, dai, usdc, curve_first)
        size, profit = route.best()
        best_gross = max(best_gross, profit)
        print(f"{name}: one best input {token(size)} USDC, gross {token(profit)} USDC")
        for x in range(max(0, size - 1), size + 2):
            back = route.output(x)
            if back is None:
                print(f"  input {x} -> reverts (input retained before gas)")
            else:
                print(f"  input {x} -> profit {back - x} (micro-USDC)")
        if state["block"] == FORK["block"]:
            back = route.output(FORK_INPUT)
            gas = FORK_GAS[curve_first]
            cost = gas_cost(gas, base_fee, state["usdc_weth"])
            print(
                f"  Fork at {token(FORK_INPUT)} USDC: returned {token(back)}, "
                f"gas {gas} = {token(cost)} USDC, net {token(back - FORK_INPUT - cost)} USDC"
            )
    # PF-121: allow the maximum refund even on the intrinsic base alone.
    minimum_cost = Fraction(16_800 * base_fee * ru, rw)
    if best_gross < minimum_cost:
        print(
            f"Even the gas lower bound costs {decimal(minimum_cost / 10**6):.6f} USDC. "
            "Keeping the USDC gives the best net profit (0 USDC)."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--block", type=int, choices=BLOCK_HASHES, default=BLOCK,
        help="published comparison block (default: %(default)s)",
    )
    parser.add_argument("--offline", action="store_true", help="rebuild from the saved RPC replies")
    args = parser.parse_args()
    state = snapshot(url=os.environ.get("RPC_URL", RPC), offline=args.offline, block=args.block)
    report(state)


if __name__ == "__main__":
    main()
