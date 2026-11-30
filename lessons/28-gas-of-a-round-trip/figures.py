from pathlib import Path


# README.md, "Observed on a fork of block 26,499,325": receipt gas, in trial order.
BLOCK = 26_499_325
BASELINE_GAS = 152_974
VARIANTS = (
    ("Hold WETH in the contract", 150_936),
    ("Supply the quote in ABI calldata", 145_029),
    ("Pack the quote in Solidity", 145_195),
    ("Execute the packed quote in assembly", 142_814),
)


def gas_saved_by_step():
    title = "Receipt gas saved vs. prior version"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="318" viewBox="0 0 360 318"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Each bar compares receipt gas with the preceding version. Supplying the quote saved the most. Packing it in Solidity added gas.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="25" font-size="19" font-weight="bold">{title}</text>
  <text x="12" y="49">1 WETH round trip · fork of block {BLOCK:,}</text>"""]

    zero_x = 68
    units_per_pixel = 23
    previous_gas = BASELINE_GAS
    for index, (change, receipt_gas) in enumerate(VARIANTS):
        saved = previous_gas - receipt_gas
        previous_gas = receipt_gas
        end_x = zero_x + saved / units_per_pixel
        left = min(zero_x, end_x)
        width = abs(end_x - zero_x)
        color = "#168579" if saved >= 0 else "#b46a37"
        label_y = 83 + 44 * index
        parts.append(f'  <text x="12" y="{label_y}">{change}</text>')
        parts.append(f'  <text x="348" y="{label_y}" text-anchor="end" font-weight="bold">{saved:+,}</text>')
        parts.append(f'  <rect x="{left:.2f}" y="{label_y + 6}" width="{width:.2f}" height="11" fill="{color}"/>')
        parts.append(f'  <path d="M{zero_x} {label_y + 3}v17" stroke="currentColor"/>')

    ticks = (-1_000, 0, 3_000, 6_000)
    axis_start = zero_x + ticks[0] / units_per_pixel
    axis_end = zero_x + ticks[-1] / units_per_pixel
    parts.append(f'  <path d="M{axis_start:.2f} 242H{axis_end:.2f}" stroke="currentColor"/>')
    for tick in ticks:
        x = zero_x + tick / units_per_pixel
        parts.append(f'  <path d="M{x:.2f} 242v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:.2f}" y="264" text-anchor="middle">{tick:,}</text>')
    parts.append('  <text x="180" y="283" text-anchor="middle">Gas saved vs. preceding version</text>')
    parts.append(f'  <text x="12" y="309">Receipt gas fell from {BASELINE_GAS:,} to {previous_gas:,}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "gas-saved-by-step.svg").write_bytes(gas_saved_by_step().encode("utf-8"))
