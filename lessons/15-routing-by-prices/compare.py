"""Compare each published measurement with the router on the same pinned reserves."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile
from types import ModuleType
from unittest.mock import patch

from baselines import cycle_baselines, simple_cycles
from figures import measured_shortfalls
from prices import solve, upper_wei
from replay import integer_route
from revv import ADDRESS as REVV, read_metadata
from routing import weth
from snapshot import DATA_DIR, WETH, filter_pools, load_snapshot

BLOCK = 26_527_857
PREVIOUS_BLOCK = 26_527_474
PREVIOUS_COMMIT = "bcd9557d40d5dcd6e0ad4c08b26117fb8bab7c18"
PREVIOUS_SOURCES = {
    "baselines": "6ff751b0bbeae3f162ee9fb7854e0a06c4efe622996a00df76eaf5574570db9b",
    "prices": "b3a735049cb04a5cf96d5bdf718bc6c6b950768cb973086b7e262efd6dc21a0c",
    "replay": "7cd2a90f15d4a94de0c0a72447c8228c92f0e9de8fdadba4fcb467a4c34c9748",
}


def previous_gains(pools, offline, data_dir=DATA_DIR):
    """Load the three old modules together so their imports use the same revision."""
    directory = data_dir / f"router-{PREVIOUS_COMMIT[:7]}"
    modules = {name: ModuleType(name) for name in PREVIOUS_SOURCES}
    with patch.dict(sys.modules, modules):
        for name, digest in PREVIOUS_SOURCES.items():
            path = directory / f"{name}.py"
            if path.exists() or offline:
                source = path.read_bytes()
            else:
                object_name = f"{PREVIOUS_COMMIT}:lessons/15-routing-by-prices/{name}.py"
                source = subprocess.check_output(
                    ["git", "--no-optional-locks", "show", object_name], cwd=Path(__file__).parent
                )
            if sha256(source).hexdigest() != digest:
                raise ValueError(f"Earlier router source differs from {PREVIOUS_COMMIT}: {path.name}")
            if not path.exists():
                directory.mkdir(parents=True, exist_ok=True)
                with NamedTemporaryFile(dir=directory, delete=False) as output:
                    output.write(source)
                Path(output.name).replace(path)
            # Execute exactly the verified bytes, including the old module dependencies.
            exec(compile(source, str(path), "exec"), vars(modules[name]))
        cycles = modules["baselines"].cycle_baselines(pools, WETH)
        solution = modules["prices"].solve(pools, WETH)
        _, _, net, _ = modules["replay"].integer_route(pools, solution, WETH)
        return cycles.greedy_profit, net[WETH]


def fixture_rows():
    pools = [
        dict(address="buy", token0="W", token1="A", r0=1_000_000, r1=2_000_000),
        dict(address="sell1", token0="A", token1="W", r0=1_000_000, r1=1_000_000),
        dict(address="sell2", token0="A", token1="W", r0=1_000_000, r1=1_000_000),
    ]
    cycles = cycle_baselines(pools, "W")
    swaps, _, net, _ = integer_route(pools, solve(pools, "W"), "W")
    return [
        ("Fixture single gain (raw W)", 56_306, cycles.best_profit),
        ("Fixture greedy gain (raw W)", 83_851, cycles.greedy_profit),
        ("Fixture joint purchases (raw A)", [340_654], [s.amount_out for s in swaps if s.token_out == "A"]),
        ("Fixture joint sales (raw A)", [170_327, 170_327], [s.amount_in for s in swaps if s.token_in == "A"]),
        ("Fixture joint gain (raw W)", 84_416, net["W"]),
    ]


def token_units(amount, decimals):
    whole, fraction = divmod(amount, 10**decimals)
    return f"{whole}.{fraction:0{decimals}d}" if decimals else str(whole)


def main_block_rows(snapshot, pools, excluded, old_gain, metadata, figure_path):
    cycles = cycle_baselines(pools, WETH)
    solution = solve(pools, WETH)
    upper = upper_wei(pools, solution.prices)
    ordered, upfront, net, _ = integer_route(pools, solution, WETH)
    gain = net[WETH]
    if gain > upper:
        raise ArithmeticError("integer profit exceeded the dual bound")

    steps = cycles.steps
    touched = Counter(address for step in steps for address in step.pools)
    round_gaps = [step.upper - step.profit for step in steps]
    hops = list(map(len, simple_cycles(pools, WETH)))
    tokens = {p[key] for p in pools for key in ("token0", "token1")}
    dust = {t: n for t, n in net.items() if t != WETH and n}
    dust_value = sum(solution.prices[t] * n for t, n in dust.items())

    # Each greedy cycle ends in WETH, so its final pool identifies a sale into WETH.
    by_address = {p["address"]: p for p in pools}
    revv_exits = [s.pools[-1] for s in steps
                  if REVV in (by_address[s.pools[-1]]["token0"], by_address[s.pools[-1]]["token1"])]
    symbol, decimals = metadata
    purchases = sorted(s.amount_out for s in ordered if s.token_out == REVV)
    sales = [s for s in ordered if s.token_in == REVV and s.token_out == WETH]

    svg = measured_shortfalls(snapshot["block"], upper, cycles.best_profit, cycles.greedy_profit, gain).encode()
    if figure_path is not None:
        figure_path.write_bytes(svg)
    published_figure = Path(__file__).parent / "figures" / "route-shortfalls.svg"

    return [
        ("Block", BLOCK, snapshot["block"]),
        ("Block UTC", "2026-11-30 11:41:11", block_time(snapshot)),
        ("Block hash", "0x07cf80d5233e0ef500407fa859f55b56e4a677d8186902191240285592fbcff4", snapshot["hash"]),
        ("Venues", 2, len({p["venue"] for p in snapshot["pools"]})),
        ("SushiSwap pairs", 4843, snapshot["sushi_count"]),
        ("Distinct pools read", 6778, len({p["address"] for p in snapshot["pools"]})),
        ("Pool-discovery Multicall3 batches", 93, snapshot["multicall_batches"]),
        ("Empty pools", 146, excluded["empty"]),
        ("Stale pools", 4411, excluded["stale"]),
        ("Pools without reference", 374, excluded["unpriced"]),
        ("Shallow pools", 1382, excluded["shallow"]),
        ("Retained pools", 465, len(pools)),
        ("Retained tokens", 376, len(tokens)),
        ("Single gain (WETH)", "0.000024954763287748", weth(cycles.best_profit)),
        ("Single pools", 3, len(steps[0].pools) if steps else 0),
        ("Single shortfall (wei)", 24_763_358_944_147, upper - cycles.best_profit),
        ("Greedy gain (WETH)", "0.000049214309616019", weth(cycles.greedy_profit)),
        ("Greedy distinct pools", 24, len(touched)),
        ("Greedy shortfall (wei)", 503_812_615_876, upper - cycles.greedy_profit),
        ("Continuous gain (WETH)", "0.000049718122231894638", weth(solution.net[WETH], 21)),
        ("Continuous active pools", 26, len(solution.trades)),
        ("Joint integer gain (WETH)", "0.000049718122220865", weth(gain)),
        ("Joint distinct pools", 26, len({s.pool for s in ordered})),
        ("Joint shortfall (wei)", 11_030, upper - gain),
        ("Directed simple WETH cycles", 3096, cycles.cycle_count),
        ("Cycle length range (hops)", [2, 10], [min(hops), max(hops)] if hops else []),
        ("Single starting WETH", "0.004223953820444181", weth(steps[0].amount_in) if steps else "none"),
        ("Greedy swaps", 32, sum(touched.values())),
        ("Greedy rounds", 10, len(steps)),
        ("Greedy pools used more than once", 4, sum(count > 1 for count in touched.values())),
        ("Greedy rounds attaining upper bound", 9, round_gaps.count(0)),
        ("Greedy round six shortfall (wei)", 378_138_555, round_gaps[5] if len(steps) >= 6 else "none"),
        ("Remaining simple WETH-cycle bound (wei)", 0, cycles.remaining_upper),
        ("Solver sweeps", 1573, solution.iterations),
        ("Non-WETH imbalance (wei)", "9.868e-9", f"{solution.residual:.4g}"),
        ("Whole-graph upper bound (wei)", 49_718_122_231_895, upper),
        ("Non-WETH balances", 6, len(dust)),
        ("Value of non-WETH balances (wei)", "3.1055", f"{dust_value:.4f}"),
        ("Greedy share of upper bound (%)", "98.98666", f"{Decimal(cycles.greedy_profit) * 100 / upper:.5f}"),
        ("Exit token symbol", "REVV", symbol),
        ("Exit token decimals", 18, decimals),
        ("Greedy REVV sales into WETH", 2, len(revv_exits)),
        ("Distinct greedy REVV exit pools", 1, len(set(revv_exits))),
        ("Joint REVV purchases", ["46760.208037329116828034", "71519.761419691302597966"],
         [token_units(n, decimals) for n in purchases]),
        ("Joint REVV sold into WETH", ["118279.969457020419426000"], [token_units(s.amount_in, decimals) for s in sales]),
        ("Joint WETH from REVV sale", ["0.005013974976735287"], [weth(s.amount_out) for s in sales]),
        ("Joint advantage over greedy (wei)", 503_812_604_846, gain - cycles.greedy_profit),
        ("Earlier router on these reserves (wei)", 49_718_122_220_865, old_gain),
        ("Joint swaps", 26, len(ordered)),
        ("Upfront WETH", "0.004964256854514422", weth(upfront.get(WETH, 0))),
        ("Other tokens needed upfront", 0, len(set(upfront) - {WETH})),
        ("Published SVG equals measured SVG", True, published_figure.read_bytes() == svg),
        *fixture_rows(),
    ]


def block_time(snapshot):
    return datetime.fromtimestamp(snapshot["timestamp"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--block", type=int, choices=(BLOCK, PREVIOUS_BLOCK), required=True)
    parser.add_argument("--rpc-url", help="free public Ethereum RPC endpoint")
    parser.add_argument("--offline", action="store_true", help="require saved raw evidence and earlier router files")
    parser.add_argument("--figure-output", type=Path, help="write the measured SVG for the main block to this path")
    args = parser.parse_args()
    if args.figure_output and args.block != BLOCK:
        parser.error(f"--figure-output requires block {BLOCK}")
    snapshot = load_snapshot(args.block, rpc_url=args.rpc_url, offline=args.offline)
    pools, excluded = filter_pools(snapshot["pools"], snapshot["timestamp"])
    old_greedy, old_gain = previous_gains(pools, args.offline)

    if args.block == PREVIOUS_BLOCK:
        # The older README supplies the height, header and gains behind the cited advantage.
        rows = [
            ("Earlier block", PREVIOUS_BLOCK, snapshot["block"]),
            ("Earlier block UTC", "2026-11-30 10:24:23", block_time(snapshot)),
            ("Earlier block hash", "0x5a6abff96178e39c3cd1ca759b1a7788df1a864eb7e98aef18690857152e2e02", snapshot["hash"]),
            ("Earlier greedy gain (wei)", 43_366_379_801_771, old_greedy),
            ("Earlier joint gain (wei)", 43_582_551_672_504, old_gain),
            ("Earlier joint advantage over greedy (wei)", 216_171_870_733, old_gain - old_greedy),
        ]
    else:
        metadata = read_metadata(args.block, rpc_url=args.rpc_url, offline=args.offline)
        rows = main_block_rows(snapshot, pools, excluded, old_gain, metadata, args.figure_output)
    print("measurement\tpublished\trerun")
    for label, expected, actual in rows:
        print(label, expected, actual, sep="\t")
    return int(any(expected != actual for _, expected, actual in rows))


if __name__ == "__main__":
    sys.exit(main())
