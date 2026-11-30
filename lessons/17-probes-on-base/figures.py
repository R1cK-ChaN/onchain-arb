"""Draw the call outcomes for the one Base target with a matched cycle."""

from pathlib import Path


# README.md, "Observed", 300-block screen and the qualifying target's row.
FIRST_BLOCK, LAST_BLOCK = 64_209_518, 64_209_817
SCREENED, QUALIFIED = 19, 1
FILLS, SILENT, REVERTS, OTHER_LOGGED = 7, 7, 0, 1
ATTEMPTS = FILLS + SILENT + REVERTS + OTHER_LOGGED
FILL_RATE = f"{FILLS / ATTEMPTS:.3%}"


def render():
    left, width = 16, 288
    fill_width = width * FILLS // ATTEMPTS
    silent_width = width * SILENT // ATTEMPTS
    split = left + fill_width
    other_start = split + silent_width
    title = "Calls at the sole cycle target"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="400" height="275" viewBox="0 0 320 220"
     role="img" aria-labelledby="title desc" font-family="system-ui, sans-serif" font-size="14"
     color="#1e2c23" fill="currentColor">
  <title id="title">{title}</title>
  <desc id="desc">Of {ATTEMPTS} attempts, {FILLS} matched a round trip, {SILENT} succeeded without logs, and {OTHER_LOGGED} succeeded with logs but no matched cycle. There were {REVERTS} reverts.</desc>
  <style>
    @media (prefers-color-scheme: dark) {{ svg {{ color: #f0f1e6; }} .paper {{ fill: #161d19; }} }}
  </style>
  <rect class="paper" width="320" height="220" fill="#f8f7f1"/>
  <text x="16" y="26" font-size="19" font-weight="bold">{title}</text>
  <text x="16" y="48">Base blocks {FIRST_BLOCK:,}–{LAST_BLOCK:,}</text>
  <text x="16" y="69">{QUALIFIED} of {SCREENED} screened targets qualified</text>
  <g text-anchor="middle">
    <text x="{left + fill_width // 2}" y="98">{FILLS} matched fills</text>
    <text x="{split + silent_width // 2}" y="98">{SILENT} silent calls</text>
    <text x="{left + width}" y="98" text-anchor="end">{OTHER_LOGGED} other</text>
  </g>
  <rect x="{left}" y="106" width="{fill_width}" height="16" fill="#307da2"/>
  <rect x="{split}" y="106" width="{silent_width}" height="16" fill="#ae702d"/>
  <rect x="{other_start}" y="106" width="{left + width - other_start}" height="16" fill="#7b827d"/>
  <path d="M{split} 106v16" stroke="currentColor"/>
  <path d="M{left} 132h{width} M{left} 132v5 M{split} 132v5 M{left + width} 132v5" stroke="currentColor"/>
  <g text-anchor="middle">
    <text x="{left}" y="153">0</text>
    <text x="{split}" y="153">{FILLS}</text>
    <text x="{left + width}" y="153">{ATTEMPTS}</text>
    <text x="160" y="174">Attempts at this target (calls)</text>
  </g>
  <text x="16" y="195">Fill rate {FILL_RATE}</text>
  <text x="16" y="214">{REVERTS} reverts and {OTHER_LOGGED} other logged success</text>
</svg>
'''


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "call-outcomes.svg").write_bytes(render().encode("utf-8"))
