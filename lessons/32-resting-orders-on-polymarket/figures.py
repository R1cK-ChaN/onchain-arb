from decimal import Decimal
from pathlib import Path


# README.md, "Observed on 2026-11-30", first table: target seconds, marked
# fills, mean opening half-spread and mean sum (pUSD cents per YES share).
HORIZONS = (
    (30, 26, "+0.23654", "-0.11154"),
    (60, 25, "+0.24400", "-0.07800"),
    (180, 25, "+0.24400", "-0.16400"),
)


def y_position(cents):
    return 210 - 300 * Decimal(cents)


def maker_value():
    parts = ['''<svg xmlns="http://www.w3.org/2000/svg" width="360" height="355" viewBox="0 0 360 355"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">Maker value after a fill</title>
  <desc id="desc">For each target, the line connects the opening half-spread to the value at the later midpoint, averaged over fills with a mark. The midpoint move erased the half-spread at every target.</desc>
  <style>
    :root { color-scheme: light dark; color: CanvasText; background-color: Canvas; }
    .spread { fill: #168579; }
    .sum { fill: #c26b30; }
  </style>
  <text x="12" y="25" font-size="21" font-weight="bold">Maker value after a fill</text>
  <text x="12" y="48">2026-11-30 · 11:32:46.143–12:02:46.516 UTC</text>
  <circle cx="17" cy="71" r="5" class="spread"/>
  <text x="29" y="76">Opening half-spread</text>
  <rect x="183" y="66" width="10" height="10" class="sum"/>
  <text x="200" y="76">Half-spread + markout</text>
  <text x="12" y="106">Mean value (¢ per YES share)</text>
  <path d="M47 119V278 M47 210H349" fill="none" stroke="currentColor"/>''']

    for tick in ("+0.2", "0", "-0.2"):
        y = y_position(tick)
        parts.append(f'  <path d="M42 {y}h5" stroke="currentColor"/>')
        label = tick.replace("-", "−")
        parts.append(f'  <text x="37" y="{y + 5}" text-anchor="end">{label}</text>')

    for index, (seconds, fills, spread, total) in enumerate(HORIZONS):
        x = 92 + 105 * index
        start = y_position(spread)
        end = y_position(total)
        total_label = total.replace("-", "−")
        parts.append(f'''  <g text-anchor="middle">
    <path d="M{x} {start}V{end}" stroke="currentColor"/>
    <circle cx="{x}" cy="{start}" r="5" class="spread"/>
    <rect x="{x - 5}" y="{end - 5}" width="10" height="10" class="sum"/>
    <text x="{x}" y="{start - 10}">{spread}</text>
    <text x="{x}" y="{end + 22}">{total_label}</text>
    <text x="{x}" y="303" font-weight="bold">{seconds} s</text>
    <text x="{x}" y="322">{fills} fills</text>
  </g>''')

    parts.append('  <text x="197" y="346" text-anchor="middle">Target time after the trade (s)</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "maker-value.svg").write_bytes(maker_value().encode("utf-8"))
