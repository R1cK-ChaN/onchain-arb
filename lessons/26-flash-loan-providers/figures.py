from pathlib import Path


# README.md, "Observed on a fork of block 26527187", funding comparison.
BLOCK = 26_527_187
GAS_USED = (
    (("Own WETH",), 135_849),
    (("Uniswap V2", "flash swap"), 162_544),
    (("Balancer V2 Vault",), 192_151),
    (("Aave V3 Core",), 266_341),
)
AAVE_FEE_WETH = "0.002205851964688411"


def funding_costs():
    title = "Aave used the most gas"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="317" viewBox="0 0 360 317"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">The self-funded route used the least gas, followed by the Uniswap V2 flash swap, Balancer V2 Vault and Aave V3 Core. Only Aave charged an extra lender fee.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Same round trip on a fork of block {BLOCK}</text>
  <text x="12" y="79" font-weight="bold">Funding source</text>
  <path d="M140 87V220H308" fill="none" stroke="currentColor"/>"""]

    for index, (label_lines, gas) in enumerate(GAS_USED):
        center = 101 + index * 34
        label_y = center + 5 - (len(label_lines) - 1) * 8
        for line_number, line in enumerate(label_lines):
            parts.append(f'  <text x="12" y="{label_y + 16 * line_number}">{line}</text>')
        width = 168 * gas / 300_000
        parts.append(f'  <rect x="140" y="{center - 5}" width="{width:.2f}" height="10" fill="#168579"/>')
        parts.append(f'  <text x="{146 + width:.2f}" y="{center + 5}">{gas:,}</text>')

    for tick in (0, 100, 200, 300):
        x = 140 + 168 * tick // 300
        label = f"{tick}k" if tick else "0"
        parts.append(f'  <path d="M{x} 220v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="242" text-anchor="middle">{label}</text>')
    parts.append(f"""  <text x="224" y="264" text-anchor="middle">Gas per round trip</text>
  <text x="12" y="289">Only Aave charged an extra lender fee of</text>
  <text x="12" y="309">{AAVE_FEE_WETH} WETH.</text>
</svg>""")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "funding-costs.svg").write_bytes(funding_costs().encode("utf-8"))
