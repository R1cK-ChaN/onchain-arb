"""Draw the observed absolute price gaps at block end."""

from pathlib import Path


# README.md, "Observed". Gaps are in tenths of a basis point.
FIRST_BLOCK, LAST_BLOCK = 26_518_411, 26_527_410
HOURS = "30.1"
BLOCK_ENDS, OUTSIDE_BAND = 9_000, 3
EXCURSIONS, CLOSED_IN_SAME_BLOCK = 6, 3
GAPS = (("Median", 26), ("90th pct.", 111), ("99th pct.", 399), ("Maximum", 808))


def gap_position(tenths):
    return 84 + round(200 * tenths / 1000)


def block_end_gaps():
    rows = []
    start = gap_position(0)
    for index, (label, gap) in enumerate(GAPS):
        center = 80 + 26 * index
        end = gap_position(gap)
        rows.append(f'  <text x="12" y="{center + 5}">{label}</text>')
        rows.append(f'  <rect x="{start}" y="{center - 5}" width="{end - start}" height="10" fill="#237f78"/>')
        rows.append(f'  <text x="{end + 6}" y="{center + 5}">{gap / 10:.1f}</text>')

    ticks = []
    for bps in range(0, 101, 20):
        position = gap_position(bps * 10)
        ticks.append(f'    <path d="M{position} 179 v5" stroke="currentColor"/>')
        ticks.append(f'    <text x="{position}" y="201">{bps}</text>')

    finding = f"{OUTSIDE_BAND} of {BLOCK_ENDS:,} block ends outside the fee band."
    closure = f"{CLOSED_IN_SAME_BLOCK} of {EXCURSIONS} excursions closed in the same block."
    row_marks = "\n".join(rows)
    tick_marks = "\n".join(ticks)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="365" viewBox="0 0 320 292"
     role="img" aria-labelledby="title desc" font-family="Roboto, Arial, sans-serif" font-size="15" fill="currentColor">
  <title id="title">Price gap at block end</title>
  <desc id="desc">Blocks {FIRST_BLOCK}–{LAST_BLOCK}. {finding} {closure}</desc>
  <style>
    svg {{ color: #20262e; background: #fff; }}
    @media (prefers-color-scheme: dark) {{ svg {{ color: #e7edf3; background: #151a20; }} }}
  </style>
  <text x="12" y="26" font-size="20" font-weight="bold">Price gap at block end</text>
  <text x="12" y="47">Blocks {FIRST_BLOCK}–{LAST_BLOCK} ({HOURS} hours)</text>
{row_marks}
  <path d="M{start} 179 H{gap_position(1000)}" stroke="currentColor"/>
  <g text-anchor="middle">
{tick_marks}
    <text x="160" y="225">Absolute price gap (basis points)</text>
  </g>
  <text x="12" y="260">{finding}</text>
  <text x="12" y="282">{closure}</text>
</svg>
"""


if __name__ == "__main__":
    output = Path(__file__).resolve().with_name("figures")
    output.mkdir(exist_ok=True)
    (output / "block-end-gaps.svg").write_bytes(block_end_gaps().encode("utf-8"))
