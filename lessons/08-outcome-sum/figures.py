"""Draw the observed cash surplus at the displayed bid sizes."""

from pathlib import Path

MICRO = 1_000_000

WINDOW = "2026-11-30, 12:05:44–12:06:45 UTC"
TOTAL_STATES = 450
ABOVE_ONE = 30
GAINS = (
    ("Median before fees", 1_700_000),
    ("Median after modeled fees", -2_860_070),
    ("Best after modeled fees", -2_860_070),
)


def position(gain):
    return 150 + 40 * gain / MICRO


def quoted_gains():
    zero = position(0)
    rows = []
    for index, (label, gain) in enumerate(GAINS):
        row = 119 + 43 * index
        end = position(gain)
        color = "#b57324" if gain > 0 else "#287ea8"
        amount = f"{gain / MICRO:+.5f}".replace("-", "−")
        rows.append(f"""  <text x="12" y="{row - 13}">{label}</text>
  <rect x="{min(zero, end):g}" y="{row - 4}" width="{abs(end - zero):g}" height="8" fill="{color}"/>
  <path d="M{zero:g} {row - 7}v14" stroke="currentColor"/>
  <text x="308" y="{row + 4}" text-anchor="end">{amount}</text>""")

    ticks = []
    for whole in range(-3, 3):
        tick = position(whole * MICRO)
        label = f"{whole:+d}".replace("-", "−") if whole else "0"
        ticks.append(f"""  <path d="M{tick:g} 223v4" stroke="currentColor"/>
  <text x="{tick:g}" y="242" text-anchor="middle">{label}</text>""")

    plot = "\n".join(rows + ticks)
    title = "Bid proceeds less split cost"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="345" viewBox="0 0 320 276"
     role="img" aria-labelledby="title" aria-describedby="desc"
     font-family="'Source Sans 3', system-ui, sans-serif" font-size="13" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Of {TOTAL_STATES} event polls, {ABOVE_ONE} had bids above 1 pUSD in total. Each covered 100 sets at the displayed bids. Fees are valued at 1 pUSD per USDC.</desc>
  <style>
    svg:root {{ color: #24292f; background-color: white; }}
    @media (prefers-color-scheme: dark) {{
      svg:root {{ color: #f0f6fc; background-color: #0d1117; }}
    }}
  </style>
  <text x="12" y="25" font-size="18" font-weight="bold">{title}</text>
  <text x="12" y="46">{WINDOW}</text>
  <text x="12" y="65">Bid sums above 1 pUSD in {ABOVE_ONE} of {TOTAL_STATES} polls</text>
  <text x="12" y="83">Displayed depth covered 100 sets in all {ABOVE_ONE}</text>
  <path d="M{position(-3 * MICRO):g} 223H{position(2 * MICRO):g}" fill="none" stroke="currentColor"/>
{plot}
  <text x="160" y="265" text-anchor="middle">Quoted cash less split cost (pUSD)</text>
</svg>
"""


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "quoted-sale-gains.svg").write_bytes(quoted_gains().encode("utf-8"))
