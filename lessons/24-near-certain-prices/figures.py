import argparse
import re
from decimal import Decimal
from pathlib import Path


# README.md, "Observed", first table: entry threshold, positions, zero payouts,
# and the mean and median net returns (percent).
THRESHOLDS = (
    ("0.95", 306, 7, 0.142, 2.536),
    ("0.97", 227, 2, 0.696, 1.508),
    ("0.99", 123, 0, 0.556, 0.497),
)


def measured_thresholds(study):
    from near_certain import MICRO, percent, summary

    result = []
    for threshold, rows in study.rows.items():
        if not rows:
            return []
        stats = summary(rows)
        result.append((f"{Decimal(threshold) / MICRO:.2f}", len(rows), stats["losses"],
                       Decimal(percent(stats["mean"])[:-1]), Decimal(percent(stats["median"])[:-1])))
    return result


def returns_by_threshold(thresholds=THRESHOLDS):
    title = "Returns on near-certain outcomes"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="338" viewBox="0 0 360 338"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">At the 0.95 and 0.97 entry thresholds, some positions paid nothing and the mean net return was lower than the median.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="25" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="48">Scheduled ends: Nov 24, 2026, 16:00–22:00 UTC</text>"""]

    left = 74
    pixels_per_percent = 76
    for index, (threshold, positions, losses, mean, median) in enumerate(thresholds):
        top = 79 + 75 * index
        parts.append(f'  <text x="12" y="{top}" font-weight="bold">{threshold} pUSD threshold</text>')
        parts.append(f'  <text x="348" y="{top}" text-anchor="end">{losses} of {positions} paid zero</text>')
        parts.append(f'  <path d="M{left} {top + 8}v37" stroke="currentColor"/>')
        for label, value, color, y in (
            ("Mean", mean, "#168579", top + 13),
            ("Median", median, "#6e7f91", top + 33),
        ):
            width = pixels_per_percent * value
            parts.append(f'  <text x="12" y="{y + 10}">{label}</text>')
            parts.append(f'  <rect x="{left}" y="{y}" width="{width:.2f}" height="9" fill="{color}"/>')
            parts.append(f'  <text x="{left + width + 6:.2f}" y="{y + 10}">{value:.3f}%</text>')

    parts.append(f'  <path d="M{left} 284h{pixels_per_percent * 3:g}" stroke="currentColor"/>')
    for tick in (0, 1, 2, 3):
        x = left + pixels_per_percent * tick
        parts.append(f'  <path d="M{x:g} 284v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:g}" y="305" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="184" y="328" text-anchor="middle">Net return per position (%)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Draw the November 24, 16:00–22:00 UTC threshold returns.")
    parser.add_argument("--offline", nargs="?", const="dec01-16-22", metavar="NAME",
                        help="recalculate the bars from a 16-22 recording under data/NAME")
    parser.add_argument("--output", type=Path, help="write the SVG to this path")
    args = parser.parse_args()
    lesson = Path(__file__).resolve().parent
    directory = lesson / "figures"
    thresholds = THRESHOLDS
    if args.offline is not None:
        from near_certain import run
        from recording import DATA, Recording

        if not re.fullmatch(r"[A-Za-z0-9_-]+", args.offline):
            parser.error("invalid recording name")
        directory = DATA / args.offline
        thresholds = measured_thresholds(run(Recording(directory, offline=True)))
        if not thresholds:
            parser.error("some thresholds have no positions")
    output = args.output or directory / "returns-by-threshold.svg"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(returns_by_threshold(thresholds).encode("utf-8"))


if __name__ == "__main__":
    main()
