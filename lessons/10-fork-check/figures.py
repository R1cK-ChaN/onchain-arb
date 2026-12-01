import argparse
from collections import Counter
import json
from pathlib import Path


# README.md, "Observed on a fork of block 26527251", outcome table.
# Gained WETH combines both positive-return rows.
BLOCK = 26_527_251
OUTCOMES = (
    ("Buy reverted", 21),
    ("Sell reverted", 2),
    ("Lost WETH", 6),
    ("Broke even", 0),
    ("Gained WETH", 0),
)


def round_trip_outcomes(block=BLOCK, outcomes=OUTCOMES):
    total = sum(count for _, count in outcomes)
    title = "Round-trip outcomes before gas"
    counts = ", ".join(f"{outcome} ({count})" for outcome, count in outcomes)
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="287" viewBox="0 0 360 287"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each mark is one pair at its census input on the fork of block {block:,}. {counts}.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">{total} pairs at their census inputs</text>
  <text x="12" y="69">Local fork of block {block:,}</text>
  <path d="M116 92V240H326" fill="none" stroke="currentColor"/>"""]

    for index, (outcome, count) in enumerate(outcomes):
        center = 103 + index * 30
        parts.append(f'  <text x="12" y="{center + 5}">{outcome}</text>')
        for pair in range(count):
            left = 117 + 7 * pair
            parts.append(f'  <rect x="{left}" y="{center - 5}" width="4" height="10" fill="#168579"/>')
        parts.append(f'  <text x="{122 + 7 * count}" y="{center + 5}">{count}</text>')

    for tick in range(0, 31, 5):
        position = 116 + 7 * tick
        parts.append(f'  <path d="M{position} 240v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{position}" y="261" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="224" y="280" text-anchor="middle">Candidate pairs (one mark per pair)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def measured_figure(result):
    if result["block"] != BLOCK:
        raise ValueError(f"expected outcomes at block {BLOCK}")
    counts = Counter(row["outcome"] for row in result["rows"].values())
    if counts.keys() - {"buy reverts", "sell reverts", "loss", "break even", "as predicted", "other gain"}:
        raise ValueError("unknown round-trip outcome")
    outcomes = (
        ("Buy reverted", counts["buy reverts"]), ("Sell reverted", counts["sell reverts"]),
        ("Lost WETH", counts["loss"]), ("Broke even", counts["break even"]),
        ("Gained WETH", counts["as predicted"] + counts["other gain"]),
    )
    return round_trip_outcomes(result["block"], outcomes)


def main():
    parser = argparse.ArgumentParser(description="Render the published figure or the measured fork outcomes.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true", help="render from the saved online fork result")
    mode.add_argument("--offline", action="store_true", help="render from the replayed fork result")
    args = parser.parse_args()
    lesson = Path(__file__).resolve().parent
    if args.online or args.offline:
        directory = lesson / "data" / ("fork-replay" if args.offline else "fork") / str(BLOCK)
        svg = measured_figure(json.loads((directory / "results.json").read_bytes()))
    else:
        directory = lesson / "figures"
        svg = round_trip_outcomes()
    directory.mkdir(exist_ok=True)
    (directory / "round-trip-outcomes.svg").write_bytes(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
