"""Compare two measures of stale prices at the same Binance close."""

from pathlib import Path


# README.md, "Observed on blocks 26524348–26527347". Both columns are
# hundredths of a percent of actual fees: fee-band profit and swap give-away.
FIRST_BLOCK, LAST_BLOCK = 26_524_348, 26_527_347
READINGS = (
    ("Last close by parent timestamp", 121, 3_956),
    ("Last close by block timestamp", 806, 5_513),
    ("Last close by block timestamp + 1s", 799, 5_563),
)


def render():
    left, width = 16, 230
    rows = []
    for index, (when, profit, giveaway) in enumerate(READINGS):
        top = 140 + index * 62
        rows.append(f'  <text x="{left}" y="{top}" font-weight="bold">{when}</text>')
        for value, offset, style in ((profit, 16, "profit"), (giveaway, 35, "giveaway")):
            end = left + width * value / 10_000
            level = top + offset
            percent = f"{value // 100}.{value % 100:02d}%"
            rows.append(f'  <path class="{style}" d="M{left} {level}H{end:.2f}"/>')
            if style == "profit":
                rows.append(f'  <circle cx="{end:.2f}" cy="{level}" r="3.5" fill="#307da2"/>')
            rows.append(f'  <text x="{end + 8:.2f}" y="{level + 5}">{percent}</text>')

    ticks = []
    for percent in (0, 50, 100):
        position = left + width * percent // 100
        ticks.append(f'  <path d="M{position} 318v5" stroke="currentColor"/>')
        ticks.append(f'  <text x="{position}" y="339" text-anchor="middle">{percent}</text>')

    row_marks = "\n".join(rows)
    tick_marks = "\n".join(ticks)
    title = "Two measures of stale prices"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="460" viewBox="0 0 320 368"
     role="img" aria-labelledby="title desc" font-family="system-ui, sans-serif" font-size="14"
     color="#1e2c23" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Each row uses the last completed one-second Binance candle at the indicated time. At the block timestamp, hypothetical fee-band profit after fees was 8.06% of actual fees. The before-fee give-away on actual swaps was 55.13%. The last row uses the close of the block's own second, observed one second later.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{ svg {{ color: #f0f1e6; }} .paper {{ fill: #161d19; }} }}
    .profit {{ stroke: #307da2; stroke-width: 3; }}
    .giveaway {{ stroke: #ae702d; stroke-width: 8; }}
  </style>
  <rect class="paper" width="320" height="368" fill="#f8f7f1"/>
  <text x="16" y="26" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="48">Uniswap V2 WETH/USDC vs. Binance close</text>
  <text x="16" y="68">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <path class="profit" d="M16 89h16"/><circle cx="32" cy="89" r="3.5" fill="#307da2"/>
  <text x="42" y="94">Fee-band profit after fees</text>
  <path class="giveaway" d="M16 109h19"/>
  <text x="42" y="114">Actual swaps, before-fee give-away</text>
{row_marks}
  <path d="M{left} 318h{width}" stroke="currentColor"/>
{tick_marks}
  <text x="16" y="360">Share of actual pool fees (%)</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "fee-measures.svg").write_bytes(render().encode("utf-8"))
