"""Draw the observed selling-side gains without polling the books."""

from pathlib import Path

MICRO = 1_000_000

# README.md, "Observed on 2026-11-26", selling side: quoted gains for 100
# sets in states with a bid sum above 1. Amounts are in millionths of a pUSD.
WINDOW = "2026-11-26, 12:45:12–12:55:13 UTC"
TOTAL_STATES = 4_500
ABOVE_ONE = 675
SETS = 100
GAINS = (
    ("Median before fees", 1_700_000),
    ("Median after fees", -2_870_000),
    ("Best after fees", -780_000),
)


def position(gain):
    return 184 + 45 * gain / MICRO


def quoted_gains():
    zero = position(0)
    rows = []
    for index, (label, gain) in enumerate(GAINS):
        row = 102 + 43 * index
        end = position(gain)
        color = "#b57324" if gain > 0 else "#287ea8"
        label_x, anchor = (end + 6, "start") if gain > 0 else (end - 6, "end")
        amount = f"{gain / MICRO:+.2f}".replace("-", "−")
        rows.append(f"""  <text x="12" y="{row - 13}">{label}</text>
  <rect x="{min(zero, end):g}" y="{row - 4}" width="{abs(end - zero):g}" height="8" fill="{color}"/>
  <text x="{label_x:g}" y="{row + 4}" text-anchor="{anchor}">{amount}</text>""")

    ticks = []
    for whole in range(-3, 3):
        tick = position(whole * MICRO)
        label = f"{whole:+d}".replace("-", "−") if whole else "0"
        ticks.append(f"""  <path d="M{tick:g} 207v4" stroke="currentColor"/>
  <text x="{tick:g}" y="227" text-anchor="middle">{label}</text>""")

    plot = "\n".join(rows + ticks)
    title = "Fees erased the quoted gains"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="325" viewBox="0 0 320 260"
     role="img" aria-labelledby="title" aria-describedby="desc"
     font-family="'Source Sans 3', system-ui, sans-serif" font-size="13" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Among the {ABOVE_ONE} event states with bids totaling over 1 pUSD, even the best quoted gain per {SETS} sets was negative after taker fees.</desc>
  <style>
    svg:root {{ color: #24292f; background-color: white; }}
    @media (prefers-color-scheme: dark) {{
      svg:root {{ color: #f0f6fc; background-color: #0d1117; }}
    }}
  </style>
  <text x="12" y="25" font-size="18" font-weight="bold">{title}</text>
  <text x="12" y="46">{WINDOW}</text>
  <text x="12" y="65">Bid sums above 1 pUSD in {ABOVE_ONE} of {TOTAL_STATES:,} states</text>
  <path d="M{zero:g} 90V207 M{position(-3 * MICRO):g} 207H{position(2 * MICRO):g}" fill="none" stroke="currentColor"/>
{plot}
  <text x="160" y="249" text-anchor="middle">Quoted gain (pUSD per {SETS} sets)</text>
</svg>
"""


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "quoted-sale-gains.svg").write_bytes(quoted_gains().encode("utf-8"))
