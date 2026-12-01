"""Compare the published measurements and both SVGs with the evidence for block 19000000."""

import argparse
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from chain_state import DEFAULT_BLOCK, load_snapshot
from compare import SAMPLE_USDC, quoter_bitmap_count
from figures import round_trip_losses, tick_crossings
from sizing import best_size, marginal_rate, round_trip, v2_output
from v3_math import Pool, Q96, amount0_delta, quote


CHAIN = "data/chain-19000000/"
FORK = "data/fork-19000000/"
CHAIN_AND_FORK = CHAIN + " + " + FORK
BLOCK_HASH = "0xcf384012b91b081230cdf17a3f7dd370d8e67056058af6b272b3d54aa2714fac"
FIGURES = Path(__file__).resolve().parent / "figures"

# README quote table in raw units. The exact ending prices are also published in test_compare.py.
# Input, output, swap crossings, QuoterV2 count, ending sqrtPriceX96.
PUBLISHED_QUOTES = (
    ("100 USDC", True, 100_000_000, 38_975_226_733_106_716, 0, 0, 1564524868289126213119555178170422),
    ("10,000 USDC", True, 10_000_000_000, 3_897_453_410_145_418_127, 0, 0, 1564497065001351229941670558474176),
    ("1,000,000 USDC", True, 10**12, 389_052_783_850_653_038_326, 3, 4, 1561713302716423052047423364969042),
    ("0.1 WETH", False, 10**17, 256_316_561, 0, 0, 1564525869351688824116344830726408),
    ("10 WETH", False, 10**19, 25_630_488_091, 0, 0, 1564597170758518224584839711954885),
    ("500 WETH", False, 500 * 10**18, 1_278_644_261_570, 5, 5, 1568120922125224867949272958824683),
)


def fixed(value, places):
    """Round a rational display value to the publication's precision."""
    scale = 10**places
    rounded = round(value * scale)
    whole, part = divmod(abs(rounded), scale)
    sign = "-" if rounded < 0 else ""
    return f"{sign}{whole}.{part:0{places}d}"


def figure_hashes(name, generated):
    return (sha256((FIGURES / name).read_bytes()).hexdigest(),
            sha256(generated.encode("utf-8")).hexdigest())


