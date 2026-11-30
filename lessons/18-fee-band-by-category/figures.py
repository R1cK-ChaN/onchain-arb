from pathlib import Path


# README.md, "Observed on 2026-11-30", rate/side table.
# Each pair of ratios is the 90th percentile and maximum for that row.
WINDOW = "2026-11-30 · 11:51:14.883–11:53:26.346 UTC"
RATIOS = (
    ("0.01 bid", -1.25, 0.88),
    ("0.01 ask", -2.17, 1.22),
    ("0.05 bid", -0.07, 0.63),
    ("0.05 ask", -0.32, 2.92),
)
CROSSING_READS = 10


def ratio_position(ratio):
    return 237 + 45 * ratio


def gap_to_fee():
    title = "Gap/fee ratios, p90 and maximum"
    boundary = ratio_position(1)
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="448" height="384" viewBox="0 0 448 384"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">{WINDOW}. All four 90th percentiles were negative. Asks crossed break-even in both paid fee classes.</desc>
  <style>
    :root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}
    .range {{ stroke: #168579; stroke-width: 3; }}
    .p90 {{ fill: #168579; }}
  </style>
  <text x="12" y="26" font-size="21" font-weight="bold">{title}</text>
  <text x="12" y="49">{WINDOW}</text>
  <circle cx="17" cy="75" r="4" class="p90"/>
  <text x="29" y="80">90th percentile</text>
  <path d="M163 69v12" class="range"/>
  <text x="175" y="80">Maximum</text>
  <text x="12" y="110" font-weight="bold">Fee rate / side</text>
  <text x="{boundary}" y="110" text-anchor="middle">Break-even</text>
  <path d="M{boundary} 116V282" stroke="currentColor" stroke-dasharray="4 4"/>"""]

    for index, (side, p90, maximum) in enumerate(RATIOS):
        y = 140 + 40 * index
        left = ratio_position(p90)
        right = ratio_position(maximum)
        # Keep each maximum's label on its own side of the break-even line.
        anchor = "end" if maximum < 1 else "start"
        parts.extend([
            f'  <text x="12" y="{y + 5}">{side}</text>',
            f'  <path d="M{left:.2f} {y}H{right:.2f} M{right:.2f} {y - 6}v12" class="range"/>',
            f'  <circle cx="{left:.2f}" cy="{y}" r="4" class="p90"/>',
            f'  <text x="{left:.2f}" y="{y - 9}" text-anchor="end">{p90:.2f}</text>',
            f'  <text x="{right:.2f}" y="{y + 18}" text-anchor="{anchor}">{maximum:.2f}</text>',
        ])

    parts.append('  <path d="M102 282H417" stroke="currentColor"/>')
    for tick in range(-3, 5):
        x = ratio_position(tick)
        parts.append(f'  <path d="M{x} 282v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="305" text-anchor="middle">{tick}</text>')
    parts.extend([
        '  <text x="260" y="327" text-anchor="middle">Gap / one-set fee (×)</text>',
        f'  <text x="12" y="354">All {CROSSING_READS} crossing reads were asks on two events.</text>',
        '  <text x="12" y="375">Fee-free events had no positive gap.</text>',
        '</svg>',
    ])
    return "\n".join(parts) + "\n"


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent / "figures"
    directory.mkdir(exist_ok=True)
    (directory / "gap-to-fee.svg").write_bytes(gap_to_fee().encode("utf-8"))
