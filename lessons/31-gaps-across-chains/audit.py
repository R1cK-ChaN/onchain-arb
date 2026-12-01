"""Compare the published November 30 window to samples rebuilt by gaps.py."""

import argparse
import hashlib
import json
import re
from fractions import Fraction
from math import ceil
from pathlib import Path

from analysis import compare, distribution, positive_runs, price_atoms, usdc, utc
from figures import DEFAULT_SAMPLES, FIGURES, LESSON, PAIRS, TARGETS, after_gas_svg, gaps_svg, sample_values
from pools import SIZE_WEI


CHAINS = {"ethereum": "Ethereum", "base": "Base", "arbitrum": "Arbitrum One"}
CHAIN_FIELDS = ("first block", "last block", "maximum lag (s)", "first whole WETH", "first whole USDC")
GAS_FIELDS = ("median before gas (USDC)", "worst after gas (USDC)", "median after gas (USDC)",
              "best after gas (USDC)", "positive after gas")
RANKS = ("min", "median", "p95", "max")
GAP_FIELDS = tuple(f"{rank} {gap} (bp)" for gap in ("raw", "after fees") for rank in RANKS)
PAIR_LABELS = [" / ".join(chain.title() for chain in pair) for pair in PAIRS]


def clock(target):
    return utc(target)[11:16]


def fields(result, scope, names, values):
    if len(names) != len(values):
        raise ValueError(f"{scope}: unexpected number of columns")
    for name, value in zip(names, values):
        key = (scope, name)
        if key in result:
            raise ValueError(f"{scope}: duplicate {name}")
        result[key] = str(value)


def published_tables(text):
    """Read the four Observed tables in either language, at the printed precision."""
    section = re.split(r"^## (?:Observed on .*|.* 的观测结果)$", text, flags=re.M)[1].split("\n## ")[0]
    raw_tables = re.findall(r"(?:^\|[^\n]+\|\n)+", section, flags=re.M)
    chains, gaps, series, sizes = [
        [[cell.strip().replace("−", "-").replace(",", "") for cell in line.split("|")[1:-1]]
         for line in table.splitlines()[2:]]
        for table in raw_tables
    ]
    values = {}
    for chain, *row in chains:
        fields(values, chain, CHAIN_FIELDS, row)
    for pair, raw, net, count, runs in gaps:
        fields(values, pair, GAP_FIELDS, raw.split(" / ") + net.split(" / "))
        fields(values, pair, ("above fees", "positive runs"), (count, runs))
    for stamp, *row in series:
        if len(row) != len(PAIR_LABELS):
            raise ValueError(f"{stamp}: expected three pairs")
        for pair, value in zip(PAIR_LABELS, row):
            fields(values, f"{stamp} {pair}", ["after fees (bp)"], [value])
    for pair, *row in sizes:
        fields(values, pair, GAS_FIELDS, row)
    return values


# Prose in Observed, the chart captions, and Reading the result. Both editions
# publish these same numbers. The four tables above are read from each edition.
WINDOW = {
    "targets": "73", "step (s)": "300", "pools per target": "3", "pool states": "219",
    "states with both directional prices and both size quotes": "219",
    "positive starting liquidity": "219", "both probes equal stored price": "219",
    "largest timestamp spread (ms)": "1000",
    "widest raw gap": "10:50 Ethereum / Arbitrum",
    "closest to break-even after fees": "10:50 Ethereum / Arbitrum",
    "best after gas": "10:50 Ethereum / Arbitrum",
}
PEAK = "10:50 Ethereum / Arbitrum"
TRADE = {
    "higher stored price": "Ethereum", "raw gap (bp)": "5.649",
    "buy chain": "Arbitrum", "sell chain": "Ethereum",
    "buy fee (ppm)": "500", "sell fee (ppm)": "500", "break-even gap (bp)": "10.0075",
    "WETH per leg (wei)": "100000000000000000",
    "Arbitrum block": "528823207", "Ethereum block": "26527601",
    "Arbitrum buy cost (USDC)": "166.171958", "Ethereum proceeds (USDC)": "166.098480",
    "shortfall before gas (USDC)": "0.073478",
    "Arbitrum gas (USDC)": "0.005074", "Ethereum gas (USDC)": "0.050399",
    "loss after gas (USDC)": "0.128951",
}


