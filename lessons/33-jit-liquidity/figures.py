from decimal import Decimal
from pathlib import Path


# README.md, "Observed". Signed WETH wei for the position at block 20,002,064.
FEES = 1_977_527_639_406_383
PRINCIPAL_CHANGE = -5_863_647_722_156_420
FULL_TX_GAS = -37_112_840_890_965_647
DIRECT_ETH = 0


def position_outcomes():
    remainder = FEES + PRINCIPAL_CHANGE + FULL_TX_GAS + DIRECT_ETH
    rows = (
        ("Collected fees", FEES),
        ("Principal change", PRINCIPAL_CHANGE),
        ("Full transaction gas", FULL_TX_GAS),
        ("Direct ETH payment", DIRECT_ETH),
        ("Remainder", remainder),
    )
    parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="540" height="266" viewBox="0 0 540 266"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">PEW/WETH position account</title>
  <desc id="desc">Block 20,002,064. The marked principal decline exceeded the fees collected.
  Charging all gas for the two transactions left a negative remainder. Both also contained swaps.</desc>
  <style>
    :root { color-scheme: light dark; color: CanvasText; background-color: Canvas; }
  </style>
  <text x="12" y="28" font-size="22" font-weight="bold">PEW/WETH position account</text>
  <text x="12" y="52">Block 20,002,064 · WETH</text>''']

    zero = 385
    scale = 4500  # pixels per WETH
    parts.append(f'  <path d="M{zero} 69V232" stroke="currentColor"/>')
    for index, (label, amount) in enumerate(rows):
        y = 87 + 32 * index
        width = abs(amount) * scale // 10**18
        x = zero - width if amount < 0 else zero
        color = "#b46e37" if amount < 0 else "#168579"
        display = format(Decimal(amount).scaleb(-18), "+.6f").replace("-", "−") if amount else "0"
        parts.append(f'  <text x="12" y="{y + 5}">{label}</text>')
        parts.append(f'  <rect x="{x}" y="{y - 6}" width="{width}" height="12" fill="{color}"/>')
        parts.append(f'  <text x="528" y="{y + 5}" text-anchor="end">{display}</text>')

    parts.append(f'  <path d="M{zero - 180} 232h180" stroke="currentColor"/>')
    for x, tick in [(zero - 180, "−0.04"), (zero - 90, "−0.02"), (zero, "0")]:
        parts.append(f'  <path d="M{x} 232v4" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="255" text-anchor="middle">{tick}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "position-outcomes.svg").write_bytes(position_outcomes().encode("utf-8"))
