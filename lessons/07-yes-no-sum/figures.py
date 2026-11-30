"""Draw the observed YES and NO quote sums without polling the books."""

from pathlib import Path

MICRO = 1_000_000
BID_COLOR = "#287ea8"
ASK_COLOR = "#b57324"

# README.md, "Observed on 2026-11-30": both sums missed 1 by the YES spread
# in every pair with both sums. Spreads below are in millionths of a pUSD.
WINDOW = "2026-11-30, 11:45:35–11:46:33 UTC"
PAIRS_WITH_BOTH_SUMS = 483
SPREADS = (
    ("Median spread", 1_000),
    ("90th percentile spread", 10_000),
    ("Widest spread", 10_000),
)


def position(offset):
    return 160 + offset * 10_000 // MICRO


def quote_spreads():
    rows = []
    for index, (label, spread) in enumerate(SPREADS):
        row = 128 + 43 * index
        bid, ask = position(-spread), position(spread)
        amount = f"{spread / MICRO:.3f}"
        rows.append(f"""  <text x="12" y="{row - 15}">{label}</text>
  <line x1="{bid}" x2="{ask}" y1="{row}" y2="{row}" stroke="currentColor" stroke-width="2"/>
  <rect x="{bid - 3}" y="{row - 3}" width="6" height="6" fill="{BID_COLOR}"/>
  <circle cx="{ask}" cy="{row}" r="3.5" fill="{ASK_COLOR}"/>
  <text x="{bid - 7}" y="{row + 4}" text-anchor="end">−{amount}</text>
  <text x="{ask + 7}" y="{row + 4}">+{amount}</text>""")

    ticks = []
    for milli in range(-10, 11, 5):
        tick = position(milli * MICRO // 1_000)
        label = f"{milli / 1_000:+.3f}".replace("-", "−") if milli else "0"
        ticks.append(f"""  <path d="M{tick} 235v4" stroke="currentColor"/>
  <text x="{tick}" y="255" text-anchor="middle">{label}</text>""")

    plot = "\n".join(rows + ticks)
    title = "YES + NO straddled 1 pUSD"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="360" viewBox="0 0 320 288"
     role="img" aria-labelledby="title" aria-describedby="desc"
     font-family="'Source Sans 3', system-ui, sans-serif" font-size="13" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">In all {PAIRS_WITH_BOTH_SUMS:,} book pairs with both sums, the best bid sum was one YES spread below 1 pUSD and the best ask sum was one spread above it.</desc>
  <style>
    svg:root {{ color: #24292f; background-color: white; }}
    @media (prefers-color-scheme: dark) {{
      svg:root {{ color: #f0f6fc; background-color: #0d1117; }}
    }}
  </style>
  <text x="12" y="25" font-size="18" font-weight="bold">{title}</text>
  <text x="12" y="46">{WINDOW}</text>
  <text x="12" y="65">All {PAIRS_WITH_BOTH_SUMS:,} pairs with both sums</text>
  <rect x="12" y="84" width="6" height="6" fill="{BID_COLOR}"/>
  <text x="24" y="92">Best bid sum</text>
  <circle cx="173" cy="87" r="3.5" fill="{ASK_COLOR}"/>
  <text x="183" y="92">Best ask sum</text>
  <path d="M160 118V235 M40 235H280" fill="none" stroke="currentColor"/>
{plot}
  <text x="160" y="276" text-anchor="middle">Quote sum minus 1 (pUSD per YES + NO pair)</text>
</svg>
"""


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "quote-spreads.svg").write_bytes(quote_spreads().encode("utf-8"))
