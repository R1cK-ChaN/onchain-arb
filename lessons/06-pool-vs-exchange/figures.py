"""Draw the pool results recorded for five Binance price times."""

from decimal import Decimal
from pathlib import Path

USDC = 10**6

# Totals from the README's pinned window, in micro-USDC before display rounding.
FIRST_BLOCK, LAST_BLOCK = 26_526_129, 26_527_328
SWAPS = 104
RESULTS = (
    ("12 s before", 615_421_368),
    ("At block time", 606_596_713),
    ("12 s after", 605_112_841),
    ("1 min after", 630_871_068),
    ("5 min after", 646_663_648),
)


def result_label(micro_usdc):
    return f"{Decimal(micro_usdc) / USDC:+,.2f}"


def render():
    rows = []
    for index, (when, result) in enumerate(RESULTS):
        label_y = 119 + 38 * index
        x = 30 + (result - 600 * USDC) * 260 / (50 * USDC)
        rows.append(f'''  <text x="16" y="{label_y}">{when}</text>
  <text x="304" y="{label_y}" text-anchor="end">{result_label(result)}</text>
  <path d="M30 {label_y + 11}h260" stroke="currentColor" stroke-opacity=".25"/>
  <circle cx="{x:.2f}" cy="{label_y + 11}" r="4" fill="#307da2"/>''')
    marks = "\n".join(rows)
    title = "Pool result by reference time"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 320"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">All five totals are positive for the same {SWAPS} swaps. The horizontal scale runs from 600 to 650 USDC.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="320" fill="white"/>
  <text x="16" y="27" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="49">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <text x="16" y="69">{SWAPS} swaps in the window</text>
  <text x="16" y="96" font-weight="bold">Binance price read</text>
  <text x="304" y="96" text-anchor="end" font-weight="bold">Pool result (USDC)</text>
{marks}
  <path d="M30 295h260 M30 295v5 M160 295v5 M290 295v5" fill="none" stroke="currentColor"/>
  <text x="30" y="314" text-anchor="middle">600</text>
  <text x="160" y="314" text-anchor="middle">625</text>
  <text x="290" y="314" text-anchor="middle">650</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "price-read-time.svg").write_text(render(), encoding="utf-8", newline="\n")
