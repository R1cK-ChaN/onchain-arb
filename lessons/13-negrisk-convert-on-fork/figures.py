"""Show where the five YES shares came from in each fork run."""

from pathlib import Path


# README.md, "Observed at Polygon block 98215913". The cuts and rises are
# in basis points. The run columns are NOs converted, pUSD split and pUSD returned.
BLOCK = 98_215_913
OUTCOMES = ("Cut ≥50", "Cut 25", "No change", "Rise 25", "Rise ≥50")
RUNS = ((1, 1, 0), (2, 2, 1))


def render():
    marks = []
    for index, outcome in enumerate(OUTCOMES):
        level = 158 + index * 24
        marks.append(f'  <text x="16" y="{level + 5}">{outcome}</text>')
    for column, (converted, split, returned) in enumerate(RUNS):
        center = 206 + column * 72
        marks.append(f'  <text x="{center}" y="134" text-anchor="middle">{converted}</text>')
        for index in range(len(OUTCOMES)):
            origin = "split" if index < split else "conversion"
            marks.append(f'  <use href="#{origin}" x="{center}" y="{158 + index * 24}"/>')
        marks.append(f'  <text x="{center}" y="289" text-anchor="middle">{split}</text>')
        marks.append(f'  <text x="{center}" y="313" text-anchor="middle">{returned}</text>')

    share_marks = "\n".join(marks)
    title = "Two routes to five YES shares"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="405" viewBox="0 0 320 324"
     role="img" aria-labelledby="title desc" font-family="system-ui, sans-serif" font-size="14"
     color="#1e2c23" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Both runs ended with one YES share per outcome. Converting one NO supplied four YES shares and returned no pUSD. Converting two NOs supplied three YES shares and returned one pUSD.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{ svg {{ color: #f0f1e6; }} .paper {{ fill: #161d19; }} }}
  </style>
  <defs>
    <rect id="split" x="-6" y="-6" width="12" height="12" fill="#307da2"/>
    <circle id="conversion" r="6" fill="none" stroke="#ae702d" stroke-width="3"/>
  </defs>
  <rect class="paper" width="320" height="324" fill="#f8f7f1"/>
  <text x="16" y="26" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="48">Polygon fork at block {BLOCK}</text>
  <text x="16" y="72">Each mark is 1 YES share.</text>
  <use href="#split" x="22" y="91"/><text x="36" y="96">Kept from split</text>
  <use href="#conversion" x="161" y="91"/><text x="175" y="96">From conversion</text>
  <text x="242" y="116" text-anchor="middle">NO shares converted</text>
  <text x="16" y="134" font-weight="bold">Fed decision (bps)</text>
  <path d="M16 141H304 M16 269H304" stroke="currentColor"/>
{share_marks}
  <text x="16" y="289">pUSD split</text>
  <text x="16" y="313">pUSD returned</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "yes-basket.svg").write_bytes(render().encode("utf-8"))
