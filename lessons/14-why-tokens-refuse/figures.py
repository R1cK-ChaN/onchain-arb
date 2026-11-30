from pathlib import Path


# README.md, "Observed at block 26527315": pools that credited the buyer,
# tokens with a round-trip gain, and tokens that cleared the census gas allowance.
BLOCK = 26_527_315
PAYOUTS = (
    ("Both pools", 11),
    ("Cheaper pool only", 1),
    ("Dearer pool only", 2),
    ("Neither pool", 13),
)
GAINS = (("At the census input", 0), ("At a smaller input", 4))
CLEARED_ALLOWANCE = 0


def payout_and_gains():
    total = sum(count for _, count in PAYOUTS)
    title = "Pool payouts and round-trip gains"
    left = 151
    unit = 12
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="359" viewBox="0 0 360 359"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Payouts count tokens for which a tested swap increased the buyer's balance.
  Gains count tokens for which a tested round trip returned more WETH than it cost before gas.</desc>
  <style>:root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}</style>
  <text x="12" y="26" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="50">{total} candidate tokens · Local fork of block {BLOCK}</text>"""]

    for heading, top, counts, color in (
        ("Pools that paid the buyer", 82, PAYOUTS, "#168579"),
        ("Round trips that gained WETH before gas", 226, GAINS, "#6e7f91"),
    ):
        parts.append(f'  <text x="12" y="{top}" font-weight="bold">{heading}</text>')
        bottom = top + 25 * len(counts) + 8
        parts.append(f'  <path d="M{left} {top + 10}V{bottom}" stroke="currentColor"/>')
        for index, (label, count) in enumerate(counts):
            center = top + 24 + index * 25
            width = unit * count
            parts.extend([
                f'  <text x="12" y="{center + 5}">{label}</text>',
                f'  <rect x="{left}" y="{center - 6}" width="{width}" height="12" fill="{color}"/>',
                f'  <text x="{left + width + 7}" y="{center + 5}">{count}</text>',
            ])

    baseline = 284
    ticks = (0, 7, 14)
    parts.append(f'  <path d="M{left} {baseline}h{unit * ticks[-1]}" stroke="currentColor"/>')
    for tick in ticks:
        x = left + unit * tick
        parts.append(f'  <path d="M{x} {baseline}v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="305" text-anchor="middle">{tick}</text>')
    parts.append(f'  <text x="{left + unit * 7}" y="324" text-anchor="middle">Number of tokens</text>')
    parts.append(f'  <text x="12" y="350">{CLEARED_ALLOWANCE} of the {GAINS[1][1]} cleared the census gas allowance.</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "payouts-and-gains.svg").write_bytes(payout_and_gains().encode("utf-8"))
