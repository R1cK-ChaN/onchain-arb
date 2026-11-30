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


def round_trip_outcomes():
    total = sum(count for _, count in OUTCOMES)
    title = "Round-trip outcomes before gas"
    counts = ", ".join(f"{outcome} ({count})" for outcome, count in OUTCOMES)
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="287" viewBox="0 0 360 287"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each mark is one pair at its census input on the fork of block {BLOCK:,}. {counts}.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">{total} pairs at their census inputs</text>
  <text x="12" y="69">Local fork of block {BLOCK:,}</text>
  <path d="M116 92V240H326" fill="none" stroke="currentColor"/>"""]

    for index, (outcome, count) in enumerate(OUTCOMES):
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


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "round-trip-outcomes.svg").write_bytes(round_trip_outcomes().encode("utf-8"))
