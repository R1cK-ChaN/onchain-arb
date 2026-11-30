"""Render the two historical observation tables from a cached scan report."""

import argparse
import json
from fractions import Fraction
from pathlib import Path

from chain import WETH
from v3_math import MAX_TICK, sqrt_at_tick


TOKEN_NAMES = {
    WETH: "WETH",
    "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": "USDC",  # PF-1
    "0xdac17f958d2ee523a2206206994597c13d831ec7": "USDT",  # PF-76
    "0x382ea807a61a418479318efd96f1efbc5c1f2c21": "PEW",   # PF-275
    "0x8a915282bab9985ea4c13ad35b53403644ebeace": "PEPEW", # PF-275
    "0xa35923162c49cf95e6bf26623385eb431ad920d3": "TURBO", # PF-297
}


def number(value):
    return "—" if value is None else str(value)


def percent(share):
    if share is None:
        return "—"
    rounded = (2 * share.numerator * 1_000_000 + share.denominator) // (2 * share.denominator)
    return f"{rounded // 10_000}.{rounded % 10_000:04d}%"


def share_display(comp):
    opening = comp["start_share"]
    start = Fraction(*opening) if opening and opening[1] else None
    steps = [Fraction(*s["share"]) for s in comp["steps"] if s["share"][1]]
    if not steps:
        paid = "no paid steps" if any(c.get("verified") for c in comp["comparisons"]) else "—"
    else:
        lo, hi = min(steps), max(steps)
        if lo == hi == start:
            return percent(start)
        paid = percent(lo) if lo == hi else f"{percent(lo)}–{percent(hi)}"
    return f"{percent(start)}<br>{paid}"


def tx_link(event):
    return f"[{event['index']}](https://etherscan.io/tx/{event['tx']}#eventlog)"


def pair(values):
    return "—" if values is None else "<br>".join(number(v) for v in values)


def position_row(episode, rank):
    mint, burn = episode["mint"], episode["burn"]
    position, marked, costs = episode["position"], episode["marked"], episode["costs"]
    lp = f"{episode['block']} · {tx_link(mint)}/{tx_link(burn)}"
    ticks = f"{rank}<br>[{mint['lower']}, {mint['upper']})"
    remainder = number(marked["remainder_wei"])
    if marked["remainder_wei"] is None:
        reasons = list(position["reasons"])
        if costs["shared_hashes"]:
            reasons.append("shared receipts")
        if costs["missing_trace_hashes"]:
            reasons.append("missing payment trace")
        if marked["token"] != WETH:
            reasons.append("no ETH mark")
        remainder += "<br>" + ", ".join(reasons or ["unavailable"])
    return [lp, ticks, pair(position["fees"]), number(marked["inventory_change"]),
            number(costs["gas_wei"]), number(costs["direct_wei"]), remainder]


def swap_rows(episode, swap):
    event, comp = swap["event"], swap["comparison"]
    lp = f"{episode['block']} · {episode['mint']['index']}/{episode['burn']['index']}"
    log = tx_link(event) + ("" if swap["outside_lp_senders"] else " (LP sender)")
    token = comp["input_token"]
    direction = "unknown" if token is None else f"{token} → {1-token}"
    observed = pair((comp["observed_input"], comp["observed_output"]))
    share = share_display(comp)
    for case in comp["comparisons"] or [{}]:
        mode = case.get("mode", "unknown")
        if case:
            limit = case["price_limit"]
            edge = sqrt_at_tick(-MAX_TICK) + 1 if token == 0 else sqrt_at_tick(MAX_TICK) - 1
            if limit is None:
                bound = "assumed edge"
            else:
                bound = "edge" if limit == edge else str(limit)
            mode += f"<br>{bound}"
            specified = abs(case["amount_specified"])
            fixed = comp["observed_input"] if case["amount_specified"] > 0 else comp["observed_output"]
            if fixed != specified:
                mode += f"<br>requested {specified}"
        if "no_jit_input" in case:
            alternate = pair((case["no_jit_input"], case["no_jit_output"]))
            if not case["no_jit_full_fill"]:
                alternate += "<br>partial fill"
        else:
            alternate = "—<br>" + (case.get("reason") or comp.get("reason") or "unavailable")
        if comp["path_reason"]:
            alternate += f"<br>single swap ({comp['path_reason']})"
        yield [lp, log, direction, mode, share, observed, alternate]


def table_row(cells):
    return "| " + " | ".join(str(c).replace("|", r"\|").replace("\n", " ") for c in cells) + " |"


def render(report):
    pools = sorted(report["ranked_pools"].items(), key=lambda p: (-p[1]["swaps"], p[0]))
    ranks = {address: i for i, (address, _) in enumerate(pools, 1)}
    episodes = sorted(report["episodes"], key=lambda e: (e["block"], e["mint"]["index"], e["burn"]["index"]))
    lines = ["# Position and swap observations", "",
             f"Ethereum blocks {report['first']:,} through {report['last']:,}, inclusive. "
             "Each position is identified by its block and the log indices of its mint and burn. "
             "Linked log indices open the transaction receipt.", "",
             "Pool ranks follow swap counts in this window. Each pair below lists token0 then token1.", ""]
    for address, meta in pools:
        tokens = []
        for key in ("token0", "token1"):
            token = meta[key]
            label = TOKEN_NAMES.get(token, token[:10] + "…")
            tokens.append(f"[{label}](https://etherscan.io/address/{token})")
        lines.append(f"{ranks[address]}. [Pool {address[:10]}…](https://etherscan.io/address/{address}) "
                     f"with {' / '.join(tokens)} and fee tier {meta['fee']}.")
    lines += ["", "## Position accounts", "",
              "Fees show raw token0 units above raw token1 units. Inventory change values the change "
              "in principal at the final enclosed swap price. It uses WETH wei when the pool contains "
              "WETH, otherwise raw token1 units. Gas, direct ETH paid to the fee recipient after "
              "outflows, and the remainder are in wei. Each remainder charges the full transactions, "
              "including gas for other swaps they contain. A row marked “shared receipts” leaves "
              "the individual remainder unknown.", "",
              "| Block · mint/burn | Pool and ticks | Fees 0 / 1 | Inventory change | Gas | Direct ETH | Remainder |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for e in episodes:
        lines.append(table_row(position_row(e, ranks[e["pool"]])))
    lines += ["", "## Enclosed swaps", "",
              "The amount columns show gross input above output, both in raw token units. "
              "The token numbers refer to the pool list above. The share is the minted position’s "
              "fraction of active liquidity at the start of the swap. A second line gives the "
              "minimum and maximum across paid steps when these differ from the opening share. "
              "Percentages are rounded to four decimal places.", "",
              "The limit is the call’s scaled square root price. “Edge” uses the protocol extreme "
              "for that direction. “Assumed edge” marks a receipt-only benchmark. The alternate "
              "quote removes this mint. It carries state forward while earlier calls are verified "
              "and fill the same fixed input or output. A row marked “single swap” starts from "
              "the observed pre-swap price and is excluded from the outcome counts.", "",
              "| Block · mint/burn | Swap log | Token in → out | Fixed amount and limit | "
              "LP share | Observed in / out | Without mint, in / out |",
              "|---|---:|---|---|---:|---:|---:|"]
    for e in episodes:
        for swap in e["swaps"]:
            lines.extend(table_row(row) for row in swap_rows(e, swap))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="JSON file written by scan.py")
    args = parser.parse_args()
    print(render(json.loads(args.report.read_text())), end="")


if __name__ == "__main__":
    main()
