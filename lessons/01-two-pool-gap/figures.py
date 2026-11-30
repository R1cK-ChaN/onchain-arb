"""Draw the two swap fees described in the lesson."""

from pathlib import Path


# README.md, "What it does" (0.3% per swap) and "What to look at" (about 60 bps).
SWAP_FEE_BPS = 30
ROUND_TRIP_BPS = 60


def fee_band():
    start, end = 20, 300
    middle = start + (end - start) * SWAP_FEE_BPS // ROUND_TRIP_BPS
    fee = f"{SWAP_FEE_BPS / 100:g}% fee"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" viewBox="0 0 320 160"
     role="img" aria-labelledby="title desc" font-family="Roboto, Arial, sans-serif" font-size="15" fill="currentColor">
  <title id="title">Two swaps set the fee band</title>
  <desc id="desc">The {fee} applies when buying WETH and again when selling it back. The price gap must cover about {ROUND_TRIP_BPS} basis points in swap fees alone.</desc>
  <style>
    svg {{ color: #20262e; background: #fff; }}
    @media (prefers-color-scheme: dark) {{ svg {{ color: #e7edf3; background: #151a20; }} }}
  </style>
  <text x="12" y="26" font-size="20" font-weight="bold">Two swaps set the fee band</text>
  <g text-anchor="middle">
    <text x="{(start + middle) // 2}" y="54">USDC → WETH</text>
    <text x="{(middle + end) // 2}" y="54">WETH → USDC</text>
    <text x="{(start + middle) // 2}" y="74">{fee}</text>
    <text x="{(middle + end) // 2}" y="74">{fee}</text>
  </g>
  <rect x="{start}" y="83" width="{middle - start - 1}" height="12" fill="#237f78"/>
  <rect x="{middle + 1}" y="83" width="{end - middle - 1}" height="12" fill="#ad6838"/>
  <path d="M{start} 106 H{end} M{start} 106 v5 M{middle} 106 v5 M{end} 106 v5" fill="none" stroke="currentColor"/>
  <g text-anchor="middle">
    <text x="{start}" y="128">0</text>
    <text x="{middle}" y="128">{SWAP_FEE_BPS}</text>
    <text x="{end}" y="128">≈{ROUND_TRIP_BPS}</text>
    <text x="160" y="151">Cumulative swap fees (basis points)</text>
  </g>
</svg>
"""


if __name__ == "__main__":
    output = Path(__file__).resolve().with_name("figures")
    output.mkdir(exist_ok=True)
    (output / "fee-band.svg").write_bytes(fee_band().encode("utf-8"))
