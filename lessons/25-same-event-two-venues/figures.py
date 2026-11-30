from fractions import Fraction
from pathlib import Path


# README.md, "Observed on November 30, 2026 (UTC)", first book read.
# Direction B, dollars per matched unit including fees for 100 units.
WEATHER_COSTS = (("NYC high", "0.5622802"), ("Dallas high", "0.9861767"))


# The same section's "Movement over the window" counts 11 included reads.
# The introduction and "Reading the result" give the conditional Dallas example.
def weather_costs():
    title = "Two weather pairs below $1"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="374" viewBox="0 0 360 374"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">New York and Dallas accounted for all 22 costs below $1. The first-read bars include fees and depth. If the two Dallas stations report the highs shown, both contracts pay zero.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="27" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="50">2026-11-30 · 09:42:06.134–09:50:53.250 UTC</text>
  <text x="12" y="78">Polymarket No + Kalshi Yes (B)</text>
  <text x="12" y="98">100 shares per venue, including fees</text>
  <text x="12" y="128" font-weight="bold">First-read cost ($ per matched unit)</text>
  <path d="M340 148V239" fill="none" stroke="currentColor" stroke-dasharray="3 3"/>"""]

    for index, (market, cost) in enumerate(WEATHER_COSTS):
        label_y = 154 + index * 47
        width = round(324 * Fraction(cost))
        parts.append(f'  <text x="16" y="{label_y}">{market}</text>')
        parts.append(f'  <text x="334" y="{label_y}" text-anchor="end">${cost}</text>')
        parts.append(f'  <rect x="16" y="{label_y + 8}" width="{width}" height="11" fill="#168579"/>')

    parts.append("""  <path d="M16 234v5 M16 234H340v5 M178 234v5" fill="none" stroke="currentColor"/>
  <text x="16" y="256" text-anchor="middle">$0</text>
  <text x="178" y="256" text-anchor="middle">$0.50</text>
  <text x="340" y="256" text-anchor="middle">$1</text>
  <text x="12" y="282">Both cost less than $1 in all 11 included reads.</text>
  <text x="12" y="315" font-weight="bold">Dallas scenario · both venues ask for 60–61°F</text>
  <text x="12" y="339">If Love Field reports 60°F</text>
  <text x="348" y="339" text-anchor="end">Polymarket No pays $0</text>
  <text x="12" y="362">and Dallas/Fort Worth 62°F</text>
  <text x="348" y="362" text-anchor="end">Kalshi Yes pays $0</text>
</svg>""")
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "weather-costs.svg").write_bytes(weather_costs().encode("utf-8"))
