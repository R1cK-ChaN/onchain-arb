import argparse
import json
from fractions import Fraction
from pathlib import Path


# README.md, "Reading the result", "First in which queue?": the row for
# swaps passing all retained tests on blocks 26527700..26527999.
BLOCKS = "26527700–26527999"
WINDOW = Path(__file__).resolve().parent / "data" / "26527700-26527999"
POSITIONS = (
    ("First swap in its pool and direction", 79),
    ("In the block's first three transactions", 1),
)

# README.md, "Observed on blocks 26527700..26527999", "Gross markout at
# each horizon": use the return in basis points in parentheses for each row.
SECONDS = (0, 1, 2, 5, 10)
RETURNS_BPS = (
    ("V2 USDC", (3.21, 4.18, 4.75, 4.96, 4.15)),
    ("V3 USDC", (1.63, 2.54, 2.92, 2.76, 2.61)),
    ("V3 USDT", (-0.09, 0.71, 1.10, 0.79, 0.95)),
    ("All pools", (0.91, 1.77, 2.16, 1.95, 1.92)),
)


def svg_header(title, description, height):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="{height}" viewBox="0 0 360 {height}"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">{description}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="16" y="50">Ethereum blocks {BLOCKS}</text>"""


def candidate_positions(positions=POSITIONS):
    title = "Where candidate swaps ranked"
    early = "One" if positions[1][1] == 1 else str(positions[1][1])
    description = (f"All {positions[0][1]} candidates were first in their pool and direction. "
                   f"{early} appeared in the first three transactions of a block.")
    parts = [svg_header(title, description, 236)]

    for index, (label, count) in enumerate(positions):
        top = 89 + index * 51
        width = 300 * count / 80
        parts.append(f'  <text x="16" y="{top - 7}">{label}</text>')
        parts.append(f'  <rect x="16" y="{top}" width="{width:.2f}" height="14" fill="#168579"/>')
        parts.append(f'  <text x="{22 + width:.2f}" y="{top + 13}" font-weight="bold">{count}</text>')

    parts.append('  <path d="M16 173H316" fill="none" stroke="currentColor"/>')
    for tick in range(0, 81, 20):
        x = 16 + 300 * tick // 80
        parts.append(f'  <path d="M{x} 173v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="195" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="166" y="224" text-anchor="middle">Number of candidate swaps</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def gross_markout(swap_count=POSITIONS[0][1], series=RETURNS_BPS):
    title = f"Gross markout on {swap_count} swaps"
    v2, v3_usdc, v3_usdt, combined = (returns for _, returns in series)
    notes = []
    if all(first > max(others) for first, *others in zip(v2, v3_usdc, v3_usdt, combined)):
        notes.append("V2 USDC had the highest return at every horizon.")
    if min(v3_usdc) > 0:
        notes.append("V3 USDC stayed positive.")
    if v3_usdt[0] <= 0 < v3_usdt[1]:
        notes.append("V3 USDT turned positive at one second.")
    times = ("block time", "one second", "two seconds", "five seconds", "ten seconds")
    peak = max(combined)
    notes.append(f"The combined return peaked at {peak:.2f} basis points at "
                 f"{times[combined.index(peak)]} and ended at {combined[-1]:.2f} at ten seconds.")
    description = " ".join(notes)
    parts = [svg_header(title, description, 350)]
    colors = {"V2 USDC": "#bb7235", "V3 USDC": "#507fb0",
              "V3 USDT": "#6e7f91", "All pools": "#168579"}
    top, bottom = 100, 292
    parts.append('  <text x="16" y="82">Volume-weighted return (basis points)</text>')
    parts.append(f'  <path d="M44 {top}V{bottom}H244" fill="none" stroke="currentColor"/>')
    for tick in range(5, -2, -1):
        y = top + 32 * (5 - tick)
        parts.append(f'  <path d="M44 {y}h-5" stroke="currentColor"/>')
        parts.append(f'  <text x="35" y="{y + 5}" text-anchor="end">{tick}</text>')
        if tick == 0:
            parts.append(f'  <path d="M44 {y}H244" stroke="currentColor" opacity=".5"/>')
    for second in SECONDS:
        x = 44 + 20 * second
        parts.append(f'  <path d="M{x} {bottom}v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="{bottom + 20}" text-anchor="middle">{second}</text>')
    for label, returns in series:
        points = [(44 + 20 * second, top + 32 * (5 - bps))
                  for second, bps in zip(SECONDS, returns, strict=True)]
        coordinates = " ".join(f"{x},{y:.2f}" for x, y in points)
        color = colors[label]
        weight = 3 if label == "All pools" else 2
        parts.append(f'  <polyline points="{coordinates}" fill="none" stroke="{color}" stroke-width="{weight}"/>')
        for x, y in points:
            parts.append(f'  <circle cx="{x}" cy="{y:.2f}" r="3.5" fill="{color}"/>')
        parts.append(f'  <text x="254" y="{points[-1][1] + 5:.2f}">{label}</text>')
    parts.append('  <text x="16" y="340">Time after block timestamp (s)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def measured_figures(rows):
    """Rebuild both published figures from the recorded candidate amounts and prices."""
    from public_data import POOLS

    positions = ((POSITIONS[0][0], len(rows)),
                 (POSITIONS[1][0], sum(row["tx_index"] < 3 for row in rows)))
    series = []
    priced = [row for row in rows if all(row["markout_quote"][str(t)] is not None for t in SECONDS)]
    for pool in POOLS:
        swaps = [row for row in priced if row["pool"] == pool.address]
        volume_micro = sum(abs(row["taker_quote_micro"]) for row in swaps)
        if not volume_micro:
            raise ValueError(f"no priced quote volume for {pool.name}")
        bps = []
        for second in SECONDS:
            total = sum(Fraction(row["markout_quote"][str(second)]) for row in swaps)
            bps.append(round(total * 10**6 * 10_000 / volume_micro, 2))
        series.append((pool.name, bps))
    volume_wei = sum(abs(row["taker_weth_wei"]) for row in priced)
    combined = []
    for second in SECONDS:
        key = str(second)
        total_wei = sum(Fraction(row["markout_quote"][key]) * 10**18
                        // Fraction(row["binance_quote_per_eth"][key]) for row in priced)
        combined.append(round(Fraction(total_wei * 10_000, volume_wei), 2))
    series.append(("All pools", combined))
    # The SVG coordinates and labels use the displayed, two-decimal basis points.
    displayed = [(label, tuple(map(float, values))) for label, values in series]
    return candidate_positions(positions), gross_markout(len(priced), displayed)


def main():
    parser = argparse.ArgumentParser(description="Render the two figures for blocks " + BLOCKS)
    parser.add_argument("--offline", action="store_true",
                        help="plot the saved candidates.json for the published window")
    parser.add_argument("--output-dir", type=Path, help="directory for the generated SVG files")
    args = parser.parse_args()
    if args.offline:
        positions, markout = measured_figures(json.loads((WINDOW / "candidates.json").read_bytes()))
        directory = args.output_dir or WINDOW / "figures"
    else:
        positions, markout = candidate_positions(), gross_markout()
        directory = args.output_dir or Path(__file__).resolve().parent / "figures"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "candidate-positions.svg").write_bytes(positions.encode("utf-8"))
    (directory / "gross-markout.svg").write_bytes(markout.encode("utf-8"))


if __name__ == "__main__":
    main()