def measurements(rows):
    targets = [row["target"] for row in rows]
    if targets != list(TARGETS):
        raise ValueError("sample targets do not equal the published inclusive window")
    if any(row["chains"].keys() != CHAINS.keys() for row in rows):
        raise ValueError("each target must contain all three published chains")
    clock_spreads = []
    states = []
    for row in rows:
        times = [p["timestamp_ms"] for p in row["chains"].values()]
        clock_spreads.append(max(times) - min(times))
        states.extend(row["chains"].values())

    quote_fields = ("buy_sqrt_price_x96", "sell_sqrt_price_x96", "buy_usdc", "sell_usdc")
    window = {
        "targets": len(rows), "step (s)": targets[1] - targets[0],
        "pools per target": len(rows[0]["chains"]), "pool states": len(states),
        "states with both directional prices and both size quotes":
            sum(all(p[k] > 0 for k in quote_fields) for p in states),
        "positive starting liquidity": sum(p["liquidity"] > 0 for p in states),
        "both probes equal stored price": sum(
            p["buy_sqrt_price_x96"] == p["sqrt_price_x96"] == p["sell_sqrt_price_x96"]
            for p in states),
        "largest timestamp spread (ms)": max(clock_spreads),
    }
    result = {}
    for chain, label in CHAINS.items():
        pools = [row["chains"][chain] for row in rows]
        lag = max(t * 1000 - p["timestamp_ms"] for t, p in zip(targets, pools))
        first, last = pools[0], pools[-1]
        fields(result, label, CHAIN_FIELDS, [
            first["block"], last["block"], f"{lag / 1000:g} s",
            first["weth_balance"] // 10**18, first["usdc_balance"] // 10**6,
        ])

    all_quotes = {}
    for pair, label in zip(PAIRS, PAIR_LABELS):
        quotes = [compare(row["chains"], *pair) for row in rows]
        for target, quote in zip(targets, quotes):
            point = f"{clock(target)} {label}"
            result[point, "after fees (bp)"] = f"{float(quote.net_bps):.6f}"
            all_quotes[point] = quote
        gap_values = []
        for attr in ("raw_bps", "net_bps"):
            summary = distribution((getattr(q, attr) for q in quotes), lambda x: f"{float(x):.3f}")
            gap_values.extend(summary.split(" / "))
        fields(result, label, GAP_FIELDS, gap_values)
        runs = positive_runs(((t, q.spot_buy if q.net_bps > 0 else None)
                              for t, q in zip(targets, quotes)), TARGETS.step)
        fields(result, label, ("above fees", "positive runs"),
               (f"{sum(q.net_bps > 0 for q in quotes)}/{len(quotes)}", len(runs)))
        before = sorted(q.before_gas for q in quotes)
        after = sorted(q.after_gas for q in quotes)
        middle = (len(quotes) - 1) // 2
        fields(result, label, GAS_FIELDS, (
            usdc(before[middle]), usdc(after[0]), usdc(after[middle]), usdc(after[-1]),
            f"{sum(value > 0 for value in after)}/{len(quotes)}",
        ))

    for label, attr in (("widest raw gap", "raw_bps"), ("closest to break-even after fees", "net_bps"),
                        ("best after gas", "after_gas")):
        best = max(getattr(q, attr) for q in all_quotes.values())
        window[label] = ", ".join(k for k, q in all_quotes.items() if getattr(q, attr) == best)
    fields(result, "window", window.keys(), window.values())

    # Audit the quoted legs at the published time even if the global maximum changes.
    peak = all_quotes[PEAK]
    chains = next(row["chains"] for row in rows if clock(row["target"]) == "10:50")
    arb, eth = chains["arbitrum"], chains["ethereum"]
    arb_gas = ceil(price_atoms(arb) * arb["gas_wei"])
    eth_gas = ceil(price_atoms(eth) * eth["gas_wei"])
    retained = Fraction((10**6 - arb["fee"]) * (10**6 - eth["fee"]), 10**12)
    shortfall = arb["buy_usdc"] - eth["sell_usdc"]
    sell = "ethereum" if peak.size_buy == "arbitrum" else "arbitrum"
    higher = max(("arbitrum", "ethereum"), key=lambda chain: price_atoms(chains[chain]))
    trade = {
        "higher stored price": higher.title(), "raw gap (bp)": f"{float(peak.raw_bps):.3f}",
        "buy chain": peak.size_buy.title(), "sell chain": sell.title(),
        "buy fee (ppm)": arb["fee"], "sell fee (ppm)": eth["fee"],
        "break-even gap (bp)": f"{float((1 / retained - 1) * 10_000):.4f}",
        "WETH per leg (wei)": SIZE_WEI,
        "Arbitrum block": arb["block"], "Ethereum block": eth["block"],
        "Arbitrum buy cost (USDC)": usdc(arb["buy_usdc"]),
        "Ethereum proceeds (USDC)": usdc(eth["sell_usdc"]),
        "shortfall before gas (USDC)": usdc(shortfall),
        "Arbitrum gas (USDC)": usdc(arb_gas), "Ethereum gas (USDC)": usdc(eth_gas),
        "loss after gas (USDC)": usdc(shortfall + arb_gas + eth_gas),
    }
    fields(result, PEAK, trade.keys(), trade.values())
    return result


def comparisons(rows):
    measured = measurements(rows)
    prose = {("window", name): value for name, value in WINDOW.items()}
    prose.update({(PEAK, name): value for name, value in TRADE.items()})
    for (scope, metric), expected in prose.items():
        yield "Both READMEs (prose)", scope, metric, expected, measured[scope, metric]

    for readme in ("README.md", "README.zh.md"):
        table = published_tables((LESSON / readme).read_text(encoding="utf-8"))
        for scope, metric in sorted(set(table) | (measured.keys() - prose.keys())):
            yield readme, scope, metric, table.get((scope, metric), "missing"), measured.get((scope, metric), "missing")

    targets, series, ranges = sample_values(rows)
    for name, svg in (("after-gas.svg", after_gas_svg(targets, ranges)), ("gaps.svg", gaps_svg(targets, series))):
        expected = hashlib.sha256((FIGURES / name).read_bytes()).hexdigest()
        actual = hashlib.sha256(svg.encode("utf-8")).hexdigest()
        yield name, "window", "rendered SVG (SHA-256)", expected, actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path, nargs="?", default=DEFAULT_SAMPLES)
    args = parser.parse_args()
    rows = json.loads(args.samples.read_text(encoding="utf-8"))
    print("source", "scope (November 30, 2026 UTC)", "measurement", "published", "recomputed",
          "comparison", sep="\t")
    mismatches = 0
    for source, scope, metric, expected, actual in comparisons(rows):
        matches = expected == actual
        print(source, scope, metric, expected, actual, "match" if matches else "DIFFERS", sep="\t")
        mismatches += not matches
    return int(mismatches > 0)


if __name__ == "__main__":
    raise SystemExit(main())
