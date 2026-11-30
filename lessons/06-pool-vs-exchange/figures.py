"""Draw the pool results recorded for five Binance price times."""

from decimal import Decimal
from pathlib import Path

USDC = 10**6

# Totals from the README's pinned window, in micro-USDC before display rounding.
FIRST_BLOCK, LAST_BLOCK = 26_527_329, 26_527_841
SWAPS = 42
RESULTS = (
    ("12 s before", 17_762_005),
    ("At block time", -1_867_612),
    ("12 s after", -1_396_660),
    ("1 min after", 3_723_746),
    ("5 min after", -3_027_220),
)


def result_label(micro_usdc):
    return f"{Decimal(micro_usdc) / USDC:+,.2f}"


def render():
    rows = []
    for index, (when, result) in enumerate(RESULTS):
        label_y = 119 + 38 * index
        x = 30 + (result + 5 * USDC) * 260 / (25 * USDC)
        rows.append(f'''  <text x="16" y="{label_y}">{when}</text>
  <text x="304" y="{label_y}" text-anchor="end">{result_label(result)}</text>
  <path d="M30 {label_y + 11}h260 M82 {label_y + 7}v8" stroke="currentColor" stroke-opacity=".4"/>
  <circle cx="{x:.2f}" cy="{label_y + 11}" r="4" fill="#307da2"/>''')
    marks = "\n".join(rows)
    title = "Pool ahead at two of five times"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 320"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">For the same {SWAPS} swaps, only the prices 12 seconds before and 1 minute after block time put the pool ahead. The scale runs from -5 to 20 USDC.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="320" fill="white"/>
  <text x="16" y="27" font-size="18" font-weight="bold">{title}</text>
  <text x="16" y="49">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <text x="16" y="69">{SWAPS} swaps in the window</text>
  <text x="16" y="96" font-weight="bold">Binance price read</text>
  <text x="304" y="96" text-anchor="end" font-weight="bold">Pool result (USDC)</text>
{marks}
  <path d="M30 295h260 M30 295v5 M82 295v5 M186 295v5 M290 295v5" fill="none" stroke="currentColor"/>
  <text x="30" y="314" text-anchor="middle">-5</text>
  <text x="82" y="314" text-anchor="middle">0</text>
  <text x="186" y="314" text-anchor="middle">10</text>
  <text x="290" y="314" text-anchor="middle">20</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "price-read-time.svg").write_text(render(), encoding="utf-8", newline="\n")
