from pathlib import Path


# README.md, "Observed" (block range, starting tokens and gains above the fee).
# The opening paragraph confirms the two remaining WETH gains were below the fee.
FIRST_BLOCK = 26_527_148
LAST_BLOCK = 26_527_347
OUTCOMES = (
    ("WETH gain above execution fee", 25, "#168579"),
    ("WETH gain below execution fee", 2, "#b47629"),
    ("USDT gain, no comparison with ETH fee", 1, "#6e7f91"),
)


def gain_vs_fee():
    total = sum(count for _, count, _ in OUTCOMES)
    title = f"{total} atomic arbitrage transactions"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="268" viewBox="0 0 360 268"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">Each mark is one transaction, grouped by starting token and gross gain relative to its own execution fee.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="50">Ethereum blocks {FIRST_BLOCK:,}–{LAST_BLOCK:,}</text>"""]

    origin = 14
    step = 12
    for row, (label, count, color) in enumerate(OUTCOMES):
        top = 90 + row * 52
        parts.append(f'  <text x="{origin}" y="{top - 7}">{label}</text>')
        for index in range(count):
            x = origin + index * step
            parts.append(f'  <rect x="{x}" y="{top}" width="10" height="14" fill="{color}"/>')
        parts.append(f'  <text x="{origin + count * step + 4}" y="{top + 13}">{count}</text>')

    maximum = max(count for _, count, _ in OUTCOMES)
    parts.append(f'  <path d="M{origin} 218h{maximum * step}" stroke="currentColor"/>')
    for tick in range(0, maximum + 1, 5):
        x = origin + tick * step
        parts.append(f'  <path d="M{x} 218v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="239" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="180" y="261" text-anchor="middle">Transactions (one mark per transaction)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "gain-vs-fee.svg").write_bytes(gain_vs_fee().encode("utf-8"))
