"""Draw the after-gas results in the README and the spot gaps from saved samples."""

import argparse
import json
import math
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

LESSON = Path(__file__).resolve().parent
DEFAULT_SAMPLES = LESSON / "data" / "samples-1796014800-1796036400-300.json"
FIGURES = LESSON / "figures"
CHAINS = ("ethereum", "base", "arbitrum")

# README.md, "Observed on November 30, 2026, 05:00–11:00 UTC".
# For 0.1 WETH per leg, worst / median / best after gas, in micro-USDC.
AFTER_GAS = (
    ("Ethereum / Base", -224_698, -197_712, -137_768),
    ("Ethereum / Arbitrum", -227_156, -202_016, -128_951),
    ("Base / Arbitrum", -176_101, -166_562, -129_740),
)


def after_gas_svg():
    def x(micro_usdc):
        # The common axis spans -0.25 to 0 USDC.
        return 338 + 306 * micro_usdc / 250_000

    parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="360" height="320" viewBox="0 0 360 320"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">Modeled WETH/USDC after gas</title>
  <desc id="desc">Each range covers the modeled net change in the better direction.
  Even the best result for each chain pair was a loss. The right-hand line marks break-even.</desc>
  <style>
    :root { color-scheme: light dark; color: CanvasText; background-color: Canvas; }
    .range { fill: none; stroke: #168579; stroke-width: 3; }
  </style>
  <text x="12" y="26" font-size="22" font-weight="bold">Modeled WETH/USDC after gas</text>
  <text x="12" y="50">0.1 WETH per leg, better direction</text>
  <text x="12" y="73" font-size="15">30 Nov 2026, 05:00–11:00 UTC · 73 targets</text>
  <path d="M14 96h24 M14 91v10 M38 91v10" class="range"/>
  <text x="47" y="101">Worst to best</text>
  <circle cx="179" cy="96" r="5"/>
  <text x="192" y="101">Median</text>
  <path d="M338 115V267H32" fill="none" stroke="currentColor"/>''']
    for row, (pair, worst, median, best) in enumerate(AFTER_GAS):
        y = 149 + 50 * row
        left, right = x(worst), x(best)
        best_label = f"{best / 1_000_000:.6f}".replace("-", "−")
        parts.append(f'  <text x="12" y="{y - 15}" font-weight="bold">{pair}</text>')
        parts.append(f'  <path d="M{left:.2f} {y}H{right:.2f} '
                     f'M{left:.2f} {y - 5}v10 M{right:.2f} {y - 5}v10" class="range"/>')
        parts.append(f'  <circle cx="{x(median):.2f}" cy="{y}" r="5"/>')
        parts.append(f'  <text x="{right + 8:.2f}" y="{y + 5}">best {best_label}</text>')

    for tick in range(-250_000, 1, 50_000):
        label = f"−{abs(tick) / 1_000_000:.2f}" if tick else "0"
        parts.append(f'  <path d="M{x(tick):.2f} 267v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x(tick):.2f}" y="290" text-anchor="middle" font-size="15">{label}</text>')
    parts.append('  <text x="185" y="312" text-anchor="middle">Combined net change (USDC)</text>')
    return "\n".join([*parts, "</svg>", ""])


def ticks(values):
    """Choose a common linear scale that includes the zero threshold."""
    span = max(0, max(values)) - min(0, min(values))
    if not span:
        return [-1, 0, 1]
    base = 10 ** math.floor(math.log10(span / 4))
    step = next(n * base for n in (1, 2, 2.5, 5, 10) if n * base >= span / 4)
    lower = min(0, math.floor(min(values) / step))
    upper = max(0, math.ceil(max(values) / step))
    return [i * step for i in range(lower, upper + 1)]


def gaps_svg(samples):
    from analysis import compare

    targets = [row["target"] for row in samples]
    if len(targets) < 2 or any(b <= a for a, b in zip(targets, targets[1:])):
        raise ValueError("the figure requires at least two strictly increasing sample times")
    series = {
        (a, b): [compare(row["chains"], a, b).net_bps for row in samples]
        for a, b in combinations(CHAINS, 2)
    }
    scale = ticks([float(gap) for values in series.values() for gap in values])
    left, right, height = 65, 675, 82
    xs = [left + (right - left) * (t - targets[0]) / (targets[-1] - targets[0]) for t in targets]
    dates = [datetime.fromtimestamp(t, timezone.utc) for t in targets]
    same_day = dates[0].date() == dates[-1].date()
    last_format = "%H:%M:%S" if same_day else "%Y-%m-%d %H:%M:%S"
    window = f"{dates[0]:%Y-%m-%d %H:%M:%S} to {dates[-1].strftime(last_format)} UTC"
    title = "WETH/USDC spot gaps after both swap fees"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="710" height="550" viewBox="0 0 710 550"
    role="img" aria-labelledby="title desc" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Net marginal returns in the better direction for three pairs of chains.
  Each dot is a matched observation. The dashed line marks break-even before gas.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background: Canvas; }}
    text {{ fill: currentColor; }}
    .grid {{ stroke: currentColor; opacity: .16; }}
    .zero {{ stroke: currentColor; stroke-dasharray: 5 4; opacity: .78; }}
    .point {{ fill: #168579; }}
    @media (prefers-color-scheme: dark) {{ .point {{ fill: #5dc9b6; }} }}
  </style>
  <text x="18" y="32" font-size="24" font-weight="bold">{title}</text>
  <text x="18" y="58">{window}</text>
  <text x="18" y="82">Best direction, in basis points. The dashed line marks break-even before gas.</text>"""]

    for panel, ((a, b), values) in enumerate(series.items()):
        top = 123 + 132 * panel

        def y(value):
            return top + height * (scale[-1] - float(value)) / (scale[-1] - scale[0])

        above = sum(value > 0 for value in values)
        parts.append(f'  <text x="{left}" y="{top - 11}" font-weight="bold">'
                     f'{a.title()} / {b.title()}</text>')
        parts.append(f'  <text x="{right}" y="{top - 11}" text-anchor="end">'
                     f'{above} of {len(values)} above fees</text>')
        for tick in scale:
            pos = y(tick)
            style = "zero" if tick == 0 else "grid"
            parts.append(f'  <path d="M{left} {pos:.2f}H{right}" class="{style}"/>')
            parts.append(f'  <text x="{left - 10}" y="{pos + 4.5:.2f}" '
                         f'text-anchor="end" font-size="13">{tick:g}</text>')
        for x, value in zip(xs, values):
            parts.append(f'  <circle cx="{x:.2f}" cy="{y(value):.2f}" r="2.6" class="point"/>')

    label_count = min(7, len(targets))
    tick_format = "%H:%M" if same_day else "%m-%d %H:%M"
    for i in range(label_count):
        index = round(i * (len(targets) - 1) / (label_count - 1))
        parts.append(f'  <text x="{xs[index]:.2f}" y="492" text-anchor="middle" '
                     f'font-size="14">{dates[index].strftime(tick_format)}</text>')
    parts.append('  <text x="370" y="521" text-anchor="middle">Target time (UTC)</text>')
    return "\n".join([*parts, "</svg>", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", nargs="?", type=Path, help="JSON file saved by gaps.py for the spot-gap figure")
    parser.add_argument("--check", action="store_true", help="verify both figures using the README data and saved samples")
    args = parser.parse_args()
    samples = args.samples or DEFAULT_SAMPLES
    outputs = {"after-gas.svg": after_gas_svg()}
    if samples.is_file():
        outputs["gaps.svg"] = gaps_svg(json.loads(samples.read_text(encoding="utf-8")))
    elif args.samples or args.check:
        parser.exit(1, f"Missing {samples}. The spot-gap figure requires saved samples.\n")

    if not args.check:
        FIGURES.mkdir(exist_ok=True)
    for name, svg in outputs.items():
        path = FIGURES / name
        expected = svg.encode("utf-8")
        if args.check:
            if not path.is_file() or path.read_bytes() != expected:
                parser.exit(1, f"{name} differs. Run figures.py with the same inputs to regenerate it.\n")
            print(f"{name} matches")
        else:
            path.write_bytes(expected)


if __name__ == "__main__":
    main()
