from pathlib import Path


# README.md, "Reading the result", "First in which queue?": the row for
# swaps passing all retained tests on blocks 26527738..26527857.
BLOCKS = "26527738–26527857"
POSITIONS = (
    ("First swap in its pool and direction", 19),
    ("In the block's first three transactions", 0),
)

# README.md, "Observed on blocks 26527738..26527857", "Gross markout at
# each horizon": use the return in basis points in parentheses for each row.
SECONDS = (0, 1, 2, 5, 10)
RETURNS_BPS = (
    ("V2 USDC", (-33.94, -33.94, -33.94, -33.94, -37.20)),
    ("V3 USDC", (-0.69, -0.26, 0.58, 0.93, 1.42)),
    ("V3 USDT", (-1.40, -1.20, -0.55, -0.46, -0.43)),
    ("All pools", (-1.10, -0.80, -0.07, 0.13, 0.35)),
)


def svg_header(title, description, height):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="{height}" viewBox="0 0 360 {height}"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">{description}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="16" y="50">Ethereum blocks {BLOCKS}</text>"""


def candidate_positions():
    title = "Where candidate swaps ranked"
    description = (f"All {POSITIONS[0][1]} candidates were first in their pool and direction. "
                   "None appeared in the first three transactions of a block.")
    parts = [svg_header(title, description, 236)]

    for index, (label, count) in enumerate(POSITIONS):
        top = 89 + index * 51
        width = count * 15
        parts.append(f'  <text x="16" y="{top - 7}">{label}</text>')
        parts.append(f'  <rect x="16" y="{top}" width="{width}" height="14" fill="#168579"/>')
        parts.append(f'  <text x="{22 + width}" y="{top + 13}" font-weight="bold">{count}</text>')

    parts.append('  <path d="M16 173H316" fill="none" stroke="currentColor"/>')
    for tick in range(0, 21, 5):
        x = 16 + tick * 15
        parts.append(f'  <path d="M{x} 173v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="195" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="166" y="224" text-anchor="middle">Number of candidate swaps</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def gross_markout():
    title = f"Gross markout on {POSITIONS[0][1]} swaps"
    description = ("V3 USDC turned positive at two seconds. V3 USDT stayed negative. "
                   "The combined return turned positive at five seconds. V2 USDC stayed "
                   "at -33.94 basis points through five seconds and ended at -37.20.")
    parts = [svg_header(title, description, 542)]
    colors = {"V2 USDC": "#bb7235", "V3 USDC": "#507fb0",
              "V3 USDT": "#6e7f91", "All pools": "#168579"}
    panels = (("V3 pools and combined (basis points)", 100, (2, 1, 0, -1, -2), RETURNS_BPS[1:]),
              ("V2 pool (basis points)", 292, (-32, -34, -36, -38), RETURNS_BPS[:1]))
    for heading, top, ticks, series in panels:
        bottom = top + 32 * (ticks[0] - ticks[-1])
        parts.append(f'  <text x="16" y="{top - 16}">{heading}</text>')
        parts.append(f'  <path d="M44 {top}V{bottom}H244" fill="none" stroke="currentColor"/>')
        for tick in ticks:
            y = top + 32 * (ticks[0] - tick)
            parts.append(f'  <path d="M44 {y}h-5" stroke="currentColor"/>')
            parts.append(f'  <text x="35" y="{y + 5}" text-anchor="end">{tick}</text>')
            if tick == 0:
                parts.append(f'  <path d="M44 {y}H244" stroke="currentColor" opacity=".5"/>')
        for second in SECONDS:
            x = 44 + 20 * second
            parts.append(f'  <path d="M{x} {bottom}v5" stroke="currentColor"/>')
            parts.append(f'  <text x="{x}" y="{bottom + 20}" text-anchor="middle">{second}</text>')
        for label, returns in series:
            points = [(44 + 20 * second, top + 32 * (ticks[0] - bps))
                      for second, bps in zip(SECONDS, returns, strict=True)]
            coordinates = " ".join(f"{x},{y:.2f}" for x, y in points)
            color = colors[label]
            weight = 3 if label == "All pools" else 2
            parts.append(f'  <polyline points="{coordinates}" fill="none" stroke="{color}" stroke-width="{weight}"/>')
            for x, y in points:
                parts.append(f'  <circle cx="{x}" cy="{y:.2f}" r="3.5" fill="{color}"/>')
            parts.append(f'  <text x="254" y="{points[-1][1] + 5:.2f}">{label}</text>')
    parts.append('  <text x="16" y="531">Time after block timestamp (s)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "candidate-positions.svg").write_bytes(candidate_positions().encode("utf-8"))
    (directory / "gross-markout.svg").write_bytes(gross_markout().encode("utf-8"))
