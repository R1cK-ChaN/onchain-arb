"""Compare two measures of stale prices at the same Binance close."""

from pathlib import Path


# README.md, "Observed on blocks 26527348–26527847". Both columns are
# hundredths of a percent of actual fees: fee-band profit and swap give-away.
FIRST_BLOCK, LAST_BLOCK = 26_527_348, 26_527_847
READINGS = (
    ("parent timestamp", 61, 7_855),
    ("block timestamp", 698, 10_207),
    ("block timestamp + 1s", 933, 10_567),
)


def percent(hundredths):
    return f"{hundredths / 100:.2f}%"


def render():
    left, width = 16, 325
    rows = []
    descriptions = []
    for index, (when, profit, giveaway) in enumerate(READINGS):
        top = 180 + index * 62
        rows.append(f'  <text x="{left}" y="{top}" font-weight="bold">Last close by {when}</text>')
        descriptions.append(f"At the {when}, the shares were {percent(profit)} and {percent(giveaway)}.")
        for value, offset, style in ((profit, 16, "profit"), (giveaway, 35, "giveaway")):
            end = left + width * value / 12_500
            level = top + offset
            rows.append(f'  <path class="{style}" d="M{left} {level}H{end:.2f}"/>')
            if style == "profit":
                rows.append(f'  <circle cx="{end:.2f}" cy="{level}" r="3.5" fill="#307da2"/>')
            rows.append(f'  <text x="{end + 8:.2f}" y="{level + 5}">{percent(value)}</text>')

    ticks = []
    for tick in range(0, 126, 25):
        position = left + width * tick // 125
        ticks.append(f'  <path d="M{position} 358v5" stroke="currentColor"/>')
        ticks.append(f'  <text x="{position}" y="379" text-anchor="middle">{tick}</text>')

    row_marks = "\n".join(rows)
    tick_marks = "\n".join(ticks)
    parent, block, later = (percent(giveaway) for _, _, giveaway in READINGS)
    title_lines = (
        f"Swap give-away rose from {parent}",
        f"of actual fees at the parent to {block}",
        f"at block time and {later} a second later",
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="410" height="414" viewBox="0 0 410 414"
     role="img" aria-labelledby="title desc" font-family="system-ui, sans-serif" font-size="14"
     color="#1e2c23" fill="currentColor">
  <title id="title">{' '.join(title_lines)}</title>
  <desc id="desc">Blocks {FIRST_BLOCK}–{LAST_BLOCK}. Each row uses the last completed one-second Binance candle. After-fee band profit and the before-fee give-away on actual swaps are shares of actual pool fees. {' '.join(descriptions)}</desc>
  <style>
    @media (prefers-color-scheme: dark) {{ svg {{ color: #f0f1e6; }} .paper {{ fill: #161d19; }} }}
    .profit {{ stroke: #307da2; stroke-width: 3; }}
    .giveaway {{ stroke: #ae702d; stroke-width: 8; }}
  </style>
  <rect class="paper" width="410" height="414" fill="#f8f7f1"/>
  <text font-size="16" font-weight="bold">
    <tspan x="16" y="26">{title_lines[0]}</tspan>
    <tspan x="16" y="46">{title_lines[1]}</tspan>
    <tspan x="16" y="66">{title_lines[2]}</tspan>
  </text>
  <text x="16" y="88">Uniswap V2 WETH/USDC vs. Binance close</text>
  <text x="16" y="108">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <path class="profit" d="M16 129h16"/><circle cx="32" cy="129" r="3.5" fill="#307da2"/>
  <text x="42" y="134">Fee-band profit after fees</text>
  <path class="giveaway" d="M16 149h19"/>
  <text x="42" y="154">Actual swaps, before-fee give-away</text>
{row_marks}
  <path d="M{left} 358h{width}" stroke="currentColor"/>
{tick_marks}
  <text x="16" y="403">Share of actual pool fees (%)</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "fee-measures.svg").write_bytes(render().encode("utf-8"))
