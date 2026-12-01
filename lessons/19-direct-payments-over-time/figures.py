"""Draw the observed net remainder shares from the lesson README."""

from pathlib import Path


# README.md, "Observed on blocks 26527619–26528118", after the amounts table.
# All six percentages use measured income (priority plus net remainder).
FIRST_BLOCK, LAST_BLOCK = 26527619, 26528118
WINDOW_SHARE = 41.65
BOOTSTRAP_LOW, BOOTSTRAP_HIGH = 28.69, 54.12
BLOCK_MEDIAN = 11.70
FIRST_QUARTILE, THIRD_QUARTILE = 1.41, 36.74
AXIS_MAX = 100


def x(percent):
    """Map a measured income share to the shared SVG axis."""
    return 20 + 320 * percent / AXIS_MAX


def direct_share(*, first_block=FIRST_BLOCK, last_block=LAST_BLOCK, window_share=WINDOW_SHARE,
                 interval=(BOOTSTRAP_LOW, BOOTSTRAP_HIGH),
                 quartiles=(FIRST_QUARTILE, BLOCK_MEDIAN, THIRD_QUARTILE)):
    """Render shares rounded to the two decimal places shown in the figure."""
    bootstrap_low, bootstrap_high = interval
    first_quartile, block_median, third_quartile = quartiles
    title = "Net remainder's share of income"
    description = (
        f"Across blocks {first_block}–{last_block}, the net remainder was {window_share:.2f}% "
        f"of measured recipient income, with a 95% bootstrap interval of "
        f"{bootstrap_low:.2f}%–{bootstrap_high:.2f}%. The median block share was "
        f"{block_median:.2f}%, and the middle half of block shares spanned "
        f"{first_quartile:.2f}%–{third_quartile:.2f}%."
    )
    low, high = x(bootstrap_low), x(bootstrap_high)
    first, third = x(first_quartile), x(third_quartile)
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="306" viewBox="0 0 360 306"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="16">
  <title id="title">{title}</title>
  <desc id="desc">{description}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="16" y="27" font-size="21" font-weight="bold">{title}</text>
  <text x="16" y="50">Blocks {first_block}–{last_block}</text>

  <text x="16" y="84" font-weight="bold">Whole-window share</text>
  <text x="{x(window_share):.2f}" y="105" text-anchor="middle">{window_share:.2f}%</text>
  <path d="M{low:.2f} 117H{high:.2f} M{low:.2f} 112v10 M{high:.2f} 112v10"
        stroke="#168579" stroke-width="2.5" fill="none"/>
  <circle cx="{x(window_share):.2f}" cy="117" r="5.5" fill="#168579"/>
  <text x="16" y="146">95% bootstrap interval</text>
  <text x="344" y="146" text-anchor="end">{bootstrap_low:.2f}%–{bootstrap_high:.2f}%</text>

  <text x="16" y="181" font-weight="bold">Per-block median</text>
  <text x="{x(block_median):.2f}" y="202" text-anchor="middle">{block_median:.2f}%</text>
  <rect x="{first:.2f}" y="210" width="{third - first:.2f}" height="10" fill="#6e7f91"/>
  <path d="M{x(block_median):.2f} 207v16" stroke="currentColor" stroke-width="3"/>
  <text x="16" y="244">Middle half of blocks</text>
  <text x="344" y="244" text-anchor="end">{first_quartile:.2f}%–{third_quartile:.2f}%</text>

  <path d="M20 259H340" stroke="currentColor"/>"""]
    for tick in range(0, AXIS_MAX + 1, 20):
        position = x(tick)
        parts.append(f'  <path d="M{position:g} 259v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{position:g}" y="280" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="180" y="300" text-anchor="middle">Net remainder / measured income (%)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "direct-share.svg").write_bytes(direct_share().encode("utf-8"))
