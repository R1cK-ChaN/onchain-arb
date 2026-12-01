import argparse
from math import log10
from pathlib import Path


# README.md, "Observed at block 26527857". The three integer gains in the
# method table are expressed here in wei. The text gives the rounded-up bound.
BLOCK = 26_527_857
UPPER_WEI = 49_718_122_231_895
ROUTE_GAINS_WEI = (
    ("Best single cycle", 24_954_763_287_748),
    ("Greedy cycles", 49_214_309_616_019),
    ("Joint integer replay", 49_718_122_220_865),
)


def shortfall_position(wei):
    # Spread 1,000 to 100 trillion wei across the width of the axis.
    return 20 + (log10(wei) - 3) * 320 / 11


def route_shortfalls(block=BLOCK, upper_wei=UPPER_WEI, route_gains=ROUTE_GAINS_WEI):
    title = "Shortfalls from the upper bound"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="267" viewBox="0 0 360 267"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each dot shows how far a route's gross WETH gain fell short of the same upper bound. Farther left is closer to the bound.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Before gas at block {block:,}</text>
  <text x="12" y="70">Upper bound of {upper_wei:,} wei</text>"""]

    for row, (route, gain) in enumerate(route_gains):
        y = 112 + row * 46
        shortfall = upper_wei - gain
        parts.append(f'  <text x="12" y="{y - 10}">{route}</text>')
        parts.append(f'  <text x="348" y="{y - 10}" text-anchor="end">{shortfall:,} wei</text>')
        parts.append(f'  <path d="M20 {y}h320" stroke="currentColor" stroke-opacity=".45"/>')
        parts.append(f'  <circle cx="{shortfall_position(shortfall):.2f}" cy="{y}" r="5" fill="#168579"/>')

    parts.append('  <path d="M20 220h320" stroke="currentColor"/>')
    for wei, label in ((10**3, "1k"), (10**6, "1M"), (10**9, "1B"), (10**12, "1T"), (10**14, "100T")):
        x = shortfall_position(wei)
        parts.append(f'  <path d="M{x:g} 220v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:g}" y="239" text-anchor="middle">{label}</text>')
    parts.append('  <text x="180" y="261" text-anchor="middle">Shortfall from the bound (wei, log scale)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def measured_shortfalls(block, upper, single, greedy, joint):
    return route_shortfalls(block, upper, (
        ("Best single cycle", single), ("Greedy cycles", greedy), ("Joint integer replay", joint),
    ))


def from_evidence(rpc_url):
    from baselines import cycle_baselines
    from prices import solve, upper_wei
    from replay import integer_route
    from snapshot import WETH, filter_pools, load_snapshot

    snapshot = load_snapshot(BLOCK, rpc_url=rpc_url, offline=True)
    pools, _ = filter_pools(snapshot["pools"], snapshot["timestamp"])
    cycles = cycle_baselines(pools, WETH)
    solution = solve(pools, WETH)
    upper = upper_wei(pools, solution.prices)
    _, _, net, _ = integer_route(pools, solution, WETH)
    return measured_shortfalls(BLOCK, upper, cycles.best_profit, cycles.greedy_profit, net[WETH])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Draw the three published route shortfalls.")
    parser.add_argument("--offline", action="store_true", help="recompute the figure from raw RPC evidence")
    parser.add_argument("--rpc-url", help="provider whose saved replies to use with --offline")
    parser.add_argument("--output", type=Path, help="destination SVG")
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent / ("data" if args.offline else "figures")
    filename = "replayed-route-shortfalls.svg" if args.offline else "route-shortfalls.svg"
    path = args.output or directory / filename
    svg = from_evidence(args.rpc_url) if args.offline else route_shortfalls()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(svg.encode("utf-8"))
