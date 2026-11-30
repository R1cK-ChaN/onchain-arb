from math import log10
from pathlib import Path


# README.md, "Observed at block 26527474". The three integer gains in the
# method table are expressed here in wei. The text gives the rounded-up bound.
BLOCK = 26_527_474
UPPER_WEI = 43_582_551_673_970
ROUTE_GAINS_WEI = (
    ("Best single cycle", 24_954_763_287_748),
    ("Greedy cycles", 43_366_379_801_771),
    ("Joint integer replay", 43_582_551_672_504),
)


def shortfall_position(wei):
    # Spread 1,000 to 100 trillion wei across the width of the axis.
    return 20 + (log10(wei) - 3) * 320 / 11


def route_shortfalls():
    title = "Joint routing came closest"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="267" viewBox="0 0 360 267"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each dot shows how far a route's gross WETH gain fell short of the same upper bound. Farther left is closer to the bound.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Before gas at block {BLOCK:,}</text>
  <text x="12" y="70">Shared upper bound: {UPPER_WEI:,} wei</text>"""]

    for row, (route, gain) in enumerate(ROUTE_GAINS_WEI):
        y = 112 + row * 46
        shortfall = UPPER_WEI - gain
        parts.append(f'  <text x="12" y="{y - 10}">{route}</text>')
        parts.append(f'  <text x="348" y="{y - 10}" text-anchor="end">{shortfall:,} wei</text>')
        parts.append(f'  <path d="M20 {y}h320" stroke="currentColor" stroke-opacity=".45"/>')
        parts.append(f'  <circle cx="{shortfall_position(shortfall):.2f}" cy="{y}" r="5" fill="#168579"/>')

    parts.append('  <path d="M20 220h320" stroke="currentColor"/>')
    for wei, label in ((10**3, "1k"), (10**6, "1M"), (10**9, "1B"), (10**12, "1T"), (10**14, "100T")):
        x = shortfall_position(wei)
        parts.append(f'  <path d="M{x:g} 220v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:g}" y="239" text-anchor="middle">{label}</text>')
    parts.append('  <text x="180" y="261" text-anchor="middle">Shortfall from the bound (wei, log scale)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "route-shortfalls.svg").write_bytes(route_shortfalls().encode("utf-8"))
