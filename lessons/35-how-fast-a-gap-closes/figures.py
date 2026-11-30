"""Draw the observed gap durations from the published lesson data."""

from pathlib import Path


# README.md, "Observed" and "Every episode in blocks 16,805,000–16,805,499".
# Each row gives the closing block, total gaps and measured two-pool arbitrages.
FIRST_BLOCK = 16_805_000
LAST_BLOCK = 16_805_499
CLOSES = (
    ("Same block", 4, 1),
    ("Next block", 5, 0),
    ("3 blocks later", 1, 0),
)


def gap_closures():
    title = f"When the {sum(count for _, count, _ in CLOSES)} gaps closed"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="320" height="248" viewBox="0 0 320 248"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each mark is one gap. The only closing transaction with a profitable two-pool round trip was in the same block as its opener.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .one-pool {{ fill: none; stroke: #627e94; stroke-width: 2; }}
    .two-pool {{ fill: #168579; }}
  </style>
  <text x="10" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="10" y="48">Ethereum blocks {FIRST_BLOCK:,}–{LAST_BLOCK:,}</text>
  <circle cx="16" cy="72" r="5.5" class="one-pool"/>
  <text x="28" y="77">One watched pool</text>
  <rect x="165" y="66" width="12" height="12" class="two-pool"/>
  <text x="184" y="77">Two-pool arbitrage</text>
  <text x="10" y="108" font-weight="bold">Closing block</text>
  <path d="M111 116V198H301" fill="none" stroke="currentColor"/>"""]

    for row, (closing_block, count, arbitrages) in enumerate(CLOSES):
        y = 129 + 27 * row
        parts.append(f'  <text x="10" y="{y + 5}">{closing_block}</text>')
        for gap in range(1, count + 1):
            x = 111 + 38 * gap
            if gap <= count - arbitrages:
                parts.append(f'  <circle cx="{x}" cy="{y}" r="6" class="one-pool"/>')
            else:
                parts.append(f'  <rect x="{x - 6}" y="{y - 6}" width="12" height="12" class="two-pool"/>')

    for tick in range(6):
        x = 111 + 38 * tick
        parts.append(f'  <path d="M{x} 198v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="218" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="206" y="240" text-anchor="middle">Number of gaps</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "gap-closures.svg").write_bytes(gap_closures().encode("utf-8"))
