from pathlib import Path


# README.md, "Reading the result", "First in which queue?": the row for
# swaps passing all retained tests on blocks 26527291..26527410.
BLOCKS = "26527291–26527410"
POSITIONS = (
    ("First swap in its pool and direction", 25),
    ("In the block's first three transactions", 0),
)

# README.md, "Observed on blocks 26527291..26527410", "Gross markout at
# each horizon": use the return in basis points in parentheses for each row.
SECONDS = (0, 1, 2, 5, 10)
RETURNS_BPS = (
    ("V2 USDC", (0.63, 0.63, 0.63, -0.89, -0.89)),
    ("V3 USDC", (0.71, 0.82, 1.49, 2.40, 1.25)),
    ("V3 USDT", (-4.26, -4.22, -3.92, -3.47, -4.14)),
    ("All pools", (-2.15, -2.08, -1.63, -0.99, -1.86)),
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
        width = count * 12
        parts.append(f'  <text x="16" y="{top - 7}">{label}</text>')
        parts.append(f'  <rect x="16" y="{top}" width="{width}" height="14" fill="#168579"/>')
        parts.append(f'  <text x="{22 + width}" y="{top + 13}" font-weight="bold">{count}</text>')

    parts.append('  <path d="M16 173H316" fill="none" stroke="currentColor"/>')
    for tick in range(0, 26, 5):
        x = 16 + tick * 12
        parts.append(f'  <path d="M{x} 173v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="195" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="166" y="224" text-anchor="middle">Number of candidate swaps</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def gross_markout():
    title = f"Gross markout on {POSITIONS[0][1]} swaps"
    description = ("V2 USDC turned negative at five seconds. V3 USDC stayed positive. "
                   "V3 USDT and the combined return stayed negative. The combined return "
                   "was closest to zero at five seconds.")
    parts = [
        svg_header(title, description, 380),
        '  <text x="16" y="84">Gross return (basis points)</text>',
        '  <path d="M40 110V318H240 M40 188H240" fill="none" stroke="currentColor"/>',
    ]
    for tick in range(-5, 4):
        y = 188 - 26 * tick
        parts.append(f'  <path d="M40 {y}h-5" stroke="currentColor"/>')
        parts.append(f'  <text x="30" y="{y + 5}" text-anchor="end">{tick}</text>')
    for second in SECONDS:
        x = 40 + 20 * second
        parts.append(f'  <path d="M{x} 318v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="340" text-anchor="middle">{second}</text>')
    colors = {"V2 USDC": "#bb7235", "V3 USDC": "#507fb0",
              "V3 USDT": "#6e7f91", "All pools": "#168579"}
    for label, returns in RETURNS_BPS:
        points = [(40 + 20 * second, 188 - 26 * bps) for second, bps in zip(SECONDS, returns)]
        coordinates = " ".join(f"{x},{y:.2f}" for x, y in points)
        combined = label == "All pools"
        color = colors[label]
        weight = 3 if combined else 2
        parts.append(f'  <polyline points="{coordinates}" fill="none" stroke="{color}" stroke-width="{weight}"/>')
        for x, y in points:
            parts.append(f'  <circle cx="{x}" cy="{y:.2f}" r="3.5" fill="{color}"/>')
        parts.append(f'  <text x="250" y="{points[-1][1] + 5:.2f}">{label}</text>')
    parts.append('  <text x="16" y="369">Time after block timestamp (s)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "candidate-positions.svg").write_bytes(candidate_positions().encode("utf-8"))
    (directory / "gross-markout.svg").write_bytes(gross_markout().encode("utf-8"))
