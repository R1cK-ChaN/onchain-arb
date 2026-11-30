from pathlib import Path


# README.md, "Observed at block 19000000", the 1,000,000 USDC swap.
BLOCK = 19_000_000
SWAP_USDC = 1_000_000
START_TICK = 197825
CROSSED_TICKS = (197810, 197800, 197790)
END_TICK = 197789
NEXT_TICK = 197780

# README.md, "Reading the result", 10,000 USDC round-trip table.
# Loss before gas and gas at the base fee, both in micro-USDC.
ROUND_TRIP_USDC = 10_000
ROUTE_COSTS = (
    ("V3 then V2", 35_838_170, 8_161_762),
    ("V2 then V3", 38_507_615, 7_833_628),
)


def svg_header(height, title, description):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="{height}" viewBox="0 0 360 {height}"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">{description}</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
  </style>
  <text x="12" y="25" font-size="21" font-weight="bold">{title}</text>"""


def tick_x(tick):
    return 32 + (START_TICK - tick) * 296 / (START_TICK - NEXT_TICK)


def tick_crossings():
    title = "Three ticks crossed on V3"
    description = (
        f"The swap crossed three initialized ticks and ended at tick {END_TICK}. "
        f"QuoterV2 also counted the next boundary at {NEXT_TICK}."
    )
    parts = [
        svg_header(220, title, description),
        f'  <text x="12" y="48">{SWAP_USDC:,} USDC to WETH at block {BLOCK:,}</text>',
        '  <text x="12" y="79" font-weight="bold">V3 tick index</text>',
        f'  <text x="12" y="103">Start {START_TICK}</text>',
        f'  <text x="{tick_x(END_TICK):.2f}" y="103" text-anchor="middle">Stop {END_TICK}</text>',
        f'  <path d="M32 109V127H{tick_x(END_TICK):.2f}V109" fill="none" stroke="currentColor" stroke-width="2"/>',
        f'  <path d="M{tick_x(END_TICK):.2f} 127H328" stroke="currentColor" stroke-dasharray="3 4"/>',
    ]
    for tick in CROSSED_TICKS:
        x = tick_x(tick)
        parts.extend([
            f'  <circle cx="{x:.2f}" cy="127" r="5" fill="#168579"/>',
            f'  <text x="{x:.2f}" y="153" text-anchor="middle">{tick}</text>',
        ])
    parts.extend([
        '  <path d="M328 121v12" stroke="currentColor"/>',
        f'  <text x="328" y="153" text-anchor="middle">{NEXT_TICK}</text>',
        '  <circle cx="17" cy="178" r="5" fill="#168579"/>',
        '  <text x="29" y="183">Initialized tick crossed by the swap</text>',
        f'  <text x="12" y="208">QuoterV2 also counted boundary {NEXT_TICK}.</text>',
        '</svg>',
    ])
    return "\n".join(parts) + "\n"


def round_trip_losses():
    title = "Both round trips lost USDC"
    description = "The bars split each loss into the loss before gas and the cost of gas at the block's base fee."
    parts = [
        svg_header(255, title, description),
        f'  <text x="12" y="48">{ROUND_TRIP_USDC:,} USDC in at block {BLOCK:,}</text>',
        '  <rect x="13" y="65" width="16" height="10" fill="#168579"/>',
        '  <text x="35" y="76">Loss before gas</text>',
        '  <rect x="163" y="65" width="16" height="10" fill="none" stroke="#6e7f91" stroke-width="2"/>',
        '  <text x="186" y="76">Gas at base fee</text>',
    ]
    for row, (route, loss, gas) in enumerate(ROUTE_COSTS):
        y = 106 + 46 * row
        # The 300-unit plot spans 50 USDC. Round only the displayed geometry.
        loss_width = loss * 6 / 1_000_000
        gas_width = gas * 6 / 1_000_000
        net_loss = loss + gas
        parts.extend([
            f'  <text x="24" y="{y}">{route}</text>',
            f'  <text x="{24 + loss_width + gas_width:.2f}" y="{y}" text-anchor="end">{net_loss / 1_000_000:.6f}</text>',
            f'  <rect x="24" y="{y + 7}" width="{loss_width:.2f}" height="12" fill="#168579"/>',
            f'  <rect x="{24 + loss_width:.2f}" y="{y + 7}" width="{gas_width:.2f}" height="12" fill="none" stroke="#6e7f91" stroke-width="2"/>',
        ])
    parts.append('  <path d="M24 184H324" stroke="currentColor"/>')
    for tick in range(0, 51, 10):
        x = 24 + tick * 6
        parts.append(f'  <path d="M{x} 184v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="205" text-anchor="middle">{tick}</text>')
    parts.extend([
        '  <text x="174" y="225" text-anchor="middle">Loss (USDC)</text>',
        '  <text x="12" y="248">Zero input maximized gross profit on both routes.</text>',
        '</svg>',
    ])
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "tick-crossings.svg").write_bytes(tick_crossings().encode("utf-8"))
    (directory / "round-trip-losses.svg").write_bytes(round_trip_losses().encode("utf-8"))
