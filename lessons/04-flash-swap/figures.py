"""Draw the fork comparison from the lesson's recorded results."""

from pathlib import Path

WETH = 10**18

# README.md, "Observed on a fork of block 26499359". Balances and profit are in wei.
BLOCK = 26_499_359
PROFIT_WEI = 326_701_945_663_677_274
TRADES = (
    ("Own funds", 50 * WETH, 156_185),
    ("Flash swap", 0, 247_252),
)
BASE_GAS_EXCLUDED = 21_000


def render():
    whole, fraction = divmod(PROFIT_WEI, WETH)
    rows = []
    for index, (name, start_wei, gas) in enumerate(TRADES):
        label_y = 157 + 42 * index
        width = 288 * gas / 250_000
        rows.append(f'''  <text x="16" y="{label_y}">{name} ({start_wei // WETH} WETH at start)</text>
  <text x="304" y="{label_y}" text-anchor="end">{gas:,}</text>
  <rect x="16" y="{label_y + 7}" width="{width:.2f}" height="11" fill="#307da2"/>''')
    bars = "\n".join(rows)
    title = "Same profit, more gas"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 280"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">The zero-balance flash swap earns the same WETH before gas as the self-funded trade, but uses more gas.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="280" fill="white"/>
  <text x="16" y="27" font-size="20" font-weight="bold">{title}</text>
  <text x="16" y="49">Fork of block {BLOCK}</text>
  <text x="16" y="80">Profit before gas on either trade</text>
  <text x="16" y="104" font-size="20" font-weight="bold">{whole}.{fraction:018d} WETH</text>
  <text x="16" y="135" font-weight="bold">Gas used per call</text>
{bars}
  <path d="M16 234v-5h288v5 M160 229v5" fill="none" stroke="currentColor"/>
  <text x="16" y="249">0</text>
  <text x="160" y="249" text-anchor="middle">125,000</text>
  <text x="304" y="249" text-anchor="end">250,000</text>
  <text x="16" y="272">Excludes the {BASE_GAS_EXCLUDED:,} gas per transaction.</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "funding-and-gas.svg").write_text(render(), encoding="utf-8", newline="\n")
