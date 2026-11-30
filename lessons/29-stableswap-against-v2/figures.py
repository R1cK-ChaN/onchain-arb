from math import log10
from pathlib import Path


# README.md, "Observed at block 16805000", average quoted output table.
# USDC input, Curve DAI per USDC, V2 DAI per USDC (after fees).
BLOCK = 16_805_000
QUOTES = (
    (1,           0.97953959, 0.97358218),
    (1_000,       0.97953911, 0.97352367),
    (10_000,      0.97953475, 0.97299683),
    (100_000,     0.97949107, 0.96775967),
    (1_000_000,   0.97904420, 0.91833044),
    (10_000_000,  0.97327849, 0.60786018),
    (40_000_000,  0.87499279, 0.28579130),
    (100_000_000, 0.40457661, 0.13875514),
)
# Same section, fork results table, "Curve then V2" column (USDC).
INPUT = "750.841279"
GROSS = "+0.034278"
NET = "−15.562594"


def x_position(usdc):
    return 45 + 286 * log10(usdc) / log10(QUOTES[-1][0])


def y_position(rate):
    return 256 - 150 * rate


def quotes_by_size():
    title = "Buying DAI with USDC"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="376" viewBox="0 0 360 376"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">At block {BLOCK}, the Curve quote stays nearly flat through one million USDC while the Uniswap V2 quote falls. At a size giving the maximum gross profit, the Curve-first round trip loses money after gas.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .curve {{ stroke: #168579; fill: none; }}
    .v2 {{ stroke: #ac651c; fill: none; stroke-dasharray: 5 3; }}
    .v2-point {{ fill: #ac651c; }}
  </style>
  <text x="12" y="25" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="47">Ethereum block {BLOCK}</text>
  <path d="M12 68h27" class="curve" stroke-width="2.5"/>
  <circle cx="25.5" cy="68" r="4" class="curve" stroke-width="2"/>
  <text x="46" y="73">Curve 3pool</text>
  <path d="M171 68h27" class="v2" stroke-width="2.5"/>
  <rect x="182" y="65.5" width="5" height="5" class="v2-point"/>
  <text x="205" y="73">Uniswap V2</text>
  <text x="12" y="95">Average quote after fees (DAI per USDC)</text>
  <path d="M45 106V256H331" fill="none" stroke="currentColor"/>"""]

    for rate in (0, 0.25, 0.50, 0.75, 1):
        y = y_position(rate)
        parts.append(f'  <path d="M40 {y}h5" stroke="currentColor"/>')
        parts.append(f'  <text x="35" y="{y + 5}" text-anchor="end">{rate:.2f}</text>')
    for usdc, label in ((1, "1"), (1_000, "1k"), (1_000_000, "1M"), (100_000_000, "100M")):
        x = x_position(usdc)
        parts.append(f'  <path d="M{x} 256v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="278" text-anchor="middle">{label}</text>')
    parts.append('  <text x="188" y="299" text-anchor="middle">USDC input (log scale)</text>')

    for column, series in ((1, "curve"), (2, "v2")):
        points = [(x_position(row[0]), y_position(row[column])) for row in QUOTES]
        coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        parts.append(f'  <polyline points="{coords}" class="{series}" stroke-width="2.5"/>')
        for x, y in points:
            if series == "curve":
                parts.append(f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="4" class="curve" stroke-width="2"/>')
            else:
                parts.append(f'  <rect x="{x - 2.5:.2f}" y="{y - 2.5:.2f}" width="5" height="5" class="v2-point"/>')

    parts.append(f"""  <text x="12" y="326" font-weight="bold">Curve → V2 round trip at {INPUT} USDC</text>
  <text x="12" y="349">Max gross profit</text>
  <text x="195" y="349">After gas</text>
  <text x="12" y="369" font-weight="bold">{GROSS} USDC</text>
  <text x="195" y="369" font-weight="bold">{NET} USDC</text>
</svg>""")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "quotes-by-size.svg").write_bytes(quotes_by_size().encode("utf-8"))
