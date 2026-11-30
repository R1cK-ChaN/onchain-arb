"""Draw both published figures from their plotted values or from saved pool samples."""

import argparse
import json
import math
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

LESSON = Path(__file__).resolve().parent
FIGURES = LESSON / "figures"
PAIRS = tuple(combinations(("ethereum", "base", "arbitrum"), 2))
TARGETS = range(1796037300, 1796040901, 120)
DEFAULT_SAMPLES = LESSON / "data" / f"samples-{TARGETS[0]}-{TARGETS[-1]}-{TARGETS.step}.json"

# README.md, "Observed on November 30, 2026, 11:15–12:15 UTC", in PAIRS order.
# For 0.1 WETH per leg, worst / median / best after gas, in micro-USDC.
AFTER_GAS = (
    (-240_066, -204_184, -149_240),
    (-243_250, -208_203, -141_610),
    (-171_694, -166_266, -148_802),
)
# Better marginal return after both fees, in bp, at successive targets.
SPOT_BPS = (
    (
        -9.574502, -8.590856, -9.552074, -5.789585, -9.752276, -9.839994,
        -8.812978, -7.726049, -9.511930, -8.361004, -8.318096, -8.285136,
        -9.592350, -8.338122, -8.577719, -7.106503, -9.985211, -9.534251,
        -9.843386, -9.637346, -5.711807, -7.989438, -9.328501, -9.257605,
        -8.876355, -7.638613, -5.768376, -9.529755, -6.031242, -8.575316,
        -8.930616,
    ),
    (
        -9.746236, -8.851267, -9.750636, -7.324463, -9.570229, -9.250865,
        -9.981365, -8.916104, -9.297075, -9.589864, -8.934236, -8.442715,
        -9.182585, -8.502109, -8.105498, -7.250083, -9.673445, -9.796775,
        -9.674883, -8.135835, -5.049715, -6.983383, -9.774817, -8.795753,
        -9.089021, -7.850929, -6.167167, -9.511419, -5.793730, -8.480920,
        -8.839585,
    ),
    (
        -9.323228, -9.737119, -9.798942, -8.463032, -9.815457, -9.093347,
        -8.829115, -8.807573, -8.811470, -8.768690, -9.381425, -9.839946,
        -9.587751, -9.833538, -9.525346, -9.853959, -9.661156, -9.734982,
        -9.520764, -8.496043, -9.335692, -8.991647, -9.105803, -9.535682,
        -9.784853, -9.785229, -9.598862, -9.043651, -9.760082, -9.903117,
        -9.906479,
    ),
)


def sample_values(samples):
    from analysis import compare

    targets = [row["target"] for row in samples]
    if len(targets) < 2 or any(b <= a for a, b in zip(targets, targets[1:])):
        raise ValueError("the figures require at least two strictly increasing sample times")
    series, ranges = [], []
    for a, b in PAIRS:
        quotes = [compare(row["chains"], a, b) for row in samples]
        series.append([q.net_bps for q in quotes])
        net = sorted(q.after_gas for q in quotes)
        ranges.append((net[0], net[(len(net) - 1) // 2], net[-1]))
    return targets, series, ranges


def after_gas_svg(targets, ranges):
    scale = ticks([n for triple in ranges for n in triple])

    def x(micro_usdc):
        return 32 + 300 * (micro_usdc - scale[0]) / (scale[-1] - scale[0])

    start, end = (datetime.fromtimestamp(t, timezone.utc) for t in (targets[0], targets[-1]))
    end_format = "%H:%M" if start.date() == end.date() else "%Y-%m-%d %H:%M"
    window = f"{start:%Y-%m-%d %H:%M}–{end.strftime(end_format)} UTC"
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="360" height="320" viewBox="0 0 360 320"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">Modeled WETH/USDC after gas</title>
  <desc id="desc">Each range covers the modeled net change in the better direction.
  The dot is the median and the vertical marks show break-even.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .range {{ fill: none; stroke: #168579; stroke-width: 3; }}
  </style>
  <text x="12" y="26" font-size="22" font-weight="bold">Modeled WETH/USDC after gas</text>
  <text x="12" y="50">0.1 WETH per leg, better direction · {len(targets)} targets</text>
  <text x="12" y="73" font-size="15">{window}</text>
  <path d="M14 96h24 M14 91v10 M38 91v10" class="range"/>
  <text x="47" y="101">Worst to best</text>
  <circle cx="179" cy="96" r="5"/>
  <text x="192" y="101">Median</text>''']
    parts.append('  <path d="M32 267H332" fill="none" stroke="currentColor"/>')
    for row, ((a, b), (worst, median, best)) in enumerate(zip(PAIRS, ranges)):
        y = 149 + 50 * row
        left, right = x(worst), x(best)
        best_label = f"{best / 1_000_000:.6f}".replace("-", "−")
        parts.append(f'  <text x="12" y="{y - 15}" font-weight="bold">{a.title()} / {b.title()}</text>')
        parts.append(f'  <path d="M{x(0):.2f} {y - 7}v14" stroke="currentColor"/>')
        parts.append(f'  <path d="M{left:.2f} {y}H{right:.2f} '
                     f'M{left:.2f} {y - 5}v10 M{right:.2f} {y - 5}v10" class="range"/>')
        parts.append(f'  <circle cx="{x(median):.2f}" cy="{y}" r="5"/>')
        parts.append(f'  <text x="348" y="{y - 15}" text-anchor="end">best {best_label}</text>')

    for tick in scale:
        label = f"{tick / 1_000_000:g}".replace("-", "−")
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


def gaps_svg(targets, series):
    scale = ticks([float(gap) for values in series for gap in values])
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

    for panel, ((a, b), values) in enumerate(zip(PAIRS, series)):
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
    parser.add_argument("samples", nargs="?", type=Path, help="JSON file saved by gaps.py")
    parser.add_argument("--check", action="store_true", help="compare both generated figures to the saved SVG files")
    args = parser.parse_args()
    samples = args.samples or DEFAULT_SAMPLES
    if samples.is_file():
        targets, series, ranges = sample_values(json.loads(samples.read_text(encoding="utf-8")))
    elif args.samples:
        parser.exit(1, f"Missing {samples}.\n")
    else:
        targets, series, ranges = TARGETS, SPOT_BPS, AFTER_GAS
    outputs = {"after-gas.svg": after_gas_svg(targets, ranges), "gaps.svg": gaps_svg(targets, series)}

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
