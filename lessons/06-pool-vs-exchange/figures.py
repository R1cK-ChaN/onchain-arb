"""Draw the pool results recorded for five Binance price times."""

from pathlib import Path

USDC = 10**6

# README.md, "Observed on blocks 26490414..26499413 (30.0 hours)", pool results stored here in micro-USDC.
FIRST_BLOCK, LAST_BLOCK = 26_490_414, 26_499_413
SWAPS = 883
HOURS = "30.0"
RESULTS = (
    ("12 s before", 2_047_420_000),
    ("At block time", 301_720_000),
    ("12 s after", -18_310_000),
    ("1 min after", 388_640_000),
    ("5 min after", 622_550_000),
)


def result_label(micro_usdc):
    whole, fraction = divmod(abs(micro_usdc), USDC)
    sign = "−" if micro_usdc < 0 else "+"
    return f"{sign}{whole:,}.{fraction // 10_000:02d}"


def render():
    zero = 48
    rows = []
    for index, (when, result) in enumerate(RESULTS):
        label_y = 119 + 38 * index
        end = zero + result * 120 / (1000 * USDC)
        color = "#ae702d" if result < 0 else "#307da2"
        rows.append(f'''  <text x="16" y="{label_y}">{when}</text>
  <text x="304" y="{label_y}" text-anchor="end">{result_label(result)}</text>
  <path d="M{zero} {label_y + 5}v12" stroke="currentColor"/>
  <path d="M{zero} {label_y + 11}H{end:.2f}" stroke="{color}" stroke-width="3"/>
  <circle cx="{end:.2f}" cy="{label_y + 11}" r="4" fill="{color}"/>''')
    marks = "\n".join(rows)
    title = "Twelve seconds change the sign"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 320"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">The same swaps show a pool gain at the block timestamp and a loss at the Binance price twelve seconds later.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="320" fill="white"/>
  <text x="16" y="27" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="49">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <text x="16" y="69">{SWAPS} swaps over {HOURS} hours</text>
  <text x="16" y="96" font-weight="bold">Binance price read</text>
  <text x="304" y="96" text-anchor="end" font-weight="bold">Pool result (USDC)</text>
{marks}
  <path d="M16 295h288 M{zero} 295v5 M168 295v5 M288 295v5" fill="none" stroke="currentColor"/>
  <text x="{zero}" y="314" text-anchor="middle">0</text>
  <text x="168" y="314" text-anchor="middle">1,000</text>
  <text x="288" y="314" text-anchor="middle">2,000</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "price-read-time.svg").write_text(render(), encoding="utf-8", newline="\n")
