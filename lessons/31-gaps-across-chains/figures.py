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
TARGETS = range(1796014800, 1796036401, 300)
DEFAULT_SAMPLES = LESSON / "data" / f"samples-{TARGETS[0]}-{TARGETS[-1]}-{TARGETS.step}.json"

# README.md, "Observed on November 30, 2026, 05:00–11:00 UTC", in PAIRS order.
# For 0.1 WETH per leg, worst / median / best after gas, in micro-USDC.
AFTER_GAS = (
    (-224_698, -197_712, -137_768),
    (-227_156, -202_016, -128_951),
    (-176_101, -166_562, -129_740),
)
# Better marginal return after both fees, in bp, at successive targets.
SPOT_BPS = (
    (
        -9.800316, -9.892185, -9.463907, -9.505189, -9.774828, -9.374447,
        -9.381792, -8.406266, -9.847853, -9.049028, -9.164027, -9.490651,
        -7.030997, -6.680889, -8.966986, -9.020825, -8.301516, -9.713088,
        -9.335036, -8.962972, -8.336401, -9.699750, -6.997807, -9.060222,
        -9.015507, -9.047974, -9.381456, -8.817428, -9.853660, -8.461681,
        -9.417715, -6.774255, -9.566453, -7.853619, -8.607110, -6.361811,
        -9.218545, -7.869546, -8.781843, -8.555015, -9.957939, -9.917208,
        -8.544714, -8.804728, -9.254492, -9.081943, -8.296495, -9.847737,
        -9.487040, -9.731488, -8.465317, -8.973457, -8.594945, -9.782321,
        -7.587068, -7.614398, -8.456937, -8.250431, -9.082518, -9.931072,
        -8.980486, -7.386200, -7.132214, -9.965162, -8.048811, -6.703721,
        -9.928586, -7.966388, -9.543051, -9.898915, -6.501630, -8.833385,
        -9.578051,
    ),
    (
        -9.689257, -9.859230, -9.491415, -9.112499, -9.680261, -8.703344,
        -8.878380, -9.002027, -9.471075, -8.948205, -9.734372, -9.586559,
        -8.192628, -7.775742, -7.819973, -8.924127, -7.851672, -9.220341,
        -9.710059, -9.770728, -8.789139, -9.036601, -6.934951, -8.645475,
        -8.768082, -9.586439, -9.276285, -8.846942, -9.293823, -7.946339,
        -8.796407, -6.780253, -9.818050, -8.938594, -9.368163, -8.201198,
        -9.987075, -7.713701, -6.576701, -8.704633, -8.806069, -9.904199,
        -8.879030, -8.859708, -9.098425, -9.393247, -9.091906, -9.408502,
        -9.362569, -7.611104, -8.483176, -9.677295, -9.376923, -9.059056,
        -6.988144, -8.844075, -8.697521, -8.851668, -8.650391, -9.062254,
        -8.649715, -8.175222, -8.282963, -9.962300, -8.857115, -8.536612,
        -9.877724, -8.815128, -9.578110, -9.605987, -4.354250, -8.539687,
        -9.926214,
    ),
    (
        -9.492067, -9.964545, -9.969993, -9.604829, -9.457582, -9.326439,
        -9.494119, -9.401798, -9.620728, -9.896687, -8.900877, -9.901597,
        -8.836079, -8.902890, -8.850605, -9.900812, -9.547733, -9.504767,
        -9.047575, -8.736177, -9.544816, -8.738822, -9.934663, -9.582791,
        -9.750099, -8.636873, -9.892336, -9.967989, -9.149972, -9.482237,
        -9.376228, -9.991504, -9.745908, -8.912640, -7.977685, -8.158444,
        -9.228971, -9.841688, -7.792626, -9.847901, -8.766503, -9.984492,
        -9.663222, -9.942526, -9.841444, -9.686214, -7.390747, -9.558272,
        -9.873035, -7.345028, -9.979643, -8.653220, -9.215570, -9.274250,
        -9.398720, -8.767965, -9.756947, -9.396332, -9.565412, -8.995820,
        -9.666762, -9.208622, -8.846948, -9.929962, -9.189288, -8.164877,
        -9.946638, -9.148860, -9.962442, -9.704575, -7.850871, -9.703836,
        -9.649339,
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


def clock_format(dates):
    return "%H:%M:%S" if any(date.second for date in dates) else "%H:%M"


def after_gas_svg(targets, ranges):
    scale = ticks([n for triple in ranges for n in triple])

    def x(micro_usdc):
        return 32 + 300 * (micro_usdc - scale[0]) / (scale[-1] - scale[0])

    start, end = (datetime.fromtimestamp(t, timezone.utc) for t in (targets[0], targets[-1]))
    clock = clock_format((start, end))
    end_format = clock if start.date() == end.date() else "%Y-%m-%d " + clock
    window = f"{start:%Y-%m-%d} {start.strftime(clock)}–{end.strftime(end_format)} UTC"
    title = "Modeled USDC change after gas"
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="360" height="320" viewBox="0 0 360 320"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">For each chain pair, the two end caps mark the worst and best combined
  USDC changes in the better direction. The dot marks the median. The mark at zero is break-even.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .range {{ fill: none; stroke: #168579; stroke-width: 3; }}
  </style>
  <text x="12" y="26" font-size="22" font-weight="bold">{title}</text>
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
    dates = [datetime.fromtimestamp(t, timezone.utc) for t in targets]
    same_day = dates[0].date() == dates[-1].date()
    left, height = 65, 82
    right = 675 if same_day else 645  # Leave room for the final tick's date.
    xs = [left + (right - left) * (t - targets[0]) / (targets[-1] - targets[0]) for t in targets]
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
    clock = clock_format(dates)
    tick_format = clock if same_day else "%m-%d " + clock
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
