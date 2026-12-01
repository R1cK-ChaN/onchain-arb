"""Compare quoted and actual changes to the traders' WETH balances."""

import argparse
from pathlib import Path
import sys


# README.md, "Observed on a fork of block 26527187". WETH amounts are in wei.
FORK_BLOCK = 26_527_187
WETH = 10**18
UNTOUCHED_LOSS = WETH - 978_585_762_217_428_441
CANDIDATE_INPUT = 4_404_983_422_107_371_163
PROFIT = 320_685_892_563_254_695
SCENARIOS = (
    ("Inside the fee band", "Reverted", -UNTOUCHED_LOSS, 0),
    ("First after the sale", "Filled", PROFIT, PROFIT),
    ("Second, same trade", "Reverted", 4_124_265_435_532_794_202 - CANDIDATE_INPUT, 0),
)


def balance_position(wei):
    return 160 + (wei * 400 + WETH // 2) // WETH


def round_trip_outcomes(scenarios=SCENARIOS):
    rows = []
    for index, (label, outcome, quote, actual) in enumerate(scenarios):
        center = 118 + index * 56
        quoted_x = balance_position(quote)
        actual_x = balance_position(actual)
        change = f"{quote / WETH:+.3f}".replace("-", "−")
        rows.append(f'  <text x="12" y="{center - 15}" font-weight="bold">{label}</text>')
        rows.append(f'  <text x="308" y="{center - 15}" text-anchor="end">{outcome}</text>')
        rows.append(f'  <path d="M{quoted_x} {center} H{actual_x}" stroke="currentColor" stroke-dasharray="3 3"/>')
        rows.append(f'  <circle class="quote" cx="{quoted_x}" cy="{center}" r="7"/>')
        rows.append(f'  <circle class="actual" cx="{actual_x}" cy="{center}" r="3.5"/>')
        rows.append(f'  <text x="{quoted_x}" y="{center + 22}" text-anchor="middle">{change}</text>')
        if quote != actual:
            rows.append(f'  <text x="{actual_x + 8}" y="{center + 5}">{actual / WETH:g}</text>')

    ticks = []
    for tenths in (-3, 0, 3):
        position = balance_position(tenths * WETH // 10)
        label = f"{tenths / 10:+g}".replace("-", "−") if tenths else "0"
        ticks.append(f'    <path d="M{position} 267 v5" stroke="currentColor"/>')
        ticks.append(f'    <text x="{position}" y="289">{label}</text>')

    row_marks = "\n".join(rows)
    tick_marks = "\n".join(ticks)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" viewBox="0 0 320 320"
     role="img" aria-labelledby="title desc" font-family="Roboto, Arial, sans-serif" font-size="15" fill="currentColor">
  <title id="title">Two losing round trips revert</title>
  <desc id="desc">On a local fork of block {FORK_BLOCK}, the untouched pools quoted a loss of {-scenarios[0][2] / WETH:.3f} WETH. That trade and the late trade both reverted with zero WETH balance change. Only the first trader after the sale gained WETH before gas.</desc>
  <style>
    svg {{ color: #20262e; background: #fff; }}
    @media (prefers-color-scheme: dark) {{ svg {{ color: #e7edf3; background: #151a20; }} }}
    .quote {{ fill: none; stroke: #ad6838; stroke-width: 2; }}
    .actual {{ fill: #237f78; }}
  </style>
  <text x="12" y="26" font-size="20" font-weight="bold">Two losing round trips revert</text>
  <text x="12" y="47">Local fork of block {FORK_BLOCK}</text>
  <circle class="quote" cx="19" cy="71" r="7"/>
  <text x="33" y="76">Quoted change</text>
  <circle class="actual" cx="168" cy="71" r="3.5"/>
  <text x="179" y="76">Actual change</text>
{row_marks}
  <path d="M20 267 H300" stroke="currentColor"/>
  <g text-anchor="middle">
{tick_marks}
    <text x="160" y="312">Balance change (WETH, before gas)</text>
  </g>
</svg>
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="render the saved fork results to stdout")
    if parser.parse_args().offline:
        from measure import DATA, read_block
        from results import figure_scenarios

        rows = read_block(DATA, FORK_BLOCK)["measurements"]
        sys.stdout.buffer.write(round_trip_outcomes(figure_scenarios(rows)).encode())
    else:
        output = Path(__file__).resolve().with_name("figures")
        output.mkdir(exist_ok=True)
        (output / "round-trip-outcomes.svg").write_bytes(round_trip_outcomes().encode("utf-8"))
