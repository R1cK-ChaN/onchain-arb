"""Draw fee-recipient balance components and transaction positions in the sample."""

import argparse
from pathlib import Path

ETH = 10**18

# Block totals and zero-priority-fee counts from the README's observed window.
FIRST_BLOCK, LAST_BLOCK = 26_527_910, 26_527_999
PRIORITY_WEI = 1_079_743_694_734_015_683
RESIDUAL_WEI = 2_398_359_889_467_718_999
FIRST_THREE = (91, 270)
LATER = (842, 27_514)


def eth_label(wei):
    return f"{wei / ETH:.4f} ETH"


def render(first=FIRST_BLOCK, last=LAST_BLOCK, priority_wei=PRIORITY_WEI,
           residual_wei=RESIDUAL_WEI, top=FIRST_THREE, rest=LATER):
    bar_width = 288
    total = priority_wei + residual_wei
    balance_description = "priority fees plus the residual totalled zero"
    if total:
        share_text = f"{residual_wei / total:.1%}"
        balance_description = f"the adjusted residual was {share_text} of priority fees plus the residual"
    if total > 0 and residual_wei >= 0:
        priority_width = bar_width * priority_wei / total
        split = 16 + priority_width
        balance_bars = f'''  <rect x="16" y="136" width="{priority_width:.2f}" height="16" fill="#307da2"/>
  <rect x="{split:.2f}" y="136" width="{bar_width - priority_width:.2f}" height="16" fill="#ae702d"/>
  <path d="M{split:.2f} 136v16" stroke="currentColor"/>
  <path d="M{split:.2f} 157v5H304v-5" fill="none" stroke="currentColor"/>
  <text x="{(split + 304) / 2:.2f}" y="180" text-anchor="middle">{share_text} of total</text>'''
    else:
        balance_bars = f'  <text x="16" y="166">Priority fees + residual: {eth_label(total)}</text>'
    rows = []
    positions = (("First three positions", top), ("All later positions", rest))
    for index, (position, (zero, count)) in enumerate(positions):
        label_y = 236 + 36 * index
        rate = f"{zero / count:.1%}" if count else "n/a"
        width = bar_width * zero / count if count else 0
        rows.append(f'''  <text x="16" y="{label_y}">{position}</text>
  <text x="304" y="{label_y}" text-anchor="end">{rate}</text>
  <rect x="16" y="{label_y + 6}" width="{width:.2f}" height="10" fill="#307da2"/>''')
    bars = "\n".join(rows)
    balance_title = f"Adjusted residual of {eth_label(residual_wei)}"
    position_title = "Zero tips by transaction position"
    if top[0] * rest[1] > rest[0] * top[1]:
        position_title = "Zero tips were more common early"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 324"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{balance_title}. {position_title}.</title>
  <desc id="desc">In blocks {first}–{last}, {balance_description}. The lower bars compare the share of zero-tip transactions in the first three positions with the share in later positions.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="324" fill="white"/>
  <g font-size="15" font-weight="bold">
    <text x="16" y="22">{balance_title}</text>
    <text x="16" y="41">{position_title}</text>
  </g>
  <text x="16" y="60">Blocks {first}–{last}</text>
  <text x="16" y="80" font-weight="bold">Fee recipient balance accounting</text>
  <text x="16" y="106">Priority fees</text>
  <text x="304" y="106" text-anchor="end">Adjusted residual</text>
  <text x="16" y="126">{eth_label(priority_wei)}</text>
  <text x="304" y="126" text-anchor="end">{eth_label(residual_wei)}</text>
{balance_bars}
  <text x="16" y="211" font-weight="bold">Transactions with no priority fee (%)</text>
{bars}
  <path d="M16 301v-5h288v5 M160 296v5" fill="none" stroke="currentColor"/>
  <text x="16" y="315">0%</text>
  <text x="160" y="315" text-anchor="middle">50%</text>
  <text x="304" y="315" text-anchor="end">100%</text>
</svg>
'''


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="recompute the published figure from raw RPC evidence")
    parser.add_argument("--output", type=Path, help="output SVG path (offline default: data/offline.svg)")
    args = parser.parse_args(argv)
    if args.offline:
        from payments import DATA, main as replay

        output = args.output or DATA / "offline.svg"
        replay(["--offline", "--to-block", str(LAST_BLOCK), "--blocks", str(LAST_BLOCK - FIRST_BLOCK + 1),
                "--check-finalized", "--figure", str(output)])
    else:
        output = args.output or Path(__file__).resolve().parent / "figures" / "payments-and-position.svg"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(render(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
