"""Draw the published figure or rebuild it from the retained measurement."""

import argparse
import os
import sys
from math import log10
from pathlib import Path


# README.md, "Observed at block 16805001", average quoted output table.
# USDC input, Curve DAI per USDC, V2 DAI per USDC (after fees).
BLOCK = 16_805_001
QUOTES = (
    (1,           0.97944737, 0.97358218),
    (1_000,       0.97944689, 0.97352367),
    (10_000,      0.97944251, 0.97299683),
    (100_000,     0.97939864, 0.96775967),
    (1_000_000,   0.97894984, 0.91833044),
    (10_000_000,  0.97315980, 0.60786018),
    (40_000_000,  0.87470383, 0.28579130),
    (100_000_000, 0.40455359, 0.13875514),
)
# Same section, fork results table, "Curve then V2" column (USDC).
INPUT = "750.841279"
GROSS = "−0.036409"
NET = "−15.844937"


def x_position(usdc):
    return 45 + 286 * log10(usdc) / log10(QUOTES[-1][0])


def y_position(rate):
    return 256 - 150 * rate


def quotes_by_size(*, block=BLOCK, quotes=QUOTES, input_usdc=INPUT, gross=GROSS, net=NET):
    title = "Less DAI per USDC as swaps grow"
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="376" viewBox="0 0 360 376"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">At block {block}, the Curve quote stays nearly flat through one million USDC while the Uniswap V2 quote falls. Spending {input_usdc} USDC on the Curve-first round trip loses money even before gas.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .curve {{ stroke: #168579; fill: none; }}
    .v2 {{ stroke: #ac651c; fill: none; stroke-dasharray: 5 3; }}
    .v2-point {{ fill: #ac651c; }}
  </style>
  <text x="12" y="25" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="47">Ethereum block {block}</text>
  <path d="M12 68h27" class="curve" stroke-width="2.5"/>
  <circle cx="25.5" cy="68" r="4" class="curve" stroke-width="2"/>
  <text x="46" y="73">Curve 3pool</text>
  <path d="M171 68h27" class="v2" stroke-width="2.5"/>
  <rect x="182" y="65.5" width="5" height="5" class="v2-point"/>
  <text x="205" y="73">Uniswap V2</text>
  <text x="12" y="95">Average quote after fees (DAI per USDC)</text>
  <path d="M45 106V256H331" fill="none" stroke="currentColor"/>"""]

    for rate in (0, 0.25, 0.50, 0.75, 1):
        y = y_position(rate)
        parts.append(f'  <path d="M40 {y}h5" stroke="currentColor"/>')
        parts.append(f'  <text x="35" y="{y + 5}" text-anchor="end">{rate:.2f}</text>')
    for usdc, label in ((1, "1"), (1_000, "1k"), (1_000_000, "1M"), (100_000_000, "100M")):
        x = x_position(usdc)
        parts.append(f'  <path d="M{x} 256v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="278" text-anchor="middle">{label}</text>')
    parts.append('  <text x="188" y="299" text-anchor="middle">USDC input (log scale)</text>')

    for column, series in ((1, "curve"), (2, "v2")):
        points = [(x_position(row[0]), y_position(row[column])) for row in quotes]
        coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        parts.append(f'  <polyline points="{coords}" class="{series}" stroke-width="2.5"/>')
        for x, y in points:
            if series == "curve":
                parts.append(f'  <circle cx="{x:.2f}" cy="{y:.2f}" r="4" class="curve" stroke-width="2"/>')
            else:
                parts.append(f'  <rect x="{x - 2.5:.2f}" y="{y - 2.5:.2f}" width="5" height="5" class="v2-point"/>')

    parts.append(f"""  <text x="12" y="326" font-weight="bold">Curve → V2 round trip at {input_usdc} USDC</text>
  <text x="12" y="349">Before gas</text>
  <text x="195" y="349">After gas</text>
  <text x="12" y="369" font-weight="bold">{gross} USDC</text>
  <text x="195" y="369" font-weight="bold">{net} USDC</text>
</svg>""")
    return "\n".join(parts) + "\n"


def measured_figure(state, fork):
    from compare import check_quotes, decimal, gas_cost, quote_rates, token
    from curve_math import CurvePool

    if (state["block"], state["block_hash"]) != (fork["block"], fork["block_hash"]):
        raise ValueError("state and fork evidence describe different blocks")
    pool = CurvePool(state["balances"], state["amplification"], state["fee"])
    check_quotes(pool, state["quotes"])
    dai, usdc = state["dai_usdc"]
    points = []
    for size, _, _ in QUOTES:
        curve, v2, _, _ = quote_rates(pool, dai, usdc, size)
        # The published plot uses the eight-decimal rates shown in its table.
        points.append((size, float(f"{decimal(curve):.8f}"), float(f"{decimal(v2):.8f}")))
    route = fork["routes"]["curve_first"]
    gross = route["returned"] - route["input"]
    cost = gas_cost(route["route_gas"], state["base_fee"], state["usdc_weth"])
    return quotes_by_size(
        block=state["block"], quotes=points, input_usdc=token(route["input"]),
        gross=token(gross).replace("-", "−"), net=token(gross - cost).replace("-", "−"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="render saved chain and fork evidence to stdout")
    parser.add_argument("--output", type=Path, help="write the SVG to this file")
    args = parser.parse_args()
    output = args.output
    if args.offline:
        from fork_replay import replay
        from snapshot import RPC, snapshot

        state = snapshot(os.environ.get("RPC_URL", RPC), offline=True, block=BLOCK)
        svg = measured_figure(state, replay())
    else:
        svg = quotes_by_size()
        if output is None:
            output = Path(__file__).resolve().parent / "figures" / "quotes-by-size.svg"
    if output is None:
        sys.stdout.write(svg)
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
