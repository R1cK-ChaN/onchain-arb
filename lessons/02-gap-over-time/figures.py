"""Draw the observed block-end gaps and the round-trip fee band."""

from pathlib import Path


# README.md, "Observed on blocks 26490264..26499263 (30.1 hours)". Gaps are in tenths of a basis point.
FIRST_BLOCK, LAST_BLOCK = 26_490_264, 26_499_263
HOURS = "30.1"
BLOCK_ENDS, OUTSIDE_BAND = 8_751, 1
EXCURSIONS, CLOSED_IN_SAME_BLOCK = 6, 5
FEE_BAND = 603
GAPS = (("Median", 41), ("90th pct.", 144), ("99th pct.", 275), ("Maximum", 777))


def gap_position(tenths):
    return 80 + round(190 * tenths / 800)


def block_end_gaps():
    rows = []
    start = gap_position(0)
    for index, (label, gap) in enumerate(GAPS):
        center = 96 + 26 * index
        end = gap_position(gap)
        color = "#ad6838" if gap > FEE_BAND else "#237f78"
        rows.append(f'  <text x="12" y="{center + 5}">{label}</text>')
        rows.append(f'  <rect x="{start}" y="{center - 5}" width="{end - start}" height="10" fill="{color}"/>')
        rows.append(f'  <text x="{end + 6}" y="{center + 5}">{gap / 10:.1f}</text>')

    ticks = []
    for bps in range(0, 81, 20):
        position = gap_position(bps * 10)
        ticks.append(f'    <path d="M{position} 193 v5" stroke="currentColor"/>')
        ticks.append(f'    <text x="{position}" y="215">{bps}</text>')

    threshold = gap_position(FEE_BAND)
    finding = f"{OUTSIDE_BAND} of {BLOCK_ENDS:,} blocks ended outside the band."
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
  <text x="{threshold}" y="75" text-anchor="middle">{FEE_BAND / 10:.1f} bps fee band</text>
{row_marks}
  <path d="M{threshold} 80 V189" stroke="currentColor" stroke-width="1.5" stroke-dasharray="4 3"/>
  <path d="M{start} 193 H{gap_position(800)}" stroke="currentColor"/>
  <g text-anchor="middle">
{tick_marks}
    <text x="160" y="238">Absolute price gap (basis points)</text>
  </g>
  <text x="12" y="260">{finding}</text>
  <text x="12" y="282">{closure}</text>
</svg>
"""


if __name__ == "__main__":
    output = Path(__file__).resolve().with_name("figures")
    output.mkdir(exist_ok=True)
    (output / "block-end-gaps.svg").write_bytes(block_end_gaps().encode("utf-8"))
