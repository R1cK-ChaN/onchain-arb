from pathlib import Path


# README.md, "Reading the result", "First in which queue?": the row for
# swaps passing all retained tests on blocks 26526888..26527187.
BLOCKS = "26526888–26527187"
POSITIONS = (
    ("First swap in its pool and direction", 97),
    ("In the block's first three transactions", 1),
)

# README.md, "Observed on blocks 26526888..26527187", "Gross markout at
# each horizon": use the return in basis points in parentheses for each row.
SECONDS = (0, 1, 2, 5, 10)
RETURNS_BPS = (
    ("V2 USDC", (2.78, 2.88, 2.97, 2.94, 1.93)),
    ("V3 USDC", (0.32, 0.91, 1.44, 1.61, 1.30)),
    ("V3 USDT", (-3.26, -2.91, -2.75, -2.37, -2.36)),
    ("All pools", (-1.76, -1.33, -1.02, -0.73, -0.88)),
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
                   f"Only {POSITIONS[1][1]} appeared in the first three transactions of its block.")
    parts = [svg_header(title, description, 236)]

    for index, (label, count) in enumerate(POSITIONS):
        top = 89 + index * 51
        width = count * 3
        parts.append(f'  <text x="16" y="{top - 7}">{label}</text>')
        parts.append(f'  <rect x="16" y="{top}" width="{width}" height="14" fill="#168579"/>')
        parts.append(f'  <text x="{22 + width}" y="{top + 13}" font-weight="bold">{count}</text>')

    parts.append('  <path d="M16 173H316" fill="none" stroke="currentColor"/>')
    for tick in range(0, 101, 25):
        x = 16 + tick * 3
        parts.append(f'  <path d="M{x} 173v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="195" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="166" y="224" text-anchor="middle">Number of candidate swaps</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def gross_markout():
    title = "Gross markout on 97 swaps"
    description = ("Both USDC pools had positive returns at each horizon. The USDT pool "
                   "and the combined return stayed negative. The combined return was closest "
                   "to zero at five seconds.")
    parts = [
        svg_header(title, description, 380),
        '  <text x="16" y="84">Gross return (basis points)</text>',
        '  <path d="M40 108V318H240 M40 198H240" fill="none" stroke="currentColor"/>',
    ]
    for tick in range(-4, 4):
        y = 198 - 30 * tick
        parts.append(f'  <path d="M40 {y}h-5" stroke="currentColor"/>')
        parts.append(f'  <text x="30" y="{y + 5}" text-anchor="end">{tick}</text>')
    for second in SECONDS:
        x = 40 + 20 * second
        parts.append(f'  <path d="M{x} 318v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="340" text-anchor="middle">{second}</text>')
    for label, returns in RETURNS_BPS:
        points = [(40 + 20 * second, 198 - 30 * bps) for second, bps in zip(SECONDS, returns)]
        coordinates = " ".join(f"{x},{y:.2f}" for x, y in points)
        combined = label == "All pools"
        color = "#168579" if combined else "#6e7f91"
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
