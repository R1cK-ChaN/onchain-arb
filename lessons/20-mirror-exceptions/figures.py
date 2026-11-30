from pathlib import Path


# README.md, "Observed on November 30, 2026", recording window and
# "Class in this window" table. A market can trigger in more than one scan.
WINDOW = "30 Nov 2026 · 11:54:07.187–11:59:10.220 UTC"
DISTINCT_STATE_PAIRS = 17
CLASSES = (
    ("Unresolved", 14),
    ("Stable mismatch", 4),
    ("Gone on the next read", 1),
    ("One view caught up", 0),
    ("Endpoint conflict at affected level (timing tests)", 0),
)


def follow_up_outcomes():
    total = sum(count for _, count in CLASSES)
    title = "Triggers by follow-up outcome"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="330" viewBox="0 0 360 330"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">The bars count triggers by follow-up classification. The same pair of book states can trigger more than once.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">{WINDOW}</text>
  <text x="12" y="70">{total} triggers · {DISTINCT_STATE_PAIRS} distinct pairs of book states</text>"""]

    left = 12
    pixels_per_trigger = 20
    for index, (label, count) in enumerate(CLASSES):
        top = 102 + 39 * index
        width = count * pixels_per_trigger
        parts.append(f'  <text x="{left}" y="{top - 5}">{label}</text>')
        parts.append(f'  <rect x="{left}" y="{top}" width="{width}" height="10" fill="#168579"/>')
        parts.append(f'  <text x="{left + width + 5}" y="{top + 10}">{count}</text>')

    axis_y = 279
    parts.append(f'  <path d="M{left} {axis_y}h320" stroke="currentColor"/>')
    for tick in range(0, 17, 4):
        x = left + tick * pixels_per_trigger
        parts.append(f'  <path d="M{x} {axis_y}v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="300" text-anchor="middle">{tick}</text>')
    parts.append('  <text x="172" y="323" text-anchor="middle">Triggers (count)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "follow-up-outcomes.svg").write_bytes(follow_up_outcomes().encode("utf-8"))
