"""Draw the fork comparison from the lesson's recorded results."""

import argparse
from pathlib import Path
import sys

WETH = 10**18

# README.md, "Observed on a fork of block 26527219". Balances and profit are in wei.
BLOCK = 26_527_219
PROFIT_WEI = 320_952_741_832_085_754
TRADES = (
    ("Own funds", 50 * WETH, 148_634),
    ("Flash swap", 0, 247_339),
)


def render(block=BLOCK, profit_wei=PROFIT_WEI, trades=TRADES):
    whole, fraction = divmod(profit_wei, WETH)
    rows = []
    for index, (name, start_wei, gas) in enumerate(trades):
        label_y = 157 + 42 * index
        width = 288 * gas / 250_000
        rows.append(f'''  <text x="16" y="{label_y}">{name} ({start_wei // WETH} WETH at start)</text>
  <text x="304" y="{label_y}" text-anchor="end">{gas:,}</text>
  <rect x="16" y="{label_y + 7}" width="{width:.2f}" height="11" fill="#307da2"/>''')
    bars = "\n".join(rows)
    title = "Gas per call by funding method"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 280"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">On the recorded fork both routes earn the same WETH before gas. The bars show gas measured around each contract call.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="280" fill="white"/>
  <text x="16" y="27" font-size="18" font-weight="bold">{title}</text>
  <text x="16" y="49">Fork of block {block}</text>
  <text x="16" y="80">Profit before gas on either trade</text>
  <text x="16" y="104" font-size="20" font-weight="bold">{whole}.{fraction:018d} WETH</text>
  <text x="16" y="135" font-weight="bold">Gas used per call</text>
{bars}
  <path d="M16 234v-5h288v5 M160 229v5" fill="none" stroke="currentColor"/>
  <text x="16" y="249">0</text>
  <text x="160" y="249" text-anchor="middle">125,000</text>
  <text x="304" y="249" text-anchor="end">250,000</text>
  <text x="16" y="272">Timers cover the contract calls only.</text>
</svg>
'''


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="write the SVG from verified fork evidence to stdout")
    if parser.parse_args().offline:
        from measure import DATA, replay
        _, svg = replay(DATA)
        sys.stdout.buffer.write(svg)
    else:
        directory = Path(__file__).resolve().parent / "figures"
        directory.mkdir(exist_ok=True)
        (directory / "funding-and-gas.svg").write_text(render(), encoding="utf-8", newline="\n")
