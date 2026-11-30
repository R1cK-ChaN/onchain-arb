from pathlib import Path


# README.md, "Observed at blocks 20460000–20460199", bonus shares table
# and the paragraph immediately below it. Shares are percentages of BONUS.
BLOCKS = "20460000–20460199"
BONUS = "$41,640.23"
RECIPIENT_SHARE = 65.95
SHARES = (
    ("Direct ETH to fee recipients", 65.16, "#168579"),
    ("Priority fees to fee recipients", 0.79, "#168579"),
    ("Gas burned", 6.63, "#6e7f91"),
    ("Left before trading costs", 27.42, "#6e7f91"),
)


def bonus_split():
    title = "Liquidation bonus by destination"
    finding = f"{RECIPIENT_SHARE:.2f}% went to block fee recipients"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="317" viewBox="0 0 360 317"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">Ethereum blocks {BLOCKS}. {finding}, mostly as direct ETH payments.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="27" font-size="21" font-weight="bold">{title}</text>
  <text x="16" y="51">Ethereum blocks {BLOCKS}</text>
  <text x="16" y="83" font-weight="bold">{finding}</text>"""]

    left, plot_width = 18, 324
    for row, (label, share, color) in enumerate(SHARES):
        y = 111 + 43 * row
        width = plot_width * share / 100
        parts.extend([
            f'  <text x="{left}" y="{y}">{label}</text>',
            f'  <text x="{left + plot_width}" y="{y}" text-anchor="end">{share:.2f}%</text>',
            f'  <rect x="{left}" y="{y + 5}" width="{width:.2f}" height="12" fill="{color}"/>',
        ])

    parts.append(f'  <path d="M{left} 267h{plot_width}" stroke="currentColor"/>')
    for tick in (0, 25, 50, 75, 100):
        x = left + plot_width * tick // 100
        parts.append(f'  <path d="M{x} 267v4" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="287" text-anchor="middle">{tick}</text>')
    parts.append(f'  <text x="180" y="310" text-anchor="middle">Share of {BONUS} at oracle prices (%)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "bonus-split.svg").write_bytes(bonus_split().encode("utf-8"))
