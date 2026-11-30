from pathlib import Path


# README.md, "Run it" and "Observed": inclusive block window.
FIRST_BLOCK = 20_000_000
LAST_BLOCK = 20_002_047

# README.md, opening summary and "Observed": positions supplying liquidity
# during a fill, individual remainders after costs, and positions sharing costs.
SUPPLIED_LIQUIDITY = 101
OUTCOMES = (
    ("Below break-even", 62, "#b46e37"),
    ("Above break-even", 34, "#168579"),
)
SHARED_COSTS = 6


def position_outcomes():
    individual = sum(count for _, count, _ in OUTCOMES)
    total = individual + SHARED_COSTS
    title = "JIT positions after costs"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="267" viewBox="0 0 360 267"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">The bars count individual positions by the sign of their remainder after gas and direct payments. Positions with shared costs are counted separately.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="27" font-size="22" font-weight="bold">{title}</text>
  <text x="12" y="52">Blocks {FIRST_BLOCK:,}–{LAST_BLOCK:,}</text>
  <text x="12" y="76">{SUPPLIED_LIQUIDITY} of {total} supplied liquidity during a fill.</text>
  <text x="12" y="113" font-weight="bold">{individual} positions with individual costs</text>"""]

    origin = 144
    scale = 3
    for index, (label, count, color) in enumerate(OUTCOMES):
        center = 139 + 29 * index
        width = scale * count
        parts.append(f'  <text x="12" y="{center + 5}">{label}</text>')
        parts.append(f'  <rect x="{origin}" y="{center - 6}" width="{width}" height="12" fill="{color}"/>')
        parts.append(f'  <text x="{origin + width + 5}" y="{center + 5}">{count}</text>')

    axis_width = scale * max(count for _, count, _ in OUTCOMES)
    parts.append(f'  <path d="M{origin} 126V187h{axis_width}" fill="none" stroke="currentColor"/>')
    for tick in (0, 20, 40, 60):
        x = origin + scale * tick
        parts.append(f'  <path d="M{x} 187v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="209" text-anchor="middle">{tick}</text>')
    parts.append(f'  <text x="{origin + axis_width // 2}" y="231" text-anchor="middle">Number of positions</text>')
    parts.append(f'  <text x="12" y="258">{SHARED_COSTS} positions shared transaction costs in pairs.</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "position-outcomes.svg").write_bytes(position_outcomes().encode("utf-8"))
