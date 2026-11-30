from pathlib import Path


# README.md, "Reading the result", "First in which queue?": the row for
# swaps passing all retained tests on blocks 26527700..26527999.
BLOCKS = "26527700–26527999"
POSITIONS = (
    ("First swap in its pool and direction", 79),
    ("In the block's first three transactions", 1),
)

# README.md, "Observed on blocks 26527700..26527999", "Gross markout at
# each horizon": use the return in basis points in parentheses for each row.
SECONDS = (0, 1, 2, 5, 10)
RETURNS_BPS = (
    ("V2 USDC", (3.21, 4.18, 4.75, 4.96, 4.15)),
    ("V3 USDC", (1.63, 2.54, 2.92, 2.76, 2.61)),
    ("V3 USDT", (-0.09, 0.71, 1.10, 0.79, 0.95)),
    ("All pools", (0.91, 1.77, 2.16, 1.95, 1.92)),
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
                   "One appeared in the first three transactions of a block.")
    parts = [svg_header(title, description, 236)]

    for index, (label, count) in enumerate(POSITIONS):
        top = 89 + index * 51
        width = 300 * count / 80
        parts.append(f'  <text x="16" y="{top - 7}">{label}</text>')
        parts.append(f'  <rect x="16" y="{top}" width="{width:.2f}" height="14" fill="#168579"/>')
        parts.append(f'  <text x="{22 + width:.2f}" y="{top + 13}" font-weight="bold">{count}</text>')

    parts.append('  <path d="M16 173H316" fill="none" stroke="currentColor"/>')
    for tick in range(0, 81, 20):
        x = 16 + 300 * tick // 80
        parts.append(f'  <path d="M{x} 173v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="195" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="166" y="224" text-anchor="middle">Number of candidate swaps</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def gross_markout():
    title = f"Gross markout on {POSITIONS[0][1]} swaps"
    description = ("V2 USDC had the highest return at every horizon. V3 USDC stayed positive. "
                   "V3 USDT turned positive at one second. The combined return peaked "
                   "at 2.16 basis points at two seconds and ended at 1.92 at ten seconds.")
    parts = [svg_header(title, description, 350)]
    colors = {"V2 USDC": "#bb7235", "V3 USDC": "#507fb0",
              "V3 USDT": "#6e7f91", "All pools": "#168579"}
    top, bottom = 100, 292
    parts.append('  <text x="16" y="82">Volume-weighted return (basis points)</text>')
    parts.append(f'  <path d="M44 {top}V{bottom}H244" fill="none" stroke="currentColor"/>')
    for tick in range(5, -2, -1):
        y = top + 32 * (5 - tick)
        parts.append(f'  <path d="M44 {y}h-5" stroke="currentColor"/>')
        parts.append(f'  <text x="35" y="{y + 5}" text-anchor="end">{tick}</text>')
        if tick == 0:
            parts.append(f'  <path d="M44 {y}H244" stroke="currentColor" opacity=".5"/>')
    for second in SECONDS:
        x = 44 + 20 * second
        parts.append(f'  <path d="M{x} {bottom}v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="{bottom + 20}" text-anchor="middle">{second}</text>')
    for label, returns in RETURNS_BPS:
        points = [(44 + 20 * second, top + 32 * (5 - bps))
                  for second, bps in zip(SECONDS, returns, strict=True)]
        coordinates = " ".join(f"{x},{y:.2f}" for x, y in points)
        color = colors[label]
        weight = 3 if label == "All pools" else 2
        parts.append(f'  <polyline points="{coordinates}" fill="none" stroke="{color}" stroke-width="{weight}"/>')
        for x, y in points:
            parts.append(f'  <circle cx="{x}" cy="{y:.2f}" r="3.5" fill="{color}"/>')
        parts.append(f'  <text x="254" y="{points[-1][1] + 5:.2f}">{label}</text>')
    parts.append('  <text x="16" y="340">Time after block timestamp (s)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "candidate-positions.svg").write_bytes(candidate_positions().encode("utf-8"))
    (directory / "gross-markout.svg").write_bytes(gross_markout().encode("utf-8"))
