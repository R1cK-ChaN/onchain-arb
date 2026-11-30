"""Draw the price gap and two-fee threshold at the block in the README."""

from pathlib import Path


# README.md, "Observed at block 26527856".
BLOCK = 26_527_856
GAP_BPS = 9.11
THRESHOLD_BPS = 60.27


def fee_band():
    left, right = 18, 378
    scale_max = 80
    scale = (right - left) / scale_max
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="396" height="210" viewBox="0 0 396 210"
     role="img" aria-labelledby="title desc" font-family="Roboto, Arial, sans-serif" font-size="15" fill="currentColor">
  <title id="title">Price gap and fee threshold</title>
  <desc id="desc">At block {BLOCK:,}, the price gap was {GAP_BPS:.2f} basis points. The threshold for covering the two swap fees was {THRESHOLD_BPS:.2f} basis points.</desc>
  <style>
    svg {{ color: #20262e; background: #fff; }}
    @media (prefers-color-scheme: dark) {{ svg {{ color: #e7edf3; background: #151a20; }} }}
  </style>
  <text x="{left}" y="27" font-size="21" font-weight="bold">Price gap and fee threshold</text>
  <text x="{left}" y="50">Block {BLOCK:,} · basis points</text>"""]
    for label, bps, y, color in (
        ("Observed price gap", GAP_BPS, 82, "#237f78"),
        ("Threshold for two swap fees", THRESHOLD_BPS, 131, "#ad6838"),
    ):
        parts.extend([
            f'  <text x="{left}" y="{y}">{label}</text>',
            f'  <text x="{right}" y="{y}" text-anchor="end">{bps:.2f} bps</text>',
            f'  <rect x="{left}" y="{y + 8}" width="{bps * scale:.2f}" height="12" fill="{color}"/>',
        ])
    parts.append(f'  <path d="M{left} 170 H{right}" stroke="currentColor"/>')
    for bps in range(0, scale_max + 1, 20):
        x = left + bps * scale
        parts.append(f'  <path d="M{x:g} 170 v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:g}" y="196" text-anchor="middle">{bps}</text>')
    parts.append("</svg>\n")
    return "\n".join(parts)


if __name__ == "__main__":
    output = Path(__file__).resolve().with_name("figures")
    output.mkdir(exist_ok=True)
    (output / "fee-band.svg").write_bytes(fee_band().encode("utf-8"))
