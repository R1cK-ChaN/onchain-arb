"""Draw the observed direct shares from the lesson README."""

from pathlib import Path


# README.md, "Observed on blocks 26527006–26527505", after the payment table.
# All six percentages use fee-recipient income (priority plus direct).
FIRST_BLOCK, LAST_BLOCK = 26527006, 26527505
WINDOW_SHARE = 28.37
BOOTSTRAP_LOW, BOOTSTRAP_HIGH = 17.40, 45.98
BLOCK_MEDIAN = 12.63
FIRST_QUARTILE, THIRD_QUARTILE = 2.31, 35.79


def x(percent):
    """Map the shared 0–50% axis to SVG coordinates."""
    return 20 + 320 * percent / 50


def direct_share():
    title = f"Direct payments over {LAST_BLOCK - FIRST_BLOCK + 1} blocks"
    low, high = x(BOOTSTRAP_LOW), x(BOOTSTRAP_HIGH)
    first, third = x(FIRST_QUARTILE), x(THIRD_QUARTILE)
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="306" viewBox="0 0 360 306"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">Direct payments supplied {WINDOW_SHARE:.2f}% of total fee-recipient income. The median of the per-block shares was {BLOCK_MEDIAN:.2f}%.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="27" font-size="21" font-weight="bold">{title}</text>
  <text x="16" y="50">Blocks {FIRST_BLOCK}–{LAST_BLOCK}</text>

  <text x="16" y="84" font-weight="bold">Whole-window share</text>
  <text x="{x(WINDOW_SHARE):.2f}" y="105" text-anchor="middle">{WINDOW_SHARE:.2f}%</text>
  <path d="M{low:.2f} 117H{high:.2f} M{low:.2f} 112v10 M{high:.2f} 112v10"
        stroke="#168579" stroke-width="2.5" fill="none"/>
  <circle cx="{x(WINDOW_SHARE):.2f}" cy="117" r="5.5" fill="#168579"/>
  <text x="16" y="146">95% bootstrap interval</text>
  <text x="344" y="146" text-anchor="end">{BOOTSTRAP_LOW:.2f}%–{BOOTSTRAP_HIGH:.2f}%</text>

  <text x="16" y="181" font-weight="bold">Per-block median</text>
  <text x="{x(BLOCK_MEDIAN):.2f}" y="202" text-anchor="middle">{BLOCK_MEDIAN:.2f}%</text>
  <rect x="{first:.2f}" y="210" width="{third - first:.2f}" height="10" fill="#6e7f91"/>
  <path d="M{x(BLOCK_MEDIAN):.2f} 207v16" stroke="currentColor" stroke-width="3"/>
  <text x="16" y="244">Middle half of blocks</text>
  <text x="344" y="244" text-anchor="end">{FIRST_QUARTILE:.2f}%–{THIRD_QUARTILE:.2f}%</text>

  <path d="M20 259H340" stroke="currentColor"/>"""]
    for tick in range(0, 51, 10):
        position = x(tick)
        parts.append(f'  <path d="M{position:g} 259v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{position:g}" y="280" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="180" y="300" text-anchor="middle">Direct share of fee-recipient income (%)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "direct-share.svg").write_bytes(direct_share().encode("utf-8"))
