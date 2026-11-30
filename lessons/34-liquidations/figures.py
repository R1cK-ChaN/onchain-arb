from pathlib import Path


# From the replay's summary, in hundred millionths of a dollar.
BLOCKS = "20460000–20460199"
TOTALS = {
    "bonus_usd8": 4_164_023_364_064,
    "direct_usd8": 2_713_212_406_798,
    "tip_usd8": 33_003_904_171,
    "burn_usd8": 275_969_204_251,
    "residual_usd8": 1_141_837_848_844,
}
COMPONENTS = (
    ("Direct ETH to fee recipients", "direct_usd8", "#168579"),
    ("Priority fees to fee recipients", "tip_usd8", "#168579"),
    ("Gas burned", "burn_usd8", "#6e7f91"),
    ("Remainder before trading costs", "residual_usd8", "#6e7f91"),
)


def bonus_split():
    title = "Shares of the oracle-marked bonus"
    bonus = TOTALS["bonus_usd8"]
    recipient_share = 100 * (TOTALS["tip_usd8"] + TOTALS["direct_usd8"]) / bonus
    finding = f"Fee recipients received {recipient_share:.2f}%"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="317" viewBox="0 0 360 317"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">At Ethereum blocks {BLOCKS}, fee recipients received tips and direct ETH worth {recipient_share:.2f}% of the oracle-marked bonus.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="27" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="51">Ethereum blocks {BLOCKS}</text>
  <text x="16" y="83" font-weight="bold">{finding}</text>"""]

    left, plot_width = 18, 324
    for row, (label, key, color) in enumerate(COMPONENTS):
        y = 111 + 43 * row
        share = 100 * TOTALS[key] / bonus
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
    parts.append(f'  <text x="180" y="310" text-anchor="middle">Percent of the ${bonus / 10**8:,.2f} marked bonus</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "bonus-split.svg").write_bytes(bonus_split().encode("utf-8"))
