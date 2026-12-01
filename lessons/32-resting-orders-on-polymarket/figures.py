import argparse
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
    return render(*observed_table(readme))


def recording_table(path):
    from markouts import analyze, utc
    from published_audit import delay_range, mean_cents
    from resting_orders import rows

    result = analyze(rows(path))
    date, start = utc(result.started_ms)[:-1].split("T")
    end = utc(result.ended_ms)[11:-1]
    horizons = []
    for target in result.horizons:
        fills = [fill for fill in result.fills if target in fill.marks]
        if not fills:
            raise ValueError(f"The recording has no fills with a {target} s mark")
        delays = [fill.marks[target].read_ms - fill.filled_ms for fill in fills]
        spread = mean_cents([fill.spread2 for fill in fills], 5)
        net = mean_cents([fill.marks[target].net2 for fill in fills], 5)
        horizons.append((f"{target} s", len(fills), delay_range(delays), spread, net))
    return f"{date} · {start}–{end} UTC", horizons


def render(window, horizons):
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


def main():
    parser = argparse.ArgumentParser(description="Draw the published maker-value figure.")
    parser.add_argument("--offline", action="store_true", help="recompute from data/observed.jsonl")
    parser.add_argument("--output", type=Path, help="write the SVG to this file")
    args = parser.parse_args()
    lesson = Path(__file__).resolve().parent
    published = lesson / "figures/maker-value.svg"
    if args.offline:
        output = args.output or lesson / "data/maker-value.svg"
        if output.resolve() == published or (output.exists() and output.samefile(published)):
            parser.error("choose a separate output for the replayed figure")
        svg = render(*recording_table(lesson / "data/observed.jsonl"))
    else:
        output = args.output or published
        svg = maker_value((lesson / "README.md").read_text(encoding="utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
