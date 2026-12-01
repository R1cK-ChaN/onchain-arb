from decimal import Decimal
from pathlib import Path
from statistics import median


# README.md, "Observed": Base block, position, WETH gain and total fee (wei).
WETH_ROUTES = (
    (64_255_515, 116, 1_259_063_567_865, 1_204_369_596_141),
    (64_255_516, 17, 5_538_813_778_818, 3_924_428_207_501),
    (64_255_543, 34, 16_587_963_125_775, 2_376_817_814_361),
    (64_255_550, 9, 3_683_444_407_080, 3_246_423_540_715),
    (64_255_550, 21, 1_193_565_254_288, 1_110_556_872_708),
    (64_255_552, 34, 1_861_963_775_949, 1_567_493_539_532),
    (64_255_671, 14, 17_567_677_177_311, 11_073_186_233_413),
    (64_255_760, 104, 2_390_861_568_770, 2_250_044_567_179),
)

# Parent-to-end windows from "Reading the result". Ethereum uses lesson 21 at 272b8b7.
WINDOWS = (
    ("Base", "12:24:32.2–12:25:32.2", 12),
    ("Ethereum", "10:14:23–10:24:23", 12),
)
RATES = (
    ("Matches per minute", ("12.00", "1.20")),
    ("Matches per block", ("0.04", "0.24")),
)


def svg_header(title, description, height):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="{height}" viewBox="0 0 360 {height}"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">{description}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="19" font-weight="bold">{title}</text>"""


def base_loops(routes=WETH_ROUTES):
    title = "Fee as a share of gross WETH gain"
    shares = [Decimal(100 * fee) / gain for _, _, gain, fee in routes]
    share_labels = ", ".join(f"{share:.2f}%" for share in shares)
    description = (
        "Eight of the twelve matches in Base blocks 64,255,484 to 64,255,783 gained WETH. "
        f"In transaction order, their full fees as a percentage of gross WETH gain were {share_labels}."
    )
    parts = [svg_header(title, description, 396), """
  <text x="12" y="51">30 Nov 2026 · Base 64,255,484–64,255,783</text>
  <text x="12" y="75">The other four matches gained USDC.</text>
  <text x="12" y="109" font-weight="bold">Block · position</text>
  <text x="145" y="109" font-weight="bold">Fee / gross WETH gain</text>"""]
    for row, (block, position, _, _) in enumerate(routes):
        share = shares[row]
        y = 124 + 24 * row
        parts.append(f'  <text x="12" y="{y + 11}">{block:,} · {position}</text>')
        parts.append(f'  <rect x="145" y="{y}" width="140" height="12" fill="currentColor" opacity=".12"/>')
        parts.append(f'  <rect x="145" y="{y}" width="{share * 140 / 100:.2f}" height="12" fill="#168579"/>')
        parts.append(f'  <text x="348" y="{y + 11}" text-anchor="end">{share:.2f}%</text>')
    total_gain = sum(gain for _, _, gain, _ in routes)
    total_fee = sum(fee for _, _, _, fee in routes)
    combined = Decimal(100 * total_fee) / total_gain
    parts.append(f"""
  <path d="M12 325H348" stroke="currentColor" stroke-opacity=".45"/>
  <text x="12" y="353">Total fees / total gross WETH gain</text>
  <text x="348" y="353" text-anchor="end" font-weight="bold">{combined:.2f}%</text>
  <text x="12" y="378">Median fee share per WETH loop</text>
  <text x="348" y="378" text-anchor="end" font-weight="bold">{median(shares):.2f}%</text>
</svg>""")
    return "\n".join(parts) + "\n"


def match_rates(windows=WINDOWS, rates=RATES):
    title = "Matches per minute and per block"
    base_minute, eth_minute = rates[0][1]
    base_block, eth_block = rates[1][1]
    description = (
        "On 30 Nov 2026, the Base window covered 300 blocks in one minute. "
        "The archived Ethereum window covered 50 blocks in ten minutes. "
        f"Base averaged {base_minute} matches per minute and {base_block} per block. "
        f"Ethereum averaged {eth_minute} per minute and {eth_block} per block."
    )
    parts = [svg_header(title, description, 325), '  <text x="12" y="50">30 Nov 2026 · UTC</text>']
    for row, (chain, window, count) in enumerate(windows):
        y = 74 + row * 20
        parts.append(f'  <text x="12" y="{y}">{chain}</text>')
        parts.append(f'  <text x="92" y="{y}">{window} · {count} matches</text>')

    parts.append('  <text x="12" y="119">Ethereum uses the archived count at 272b8b7.</text>')

    for panel, (unit, values) in enumerate(rates):
        y = 154 + 101 * panel
        parts.append(f'  <text x="12" y="{y}" font-weight="bold">{unit}</text>')
        parts.append(f'  <path d="M92 {y + 10}v47" stroke="currentColor"/>')
        maximum = max(map(float, values))
        for row, ((chain, _, _), rate) in enumerate(zip(windows, values)):
            top = y + 15 + row * 24
            width = 190 * float(rate) / maximum if maximum else 0
            parts.append(f'  <text x="12" y="{top + 11}">{chain}</text>')
            parts.append(f'  <rect x="92" y="{top}" width="{width:.2f}" height="12" fill="#168579"/>')
            parts.append(f'  <text x="{99 + width:.2f}" y="{top + 11}">{rate}</text>')
        parts.append(f'  <text x="92" y="{y + 69}" text-anchor="middle">0</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "base-loops.svg").write_bytes(base_loops().encode("utf-8"))
    (directory / "match-rates.svg").write_bytes(match_rates().encode("utf-8"))
