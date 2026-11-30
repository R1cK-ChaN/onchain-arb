from html import escape
from pathlib import Path


# README.md, "Observed at block 26499575", pool-age table. The first four
# rows cover less than one day. Counts are pairs gaining before and after gas.
BLOCK = 26_499_575
AGE_GROUPS = (
    ("Under 1 day", 1 + 4 + 45 + 136, 0),
    ("1 to <30 days", 254, 6),
    ("30+ days", 266, 22),
)


def gains_by_age():
    before_total = sum(before for _, before, _ in AGE_GROUPS)
    after_total = sum(after for _, _, after in AGE_GROUPS)
    title = "Only older gaps covered gas"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="304" viewBox="0 0 360 304"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Predicted gains by time since either pool last changed. No pair in the youngest group covered gas.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .before {{ fill: none; stroke: #6e7f91; stroke-width: 1.5; }}
    .after {{ fill: #168579; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">Formula estimates at block {BLOCK:,}</text>
  <rect x="12" y="65" width="14" height="9" class="before"/>
  <text x="33" y="75">Before gas ({before_total})</text>
  <rect x="184" y="65" width="14" height="9" class="after"/>
  <text x="205" y="75">After gas ({after_total})</text>
  <text x="12" y="103" font-weight="bold">Time since last change in either pool</text>
  <path d="M125 113V249H341" fill="none" stroke="currentColor"/>"""]

    for index, (age, before, after) in enumerate(AGE_GROUPS):
        top = 118 + index * 46
        parts.append(f'  <text x="12" y="{top + 16}">{escape(age)}</text>')
        for count, series, bar_top in ((before, "before", top), (after, "after", top + 18)):
            width = 216 * count / 300
            parts.append(f'  <rect x="125" y="{bar_top}" width="{width:.2f}" height="10" class="{series}"/>')
            parts.append(f'  <text x="{131 + width:.2f}" y="{bar_top + 10}">{count}</text>')

    for tick in (0, 100, 200, 300):
        position = 125 + 216 * tick // 300
        parts.append(f'  <path d="M{position} 249v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{position}" y="272" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="233" y="295" text-anchor="middle">Pairs with a predicted gain</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "gains-by-age.svg").write_bytes(gains_by_age().encode("utf-8"))