def comparisons(snapshot, fork=None):
    """Yield (measurement, published, rerun, evidence), including differences."""
    pool = Pool(**snapshot["pool"])
    block = snapshot["block"]
    reserves = snapshot["reserve0"], snapshot["reserve1"]
    reserve0, reserve1 = reserves
    timestamp = datetime.fromtimestamp(snapshot["timestamp"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    yield "block", DEFAULT_BLOCK, block, CHAIN
    yield "timestamp", "2024-01-13 19:17:23 UTC", timestamp, CHAIN
    yield "block hash", BLOCK_HASH, snapshot["block_hash"], CHAIN
    yield "V3 starting tick", 197825, pool.tick, CHAIN
    yield "V3 starting sqrtPriceX96", 1564525149135458224111612559198848, pool.sqrt_price_x96, CHAIN
    yield "V3 active liquidity", 10995107450860422904, pool.liquidity, CHAIN
    yield "V3 tick spacing", 10, pool.tick_spacing, CHAIN
    yield "V3 fee (millionths)", 500, pool.fee, CHAIN
    yield "bitmap word indices", [77], sorted(pool.bitmap), CHAIN
    yield "initialized bits in word 77", 229, bin(pool.bitmap.get(77, 0)).count("1"), CHAIN
    yield "V2 reserve (micro-USDC)", 49_422_826_860_781, reserve0, CHAIN
    yield "V2 reserve (wei WETH)", 19_269_716_861_587_999_119_523, reserve1, CHAIN
    yield "base fee (wei/gas)", 20_065_519_804, snapshot["base_fee"], CHAIN

    quoter_rows = snapshot["quotes"]
    yield "QuoterV2 sample count", 6, len(quoter_rows), CHAIN
    for published, row in zip(PUBLISHED_QUOTES, quoter_rows):
        label, direction, amount, out, crossings, count, end = published
        result = quote(pool, row["zero_for_one"], row["amount_in"])
        observed_input = row["zero_for_one"], row["amount_in"]
        yield f"{label}: input direction and raw amount", (direction, amount), observed_input, CHAIN
        yield f"{label}: raw input spent", amount, result.amount_in_used, CHAIN
        yield f"{label}: Python output (raw)", out, result.amount_out, CHAIN
        yield f"{label}: QuoterV2 output (raw)", out, row["amount_out"], CHAIN
        yield f"{label}: Python end sqrtPriceX96", end, result.sqrt_price_x96, CHAIN
        yield f"{label}: QuoterV2 end sqrtPriceX96", end, row["sqrt_price_x96"], CHAIN
        yield f"{label}: swap crossings", crossings, result.crossings, CHAIN
        yield f"{label}: bitmap count", count, quoter_bitmap_count(pool, result.tick), CHAIN
        yield f"{label}: QuoterV2 count", count, row["crossings"], CHAIN

    steps = []
    million = 10**12
    large_swap = quote(pool, True, million, steps=steps)
    crossed = tuple(step.boundary for step in steps if step.crossed)
    yield "1,000,000 USDC: ticks crossed in order", (197810, 197800, 197790), crossed, CHAIN
    yield "first step spent (micro-USDC)", 421_077_147_994, steps[0].spent, CHAIN
    yield "first step change in active liquidity", -52_082_031_549_805_609, steps[0].liquidity_change, CHAIN
    yield "last step spent (micro-USDC)", 24_060_107_908, steps[-1].spent, CHAIN
    yield "last target tick", 197780, steps[-1].boundary, CHAIN
    yield "last target was crossed", False, steps[-1].crossed, CHAIN
    yield "last active tick", 197789, large_swap.tick, CHAIN
    tick_svg = tick_crossings(block=block, amount=million // 10**6, start=pool.tick,
                              crossed=crossed, end=large_swap.tick, next_boundary=steps[-1].boundary)
    yield "tick-crossings.svg (SHA-256)", *figure_hashes("tick-crossings.svg", tick_svg), CHAIN

    v2_price = Fraction(reserve0 * 10**12, reserve1)
    v3_price = Fraction(Q96**2 * 10**12, pool.sqrt_price_x96**2)
    yield "V3 spot (USDC/WETH)", "2564.449021", fixed(v3_price, 6), CHAIN
    yield "V2 spot (USDC/WETH)", "2564.792582", fixed(v2_price, 6), CHAIN
    yield "spot gap (bps)", "-1.339525", fixed((v3_price / v2_price - 1) * 10_000, 6), CHAIN

    dust = quote(pool, True, 1)
    net = amount0_delta(dust.sqrt_price_x96, pool.sqrt_price_x96, pool.liquidity, True)
    yield "one micro-USDC V3 first: fee (micro-USDC)", 1, dust.amount_in_used - net, CHAIN
    yield "one micro-USDC V3 first: WETH received (wei)", 0, dust.amount_out, CHAIN
    yield "one micro-USDC V2 first: positive WETH output", True, int(v2_output(1, *reserves)) > 0, CHAIN
    yield "one micro-USDC V3 first: V2 output would revert", True, round_trip(pool, *reserves, True, 1) is None, CHAIN
    yield "one micro-USDC V2 first: USDC returned (raw)", 0, round_trip(pool, *reserves, False, 1), CHAIN

    routes = (
        ("V3 then V2", True, "0.9966350017", 9_964_161_830, -35_838_170,
         "test_V3ThenV2", 158592, "8.161762", "-43.999932"),
        ("V2 then V3", False, "0.9963680161", 9_961_492_385, -38_507_615,
         "test_V2ThenV3", 152216, "7.833628", "-46.341243"),
    )
    costs = []
    for name, v3_first, rate, out, gain, test, published_gas, cost, net_gain in routes:
        yield f"{name}: starting rate", rate, fixed(marginal_rate(pool, *reserves, v3_first), 10), CHAIN
        optimum = best_size(pool, *reserves, v3_first)
        yield f"{name}: optimal input and gross gain (micro-USDC)", (0, 0), optimum, CHAIN
        returned = round_trip(pool, *reserves, v3_first, SAMPLE_USDC)
        yield f"{name}: 10,000 USDC returned (micro-USDC)", out, returned, CHAIN
        yield f"{name}: 10,000 USDC gross gain (micro-USDC)", gain, returned - SAMPLE_USDC, CHAIN
        if fork is not None:
            gas = fork[test]["gas"]
            gas_usdc = Fraction(gas * snapshot["base_fee"] * reserve0, reserve1 * 10**6)
            gross_usdc = Fraction(returned - SAMPLE_USDC, 10**6)
            yield f"{name}: fork USDC returned (raw)", out, fork[test]["amount_out"], FORK
            yield f"{name}: gas after refunds", published_gas, gas, FORK
            yield f"{name}: gas cost (USDC)", cost, fixed(gas_usdc, 6), CHAIN_AND_FORK
            yield f"{name}: net gain (USDC)", net_gain, fixed(gross_usdc - gas_usdc, 6), CHAIN_AND_FORK
            costs.append((name, SAMPLE_USDC - returned, round(gas_usdc * 10**6)))

    if fork is not None:
        for label, test, gas, out in (
            ("10,000 USDC", "test_V3Hop", 128448, 3_897_453_410_145_418_127),
            ("1,000,000 USDC", "test_V3HopCrossing", 206314, 389_052_783_850_653_038_326),
        ):
            yield f"{label} V3 only: gas", gas, fork[test]["gas"], FORK
            yield f"{label} V3 only: WETH returned (wei)", out, fork[test]["amount_out"], FORK
        for test, balance_change in (("test_OneMicroV3ThenV2RevertsAndRestoresUsdc", 0),
                                     ("test_OneMicroV2ThenV3ReturnsZero", -1)):
            trace = fork[test]
            yield test, "Success", trace["status"], FORK
            change = trace["balance_after"] - trace["balance_before"]
            yield f"{test}: balance change (micro-USDC)", balance_change, change, FORK
        forward = fork["test_OneMicroV3ThenV2RevertsAndRestoresUsdc"]
        reverse = fork["test_OneMicroV2ThenV3ReturnsZero"]
        yield "one micro-USDC V3 first: fork V3 deltas", (1, 0), (forward["v3_delta0"], forward["v3_delta1"]), FORK
        reason = "UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT"
        yield "one micro-USDC V3 first: fork revert reason", reason, forward["revert_reason"], FORK
        yield "one micro-USDC V2 first: fork delivered WETH", True, reverse["v2_weth_out"] > 0, FORK
        yield "one micro-USDC V2 first: fork V3 USDC output", 0, -reverse["v3_delta0"], FORK
        losses_svg = round_trip_losses(block=block, amount=SAMPLE_USDC // 10**6, costs=costs)
        yield "round-trip-losses.svg (SHA-256)", *figure_hashes("round-trip-losses.svg", losses_svg), CHAIN_AND_FORK


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="use only saved chain reads")
    parser.add_argument("--chain-only", action="store_true", help="omit all comparisons that need the Foundry run")
    args = parser.parse_args()
    snapshot = load_snapshot(DEFAULT_BLOCK, offline=args.offline)
    fork = None
    if not args.chain_only:
        from fork_results import load_fork_results
        fork = load_fork_results()
    print("measurement\tpublished\trerun\tstatus\tevidence")
    differences = 0
    for label, published, actual, source in comparisons(snapshot, fork):
        same = actual == published
        differences += not same
        print(label, published, actual, "match" if same else "DIFFERS", source, sep="\t")
    return int(bool(differences))


if __name__ == "__main__":
    raise SystemExit(main())
