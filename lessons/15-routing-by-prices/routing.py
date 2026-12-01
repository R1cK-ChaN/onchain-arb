"""Compare simple cycles and price-based routing on one Ethereum reserve snapshot."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from baselines import EnumerationLimit, cycle_baselines
from prices import solve, upper_wei
from replay import integer_route
from snapshot import WEI, WETH, filter_pools, load_snapshot, write_json


def weth(amount, places=18):
    return f"{Decimal(amount) / WEI:.{places}f}"


def report_cycles(pools, max_hops):
    try:
        cycles = cycle_baselines(pools, WETH, max_hops)
    except EnumerationLimit as error:
        print(f"Cycle comparison incomplete because {error}. A smaller --max-hops limits the search.")
        return
    limit = "all lengths" if max_hops is None else f"up to {max_hops} hops"
    print(f"\n{cycles.cycle_count:,} directed simple WETH cycles ({limit})")
    print(f"Single cycle      {weth(cycles.best_profit)} WETH "
          f"(at most {cycles.best_upper - cycles.best_profit:,} wei below best)")
    touched = {address for step in cycles.steps for address in step.pools}
    print(f"Greedy cycles     {weth(cycles.greedy_profit)} WETH "
          f"({len(cycles.steps)} rounds, {len(touched)} distinct pools)")
    print(f"Max gap to best choice in any round <= {cycles.max_step_gap:,} wei, "
          f"remaining simple WETH-cycle gain ({limit}) <= {cycles.remaining_upper:,} wei")


def report(snapshot, max_hops, show_trades):
    pools, excluded = filter_pools(snapshot["pools"], snapshot["timestamp"])
    time = datetime.fromtimestamp(snapshot["timestamp"], timezone.utc)
    print(f'Block {snapshot["block"]} · {time:%Y-%m-%d %H:%M:%S} UTC · {snapshot["hash"]}')
    total = len(snapshot["pools"])
    tokens = {p[key] for p in pools for key in ("token0", "token1")}
    print(f'{snapshot["sushi_count"]:,} Sushi pairs, {total:,} pools read across both factories '
          f'in {snapshot["multicall_batches"]:,} Multicall3 batches')
    print(f'Removed {excluded["empty"]:,} empty, {excluded["stale"]:,} older than 30 days, '
          f'{excluded["unpriced"]:,} without depth references, {excluded["shallow"]:,} below 1 WETH')
    print(f"Retained {len(pools):,} pools and {len(tokens):,} tokens")
    report_cycles(pools, max_hops)

    solution = solve(pools, WETH)
    upper = upper_wei(pools, solution.prices)
    print(f"\nPrice solution    {weth(solution.net[WETH], 21)} WETH (continuous, "
          f"{solution.iterations:,} sweeps, {len(solution.trades)} active pools)")
    print(f"Non-WETH imbalance at solved prices {solution.residual:.4g} wei")
    print(f"Whole-graph upper {weth(upper)} WETH (rounded up)")

    ordered, upfront, net, note = integer_route(pools, solution, WETH)
    if net[WETH] > upper:
        raise ArithmeticError("integer profit exceeded the dual bound")
    if note:
        print(note)
    print(f"Integer replay    {weth(net[WETH])} WETH ({len(ordered)} distinct pools)")
    print(f"Upper bound minus replay {upper - net[WETH]:,} wei")
    for token, value in sorted(upfront.items()):
        print(f"Starting inventory {weth(value)} WETH" if token == WETH
              else f"Starting inventory {value} raw units of {token}")
    dust = {t: v for t, v in net.items() if t != WETH and v}
    marked = sum(solution.prices[t] * v for t, v in dust.items())
    print(f"Left over in {len(dust)} other tokens, valued at {marked:.4f} wei at solved prices")
    if show_trades:
        print("\nInteger replay in funding order (amounts in smallest units)")
        for i, swap in enumerate(ordered, 1):
            print(f"{i:2}. {swap.pool}  {swap.amount_in} {swap.token_in} -> "
                  f"{swap.amount_out} {swap.token_out}")
        for token, value in sorted(dust.items()):
            print(f"Remaining {value} {token}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--block", type=int, help="use this block (default: latest finalized block)")
    parser.add_argument("--rpc-url", help="free Ethereum RPC endpoint (default: RPC_URL or PublicNode)")
    parser.add_argument("--offline", action="store_true", help="rebuild from the saved provider replies")
    parser.add_argument("--max-hops", type=int, help="cap only the simple-cycle benchmarks")
    parser.add_argument("--pools-output", type=Path, metavar="FILE", help="write the rebuilt pool snapshot as JSON")
    parser.add_argument("--show-trades", action="store_true", help="print the ordered integer swaps")
    args = parser.parse_args()
    if args.max_hops is not None and args.max_hops < 2:
        parser.error("--max-hops must be at least two")
    if args.offline and args.block is None:
        parser.error("--offline requires --block to select the recorded evidence")
    snapshot = load_snapshot(args.block, rpc_url=args.rpc_url, offline=args.offline)
    if args.pools_output:
        write_json(args.pools_output, snapshot)
    report(snapshot, args.max_hops, args.show_trades)


if __name__ == "__main__":
    main()
