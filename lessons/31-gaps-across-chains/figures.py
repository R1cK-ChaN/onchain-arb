"""Draw the three cross-chain spot gaps from a saved gaps.py sample file."""

import argparse
import json
import math
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

from analysis import compare

LESSON = Path(__file__).resolve().parent
DEFAULT_SAMPLES = LESSON / "data" / "samples-1796014800-1796036400-300.json"
OUTPUT = LESSON / "figures" / "gaps.svg"
CHAINS = ("ethereum", "base", "arbitrum")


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
    parser.add_argument("samples", nargs="?", type=Path, default=DEFAULT_SAMPLES,
                        help="JSON file saved by gaps.py")
    parser.add_argument("--check", action="store_true", help="check the published SVG against the samples")
    args = parser.parse_args()
    if not args.samples.is_file():
        parser.exit(1, f"Missing {args.samples}. Run gaps.py for this sample window first.\n")
    result = gaps_svg(json.loads(args.samples.read_text())).encode()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != result:
            parser.exit(1, "The figure differs from the samples. Run figures.py to regenerate it.\n")
        print(f"{OUTPUT.name} matches {args.samples.name}")
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_bytes(result)


if __name__ == "__main__":
    main()
