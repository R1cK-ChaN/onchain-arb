from pathlib import Path


# README.md, "Observed on a fork of block 26499575", outcome table.
# Both gain rows had zero pairs at the census input.
BLOCK = 26_499_575
OUTCOMES = (
    ("Buy reverted", 21),
    ("Sell reverted", 2),
    ("Lost WETH", 5),
    ("Gained WETH", 0),
)


def round_trip_outcomes():
    total = sum(count for _, count in OUTCOMES)
    title = f"No gains in {total} round trips"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="257" viewBox="0 0 360 257"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each mark is one candidate pair at the census input. Every completed round trip lost WETH before gas.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Local fork of block {BLOCK:,}</text>
  <text x="12" y="82" font-weight="bold">Outcome before gas</text>
  <path d="M116 92V210H340" fill="none" stroke="currentColor"/>"""]

    for index, (outcome, count) in enumerate(OUTCOMES):
        center = 103 + index * 30
        parts.append(f'  <text x="12" y="{center + 5}">{outcome}</text>')
        for pair in range(count):
            left = 117 + 8 * pair
            parts.append(f'  <rect x="{left}" y="{center - 5}" width="6" height="10" fill="#168579"/>')
        parts.append(f'  <text x="{122 + 8 * count}" y="{center + 5}">{count}</text>')

    for tick in range(0, total + 1, 7):
        position = 116 + 8 * tick
        parts.append(f'  <path d="M{position} 210v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{position}" y="231" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="228" y="250" text-anchor="middle">Candidate pairs (one mark per pair)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "round-trip-outcomes.svg").write_bytes(round_trip_outcomes().encode("utf-8"))
