"""Draw the price gap and two-fee threshold at the block in the README."""

import argparse
from pathlib import Path


# README.md, "Observed at block 26527856".
BLOCK = 26_527_856
GAP_BPS = 9.11
THRESHOLD_BPS = 60.27


def fee_band(gap_bps=GAP_BPS, threshold_bps=THRESHOLD_BPS):
    left, right = 18, 378
    scale_max = 80
    scale = (right - left) / scale_max
    # The published bars use the same two-decimal values as their labels.
    gap_bps = round(gap_bps, 2)
    threshold_bps = round(threshold_bps, 2)
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="396" height="210" viewBox="0 0 396 210"
     role="img" aria-labelledby="title desc" font-family="Roboto, Arial, sans-serif" font-size="15" fill="currentColor">
  <title id="title">Price gap and fee threshold</title>
  <desc id="desc">At block {BLOCK:,}, the price gap was {gap_bps:.2f} basis points. The threshold for covering the two swap fees was {threshold_bps:.2f} basis points.</desc>
  <style>
    svg {{ color: #20262e; background: #fff; }}
    @media (prefers-color-scheme: dark) {{ svg {{ color: #e7edf3; background: #151a20; }} }}
  </style>
  <text x="{left}" y="27" font-size="21" font-weight="bold">Price gap and fee threshold</text>
  <text x="{left}" y="50">Block {BLOCK:,} · basis points</text>"""]
    for label, bps, y, color in (
        ("Observed price gap", gap_bps, 82, "#237f78"),
        ("Threshold for two swap fees", threshold_bps, 131, "#ad6838"),
    ):
        parts.extend([
            f'  <text x="{left}" y="{y}">{label}</text>',
            f'  <text x="{right}" y="{y}" text-anchor="end">{bps:.2f} bps</text>',
            f'  <rect x="{left}" y="{y + 8}" width="{bps * scale:.2f}" height="12" fill="{color}"/>',
        ])
    parts.append(f'  <path d="M{left} 170 H{right}" stroke="currentColor"/>')
    for bps in range(0, scale_max + 1, 20):
        x = left + bps * scale
        parts.append(f'  <path d="M{x:g} 170 v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x:g}" y="196" text-anchor="middle">{bps}</text>')
    parts.append("</svg>\n")
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true", help="read the pinned state and save the RPC replies")
    mode.add_argument("--offline", action="store_true", help="derive the bars from saved RPC replies")
    default_output = Path(__file__).resolve().with_name("figures") / "fee-band.svg"
    parser.add_argument("--output", type=Path, default=default_output, help="destination SVG")
    args = parser.parse_args()
    if args.online or args.offline:
        import gap

        _, _, _, pools = gap.read_snapshot(gap.make_rpc(offline=args.offline), BLOCK)
        _, _, gap_bps, threshold_bps = gap.price_gap(pools)
        svg = fee_band(gap_bps, threshold_bps)
    else:
        svg = fee_band()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
