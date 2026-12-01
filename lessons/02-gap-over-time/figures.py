"""Draw the observed absolute price gaps at block end."""

import argparse
from pathlib import Path


FIRST_BLOCK, LAST_BLOCK = 26_518_762, 26_527_761


def gap_position(tenths):
    return 84 + round(200 * tenths / 1000)


def block_end_gaps(gaps, hours, total, outside, excursions, closed_in_same_block):
    rows = []
    start = gap_position(0)
    labels = ("Median", "90th pct.", "99th pct.", "Maximum")
    for index, (label, gap) in enumerate(zip(labels, gaps, strict=True)):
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

    finding = f"{outside} of {total:,} block ends outside the fee band."
    closure = f"{closed_in_same_block} of {excursions} excursions closed in the same block."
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
  <text x="12" y="47">Blocks {FIRST_BLOCK}–{LAST_BLOCK} ({hours:.1f} hours)</text>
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


def figure_from_evidence(chunk):
    import replay

    rpc, state_rpc, check_rpc = replay.make_clients(offline=True)
    initial = replay.parent_reserves(state_rpc, FIRST_BLOCK - 1)
    events = replay.fetch_events(rpc, check_rpc, FIRST_BLOCK, LAST_BLOCK, chunk)
    block_gaps, excursions = replay.replay(events, initial, FIRST_BLOCK)
    total, quantiles, maximum, outside = replay.time_weighted_quantiles(block_gaps, LAST_BLOCK)
    gap_tenths = [round(gap * 10) for gap in [*quantiles, maximum]]
    closed_in_same_block = sum(
        1 for run in excursions if run["open"] and run["close"]
        and run["open"]["block"] == run["close"]["block"]
    )
    first_timestamp = replay.block_timestamp(rpc, FIRST_BLOCK)
    hours = (replay.block_timestamp(rpc, LAST_BLOCK) - first_timestamp) / 3600
    return block_end_gaps(gap_tenths, hours, total, outside, len(excursions), closed_in_same_block)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="derive values from saved RPC replies")
    parser.add_argument("--chunk", type=int, default=3000, help="primary log page size used in the replay")
    default_output = Path(__file__).resolve().with_name("figures") / "block-end-gaps.svg"
    parser.add_argument("--output", type=Path, default=default_output, help="destination SVG")
    args = parser.parse_args()
    if args.chunk <= 0:
        parser.error("--chunk must be positive")
    if args.offline:
        svg = figure_from_evidence(args.chunk)
    else:
        # README.md, "Observed". Gaps are in tenths of a basis point.
        svg = block_end_gaps((25, 112, 399, 808), 30.1, 9000, 3, 6, 3)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
