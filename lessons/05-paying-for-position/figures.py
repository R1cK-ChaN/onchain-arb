"""Draw the fee split and transaction positions in the recorded block window."""

from pathlib import Path

ETH = 10**18

# README.md, "Observed on blocks 26499312..26499401 (90 blocks, 25,695 transactions)".
FIRST_BLOCK, LAST_BLOCK = 26_499_312, 26_499_401
PRIORITY_WEI = 2_835_500_000_000_000_000
DIRECT_WEI = 1_741_300_000_000_000_000
DIRECT_SHARE_TENTHS = 380
ZERO_PRIORITY_TENTHS = (("First three positions", 293), ("All later positions", 28))


def eth_label(wei):
    whole, fraction = divmod(wei, ETH)
    return f"{whole}.{fraction // 10**14:04d} ETH"


def percent(tenths):
    return f"{tenths // 10}.{tenths % 10}%"


def render():
    bar_width = 288
    priority_width = bar_width * PRIORITY_WEI / (PRIORITY_WEI + DIRECT_WEI)
    split = 16 + priority_width
    rows = []
    for index, (position, tenths) in enumerate(ZERO_PRIORITY_TENTHS):
        label_y = 236 + 36 * index
        width = bar_width * tenths / 1000
        rows.append(f'''  <text x="16" y="{label_y}">{position}</text>
  <text x="304" y="{label_y}" text-anchor="end">{percent(tenths)}</text>
  <rect x="16" y="{label_y + 6}" width="{width:.2f}" height="10" fill="#307da2"/>''')
    bars = "\n".join(rows)
    title = "What priority fees miss"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 324"
     role="img" aria-labelledby="title desc" font-family="Roboto, sans-serif" font-size="14"
     color="#1f2328" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Direct payments account for {percent(DIRECT_SHARE_TENTHS)} of recipient income. Zero priority fees are more common in the first three positions.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{
      svg {{ color: #e6edf3; }}
      .paper {{ fill: #0d1117; }}
    }}
  </style>
  <rect class="paper" width="320" height="324" fill="white"/>
  <text x="16" y="27" font-size="20" font-weight="bold">{title}</text>
  <text x="16" y="49">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>
  <text x="16" y="80" font-weight="bold">ETH received by fee recipients</text>
  <text x="16" y="106">Priority fees</text>
  <text x="304" y="106" text-anchor="end">Direct payments</text>
  <text x="16" y="126">{eth_label(PRIORITY_WEI)}</text>
  <text x="304" y="126" text-anchor="end">{eth_label(DIRECT_WEI)}</text>
  <rect x="16" y="136" width="{priority_width:.2f}" height="16" fill="#307da2"/>
  <rect x="{split:.2f}" y="136" width="{bar_width - priority_width:.2f}" height="16" fill="#ae702d"/>
  <path d="M{split:.2f} 136v16" stroke="currentColor"/>
  <path d="M{split:.2f} 157v5H304v-5" fill="none" stroke="currentColor"/>
  <text x="{(split + 304) / 2:.2f}" y="180" text-anchor="middle">{percent(DIRECT_SHARE_TENTHS)} of total</text>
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
