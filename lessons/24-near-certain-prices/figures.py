from pathlib import Path


# README.md, "Observed", first table: entry threshold, positions, zero payouts,
# and the mean and median net returns (percent).
THRESHOLDS = (
    ("0.95", 292, 6, 0.366, 2.486),
    ("0.97", 218, 3, 0.237, 1.594),
    ("0.99", 112, 0, 0.548, 0.497),
)


def returns_by_threshold():
    title = "Returns on near-certain outcomes"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="338" viewBox="0 0 360 338"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">At the 0.95 and 0.97 entry thresholds, some positions paid nothing and the mean net return was lower than the median.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="25" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="48">Scheduled ends: Nov 24, 2026, 18:00–24:00 UTC</text>"""]

    left = 74
    pixels_per_percent = 88
    for index, (threshold, positions, losses, mean, median) in enumerate(THRESHOLDS):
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

    parts.append(f'  <path d="M{left} 284h{pixels_per_percent * 2.5:g}" stroke="currentColor"/>')
    for tick in (0, 1, 2, 2.5):
        x = left + pixels_per_percent * tick
        parts.append(f'  <path d="M{x:g} 284v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:g}" y="305" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="184" y="328" text-anchor="middle">Net return per position (%)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "returns-by-threshold.svg").write_bytes(returns_by_threshold().encode("utf-8"))
