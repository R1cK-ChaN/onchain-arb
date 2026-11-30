import re
from decimal import Decimal
from html import escape
from pathlib import Path


def observed_table(readme):
    """Read the window and horizon rows from the lesson's published measurements."""
    observed = readme.split("## Observed on ", 1)[1].split("\n## ", 1)[0]
    window = re.match(r"(\d{4}-\d{2}-\d{2})\s+From ([\d:.]+) to ([\d:.]+) UTC", observed)
    if window is None:
        raise ValueError("expected a dated UTC window in the Observed section")
    horizons = []
    for line in observed.splitlines():
        if line.startswith(("| 30 s |", "| 60 s |", "| 180 s |")):
            target, fills, delay, spread, _, net = [
                cell.strip(" *") for cell in line.strip("|").split("|")
            ]
            horizons.append((target, int(fills.split()[0]), delay, spread, net))
    if [row[0] for row in horizons] != ["30 s", "60 s", "180 s"]:
        raise ValueError("expected three ordered horizon rows in the Observed table")
    date, start, end = window.groups()
    return f"{date} · {start}–{end} UTC", horizons


def y_position(cents):
    return 190 - 250 * Decimal(cents.replace("−", "-"))


def maker_value(readme):
    window, horizons = observed_table(readme)
    parts = [f'''<svg xmlns="http://www.w3.org/2000/svg" width="430" height="355" viewBox="0 0 430 355"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">Mean maker value after a fill</title>
  <desc id="desc">Each line connects the mean opening half-spread to the mean value at the later midpoint for fills with a mark at that target. The ranges show when the qualifying books arrived after the trade.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .spread {{ fill: #168579; }}
    .sum {{ fill: #c26b30; }}
  </style>
  <text x="12" y="25" font-size="21" font-weight="bold">Mean maker value after a fill</text>
  <text x="12" y="48">{window}</text>
  <circle cx="17" cy="71" r="5" class="spread"/>
  <text x="29" y="76">Opening half-spread</text>
  <rect x="183" y="66" width="10" height="10" class="sum"/>
  <text x="200" y="76">Half-spread + markout</text>
  <text x="12" y="99">Mean value (¢ per YES share)</text>
  <path d="M47 113V247 M47 190H421" fill="none" stroke="currentColor"/>''']

    for tick in ("+0.2", "0", "-0.2"):
        y = y_position(tick)
        parts.append(f'  <path d="M42 {y}h5" stroke="currentColor"/>')
        label = tick.replace("-", "−")
        parts.append(f'  <text x="37" y="{y + 5}" text-anchor="end">{label}</text>')

    for index, (target, fills, delay, spread, total) in enumerate(horizons):
        x = 105 + 127 * index
        start = y_position(spread)
        end = y_position(total)
        total_label = total.replace("-", "−")
        parts.append(f'''  <g text-anchor="middle">
    <path d="M{x} {start}V{end}" stroke="currentColor"/>
    <circle cx="{x}" cy="{start}" r="5" class="spread"/>
    <rect x="{x - 5}" y="{end - 5}" width="10" height="10" class="sum"/>
    <text x="{x}" y="{start - 10}">{spread}</text>
    <text x="{x}" y="{end + 22}">{total_label}</text>
    <text x="{x}" y="279" font-weight="bold">{target} target</text>
    <text x="{x}" y="299">{fills} marked fills</text>
    <text x="{x}" y="346">{escape(delay)}</text>
  </g>''')

    parts.append('  <text x="232" y="324" text-anchor="middle">Time from trade to book receipt</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    lesson = Path(__file__).resolve().parent
    directory = lesson / "figures"
    directory.mkdir(exist_ok=True)
    readme = (lesson / "README.md").read_text(encoding="utf-8")
    (directory / "maker-value.svg").write_bytes(maker_value(readme).encode("utf-8"))
