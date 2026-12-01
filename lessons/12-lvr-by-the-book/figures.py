"""Compare two measures of stale prices at the same Binance close."""

import argparse
from fractions import Fraction
from pathlib import Path


# README.md, "Observed on blocks 26519000–26527999". Both columns are
# hundredths of a percent of actual fees: fee-band profit and swap give-away.
FIRST_BLOCK, LAST_BLOCK = 26_519_000, 26_527_999
READINGS = (
    ("parent timestamp", 105, 3_352),
    ("block timestamp", 2_202, 8_379),
    ("block timestamp + 1s", 2_392, 8_674),
)


def percent(hundredths):
    return f"{hundredths / 100:.2f}%"


def replay_shares(**providers):
    from data_source import load_window
    from lvr import compare

    totals = compare(*load_window(FIRST_BLOCK, LAST_BLOCK, offline=True, **providers))
    readings = []
    for key, label in (("parent", "parent timestamp"), ("block", "block timestamp"),
                       ("1s later", "block timestamp + 1s")):
        row = totals[key]
        fees = row.full.fees
        if not fees:
            raise ValueError(f"cannot plot the {label} share of zero fees")
        readings.append((label, round(10_000 * row.profit / fees),
                         round(Fraction(10_000 * row.full.before_fees, fees))))
    return readings


def render(readings=READINGS):
    left, width = 16, 325
    rows = []
    descriptions = []
    for index, (when, profit, giveaway) in enumerate(readings):
        top = 180 + index * 62
        rows.append(f'  <text x="{left}" y="{top}" font-weight="bold">Last close by {when}</text>')
        descriptions.append(f"At the {when}, the shares were {percent(profit)} and {percent(giveaway)}.")
        for value, offset, style in ((profit, 16, "profit"), (giveaway, 35, "giveaway")):
            end = left + width * value / 10_000
            level = top + offset
            rows.append(f'  <path class="{style}" d="M{left} {level}H{end:.2f}"/>')
            if style == "profit":
                rows.append(f'  <circle cx="{end:.2f}" cy="{level}" r="3.5" fill="#307da2"/>')
            rows.append(f'  <text x="{end + 8:.2f}" y="{level + 5}">{percent(value)}</text>')

    ticks = []
    for tick in range(0, 101, 25):
        position = left + width * tick / 100
        ticks.append(f'  <path d="M{position} 358v5" stroke="currentColor"/>')
        ticks.append(f'  <text x="{position}" y="379" text-anchor="middle">{tick}</text>')

    row_marks = "\n".join(rows)
    tick_marks = "\n".join(ticks)
    _, block_profit, block_giveaway = readings[1]
    title_lines = (
        f"At block time, fee-band profit was {percent(block_profit)}",
        "of fees. The before-fee give-away on",
        f"actual swaps was {percent(block_giveaway)} of fees.",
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true",
                        help="recalculate from the recorded replies and write data/fee-measures.svg")
    parser.add_argument("--log-rpc", help="log endpoint used for the recording")
    parser.add_argument("--state-rpc", help="state endpoint used for the recording")
    args = parser.parse_args()
    readings = READINGS
    if args.offline:
        providers = {k: v for k, v in vars(args).items() if k.endswith("_rpc") and v}
        try:
            readings = replay_shares(**providers)
        except (OSError, ValueError, RuntimeError) as error:
            parser.exit(1, f"{error}\n")
    directory = Path(__file__).resolve().parent / ("data" if args.offline else "figures")
    directory.mkdir(exist_ok=True)
    (directory / "fee-measures.svg").write_bytes(render(readings).encode("utf-8"))
