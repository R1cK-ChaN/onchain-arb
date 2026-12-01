import argparse
import sys
from fractions import Fraction
from pathlib import Path


# README.md, "Observed on November 30, 2026 (UTC)", first book read.
# Direction B, dollars per matched unit including fees for 100 units.
WEATHER_COSTS = (("NYC high", "0.581047"), ("Dallas high", "1.028594"))


# The same section's "Movement over the window" counts five paired reads.
# The introduction and "Reading the result" give the conditional Dallas example.
def weather_costs():
    title = "Weather cost per matched unit"
    nyc, dallas = [cost for _, cost in WEATHER_COSTS]
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="395" viewBox="0 0 360 395"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Buying 100 matched units in direction B on the first read cost ${nyc} per unit in NYC and ${dallas} in Dallas, including depth and fees. NYC stayed below $1 on all five reads and Dallas stayed above. If Love Field reports 60°F and Dallas/Fort Worth reports 62°F, both Dallas contracts pay zero.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="27" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="50">2026-11-30 · 12:00:25.174–12:02:32.414 UTC</text>
  <text x="12" y="78">Polymarket No + Kalshi Yes (B)</text>
  <text x="12" y="98">Walking both books for 100 units, fees included</text>
  <text x="12" y="128" font-weight="bold">First-read cost ($ per matched unit)</text>
  <path d="M316 160v19 M316 207v27" fill="none" stroke="currentColor" stroke-dasharray="3 3"/>"""]

    for index, (market, cost) in enumerate(WEATHER_COSTS):
        label_y = 154 + index * 47
        width = round(300 * Fraction(cost))
        parts.append(f'  <text x="16" y="{label_y}">{market}</text>')
        parts.append(f'  <text x="334" y="{label_y}" text-anchor="end">${cost}</text>')
        parts.append(f'  <rect x="16" y="{label_y + 8}" width="{width}" height="11" fill="#168579"/>')

    parts.append("""  <path d="M16 234H346 M16 234v5 M166 234v5 M316 234v5" fill="none" stroke="currentColor"/>
  <text x="16" y="256" text-anchor="middle">$0</text>
  <text x="166" y="256" text-anchor="middle">$0.50</text>
  <text x="316" y="256" text-anchor="middle">$1</text>
  <text x="12" y="282">NYC cost less than $1 on all five reads.</text>
  <text x="12" y="303">Dallas was above $1 on all five reads.</text>
  <text x="12" y="336" font-weight="bold">Dallas scenario · both venues ask for 60–61°F</text>
  <text x="12" y="360">If Love Field reports 60°F</text>
  <text x="348" y="360" text-anchor="end">Polymarket No pays $0</text>
  <text x="12" y="383">and Dallas/Fort Worth 62°F</text>
  <text x="348" y="383" text-anchor="end">Kalshi Yes pays $0</text>
</svg>""")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Render the two published weather costs.")
    parser.add_argument("--offline", action="store_true", help="write the SVG to stdout for comparison")
    svg = weather_costs().encode("utf-8")
    if parser.parse_args().offline:
        sys.stdout.buffer.write(svg)
    else:
        directory = Path(__file__).resolve().parent / "figures"
        directory.mkdir(exist_ok=True)
        (directory / "weather-costs.svg").write_bytes(svg)
