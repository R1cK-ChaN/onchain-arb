"""Draw the published position counts without the historical RPC cache."""

from pathlib import Path


# Individually charged positions in blocks 20,000,000–20,002,047.
# Each row gives the counts with a negative and a positive WETH remainder.
OUTCOMES = (
    ("LP transactions with a same-pool swap", 48, 27),
    ("LP transactions without a same-pool swap", 14, 7),
)


def position_outcomes():
    title = "Remainders with and without a same-pool LP swap"
    groups = " ".join(
        f"{label} accounted for {negative} positions with negative remainders and {positive} with positive remainders."
        for label, negative, positive in OUTCOMES
    )
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="500" height="267" viewBox="0 0 500 267"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">Ethereum blocks 20,000,000–20,002,047. {groups}
  Six other positions shared receipts in three pairs. One pair had a negative remainder and two were positive.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="27" font-size="19" font-weight="bold">{title}</text>
  <text x="12" y="51">Ethereum blocks 20,000,000–20,002,047</text>
  <text x="260" y="82" text-anchor="end" font-weight="bold">Negative</text>
  <text x="280" y="82" font-weight="bold">Positive</text>"""]

    origin = 270
    scale = 4  # pixels per position
    for index, (label, negative, positive) in enumerate(OUTCOMES):
        y = 117 + index * 55
        left = origin - negative * scale
        right = origin + positive * scale
        parts.extend((
            f'  <text x="12" y="{y - 10}">{label} ({negative + positive} positions)</text>',
            f'  <rect x="{left}" y="{y}" width="{negative * scale}" height="13" fill="#b46e37"/>',
            f'  <rect x="{origin}" y="{y}" width="{positive * scale}" height="13" fill="#168579"/>',
            f'  <path d="M{origin} {y - 3}v19" stroke="currentColor"/>',
            f'  <text x="{left - 7}" y="{y + 12}" text-anchor="end">{negative}</text>',
            f'  <text x="{right + 7}" y="{y + 12}">{positive}</text>',
        ))

    parts.extend((
        '  <text x="12" y="222">Six other positions shared receipts in three pairs.</text>',
        '  <text x="12" y="246">One pair had a negative remainder and two were positive.</text>',
        '</svg>',
    ))
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "position-outcomes.svg").write_bytes(position_outcomes().encode("utf-8"))
