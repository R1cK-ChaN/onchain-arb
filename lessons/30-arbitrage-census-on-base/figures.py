from pathlib import Path


# README.md, "Observed": included Base blocks and gross gain per matched receipt.
FIRST_BLOCK = 64_234_373
LAST_BLOCK = 64_234_672
USDC_GAINS = (
    (64_234_472, "0.004957"),
    (64_234_559, "0.002432"),
    (64_234_649, "0.006522"),
)
WETH_BLOCK = 64_234_473
WETH_GAIN = "0.000002023264716533"

# README.md, "Reading the result": WETH fee share on Base and the two
# published rates in each window, measured from the preceding header.
WETH_FEE_SHARE = "97.87%"
WINDOWS = (
    ("Base", "11:14:10–11:15:10", 4),
    ("Ethereum", "10:14:23–10:24:23", 12),
)
RATES = (
    ("Matches per minute", ("4.00", "1.20")),
    ("Matches per block", ("0.01333", "0.24")),
)


def svg_header(title, description, height):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="{height}" viewBox="0 0 360 {height}"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">{description}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>"""


def block_x(block):
    return 16 + (block - FIRST_BLOCK) * 328 / (LAST_BLOCK - FIRST_BLOCK)


def base_loops():
    title = "Four loops in one Base minute"
    description = (
        f"Each dot is a matched transaction in Base blocks {FIRST_BLOCK:,} to {LAST_BLOCK:,}. "
        f"Three gained USDC. The loop in block {WETH_BLOCK:,} spent {WETH_FEE_SHARE} of its WETH gain on fees."
    )
    parts = [svg_header(title, description, 285), """
  <text x="12" y="50">30 Nov 2026 · Each dot is one transaction.</text>
  <text x="12" y="86" font-weight="bold">Gross gain (USDC)</text>
  <path d="M16 123H344" stroke="currentColor" stroke-opacity=".45"/>"""]
    for block, gain in USDC_GAINS:
        x = block_x(block)
        parts.append(f'  <text x="{x:.2f}" y="112" text-anchor="middle">{gain}</text>')
        parts.append(f'  <circle cx="{x:.2f}" cy="123" r="5" fill="#168579"><title>Block {block:,}</title></circle>')

    x = block_x(WETH_BLOCK)
    parts.append(f"""
  <text x="12" y="158" font-weight="bold">Gross gain (WETH)</text>
  <text x="{x:.2f}" y="183">{WETH_GAIN}</text>
  <path d="M16 195H344" stroke="currentColor" stroke-opacity=".45"/>
  <circle cx="{x:.2f}" cy="195" r="5" fill="#168579"><title>Block {WETH_BLOCK:,}</title></circle>
  <text x="{x:.2f}" y="219">{WETH_FEE_SHARE} spent on fees</text>
  <path d="M16 241v-5H344v5" fill="none" stroke="currentColor"/>
  <text x="16" y="259">{FIRST_BLOCK:,}</text>
  <text x="344" y="259" text-anchor="end">{LAST_BLOCK:,}</text>
  <text x="180" y="278" text-anchor="middle">Base block</text>
</svg>""")
    return "\n".join(parts) + "\n"


def match_rates():
    title = "Arbitrage matches by chain"
    description = "In these two windows Base had more matches per minute and Ethereum had more per block."
    parts = [svg_header(title, description, 305), '  <text x="12" y="50">30 Nov 2026 · UTC</text>']
    for row, (chain, window, count) in enumerate(WINDOWS):
        y = 74 + row * 20
        parts.append(f'  <text x="12" y="{y}">{chain}</text>')
        parts.append(f'  <text x="92" y="{y}">{window} · {count} matches</text>')

    for panel, (unit, rates) in enumerate(RATES):
        y = 132 + 101 * panel
        parts.append(f'  <text x="12" y="{y}" font-weight="bold">{unit}</text>')
        parts.append(f'  <path d="M92 {y + 10}v47" stroke="currentColor"/>')
        maximum = max(map(float, rates))
        for row, ((chain, _, _), rate) in enumerate(zip(WINDOWS, rates)):
            top = y + 15 + row * 24
            width = 190 * float(rate) / maximum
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
