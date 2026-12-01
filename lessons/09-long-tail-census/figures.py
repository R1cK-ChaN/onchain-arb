import argparse
import json
from html import escape
from pathlib import Path


# README.md, Observed. The first four reserve-write buckets cover less than a
# day. Each count is for pairs at the tested inputs.
BLOCK = 26_527_857
AGE_GROUPS = (
    ("Under 1 day", 0 + 2 + 32 + 148, 2),
    ("1 to <30 days", 304, 5),
    ("30+ days", 278, 22),
)


def gains_by_age(groups=AGE_GROUPS):
    before_total = sum(before for _, before, _ in groups)
    after_total = sum(after for _, _, after in groups)
    title = "Pairs with quoted gains"
    grouping = "by time since the latest reserve write"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="304" viewBox="0 0 400 304"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title} {grouping}</title>
  <desc id="desc">Pairs with a positive quote before gas and pairs whose quote exceeded the fixed gas estimate, grouped by the most recent reserve write in either pool.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .before {{ fill: none; stroke: #6e7f91; stroke-width: 1.5; }}
    .after {{ fill: #168579; }}
  </style>
  <text x="12" y="25" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="48" font-size="19" font-weight="bold">{grouping}</text>
  <text x="12" y="72">At the tested inputs, block {BLOCK:,}</text>
  <rect x="12" y="91" width="14" height="9" class="before"/>
  <text x="33" y="101">Before gas ({before_total})</text>
  <rect x="164" y="91" width="14" height="9" class="after"/>
  <text x="185" y="101">Above fixed gas estimate ({after_total})</text>
  <path d="M125 113V249H341" fill="none" stroke="currentColor"/>"""]

    for index, (age, before, after) in enumerate(groups):
        top = 118 + index * 46
        parts.append(f'  <text x="12" y="{top + 16}">{escape(age)}</text>')
        for count, series, bar_top in ((before, "before", top), (after, "after", top + 18)):
            width = 216 * count / 400
            parts.append(f'  <rect x="125" y="{bar_top}" width="{width:.2f}" height="10" class="{series}"/>')
            parts.append(f'  <text x="{131 + width:.2f}" y="{bar_top + 10}">{count}</text>')

    for tick in (0, 100, 200, 300, 400):
        position = 125 + 216 * tick // 400
        parts.append(f'  <path d="M{position} 249v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{position}" y="272" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="233" y="295" text-anchor="middle">Pairs with a quoted gain</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Draw the reserve-write age groups at the published block.")
    parser.add_argument("--audit", type=Path, help="use age groups recomputed from saved RPC replies")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "figures/gains-by-age.svg")
    args = parser.parse_args()
    groups = AGE_GROUPS
    if args.audit:
        audit = json.loads(args.audit.read_bytes())
        if audit["block"] != BLOCK:
            parser.error(f"--audit must describe block {BLOCK}")
        groups = audit["figure_groups"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(gains_by_age(groups).encode("utf-8"))
