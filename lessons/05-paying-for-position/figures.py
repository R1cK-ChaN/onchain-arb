"""Draw fee-recipient balance components and transaction positions in the sample."""

from pathlib import Path

ETH = 10**18

# Block totals and zero-priority-fee counts from the README's observed window.
FIRST_BLOCK, LAST_BLOCK = 26_527_910, 26_527_999
PRIORITY_WEI = 1_079_743_694_734_015_683
RESIDUAL_WEI = 2_398_359_889_467_718_999
ZERO_PRIORITY_COUNTS = (("First three positions", 91, 270), ("All later positions", 842, 27_514))


def eth_label(wei):
    return f"{wei / ETH:.4f} ETH"


def render():
    bar_width = 288
    total = PRIORITY_WEI + RESIDUAL_WEI
    residual_share = RESIDUAL_WEI / total
    priority_width = bar_width * PRIORITY_WEI / total
    split = 16 + priority_width
    rows = []
    for index, (position, zero, count) in enumerate(ZERO_PRIORITY_COUNTS):
        label_y = 236 + 36 * index
        rate = zero / count
        width = bar_width * rate
        rows.append(f'''  <text x="16" y="{label_y}">{position}</text>
  <text x="304" y="{label_y}" text-anchor="end">{rate:.1%}</text>
  <rect x="16" y="{label_y + 6}" width="{width:.2f}" height="10" fill="#307da2"/>''')
    bars = "\n".join(rows)
    balance_title = f"Adjusted residual of {eth_label(RESIDUAL_WEI)}"
    position_title = "Zero tips were more common early"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 324"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{balance_title}. {position_title}.</title>
  <desc id="desc">In blocks {FIRST_BLOCK}–{LAST_BLOCK}, the adjusted residual was {residual_share:.1%} of priority fees plus the residual. The lower bars compare the share of zero-tip transactions in the first three positions with the share in later positions.</desc>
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
  <text x="16" y="60">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <text x="16" y="80" font-weight="bold">Fee recipient balance accounting</text>
  <text x="16" y="106">Priority fees</text>
  <text x="304" y="106" text-anchor="end">Adjusted residual</text>
  <text x="16" y="126">{eth_label(PRIORITY_WEI)}</text>
  <text x="304" y="126" text-anchor="end">{eth_label(RESIDUAL_WEI)}</text>
  <rect x="16" y="136" width="{priority_width:.2f}" height="16" fill="#307da2"/>
  <rect x="{split:.2f}" y="136" width="{bar_width - priority_width:.2f}" height="16" fill="#ae702d"/>
  <path d="M{split:.2f} 136v16" stroke="currentColor"/>
  <path d="M{split:.2f} 157v5H304v-5" fill="none" stroke="currentColor"/>
  <text x="{(split + 304) / 2:.2f}" y="180" text-anchor="middle">{residual_share:.1%} of total</text>
  <text x="16" y="211" font-weight="bold">Transactions with no priority fee (%)</text>
{bars}
  <path d="M16 301v-5h288v5 M160 296v5" fill="none" stroke="currentColor"/>
  <text x="16" y="315">0%</text>
  <text x="160" y="315" text-anchor="middle">50%</text>
  <text x="304" y="315" text-anchor="end">100%</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "payments-and-position.svg").write_text(render(), encoding="utf-8", newline="\n")
