import argparse
from pathlib import Path


# README.md, "Observed at block 26527825": pools that credited the buyer,
# tokens with a round-trip gain, and tokens that cleared the census gas allowance.
BLOCK = 26_527_825
PAYOUTS = (
    ("Both pools", 12),
    ("Cheaper pool only", 1),
    ("Dearer pool only", 2),
    ("Neither pool", 14),
)
GAINS = (("At the census input", 0), ("At a smaller input", 5))
CLEARED_ALLOWANCE = 0


def measured_counts(header, cases):
    block, _, base_fee, total, gas_units = header
    if gas_units is None:
        raise ValueError("the figure needs the census gas allowance")
    paid = [tuple(payout.largest > 0 for payout in case.payouts) for case in cases
            if all(p.outcome not in ("untried", "unreadable") for p in case.payouts)]
    if len(paid) != total:
        raise ValueError("the figure needs a payout result for each pool")
    groups = ((True, True), (True, False), (False, True), (False, False))
    payouts = tuple((name, paid.count(group)) for (name, _), group in zip(PAYOUTS, groups))
    at_input = smaller = cleared = 0
    for case in cases:
        wins = [trip for trip in case.trips if trip.status == "ok" and trip.net > 0]
        at_input += any(trip.size == case.input for trip in wins)
        smaller += any(trip.size < case.input for trip in wins)
        cleared += any(trip.net > base_fee * gas_units for trip in wins)
    return block, payouts, ((GAINS[0][0], at_input), (GAINS[1][0], smaller)), cleared


def payout_and_gains(block=BLOCK, payouts=PAYOUTS, gains=GAINS, cleared=CLEARED_ALLOWANCE):
    total = sum(count for _, count in payouts)
    title = "Pool payouts and round-trip gains"
    left = 151
    unit = 12
    parts = [f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="359" viewBox="0 0 360 359"
    role="img" aria-labelledby="title desc" fill="currentColor" font-family="'Source Sans 3', Arial, sans-serif" font-size="15">
  <title id="title">{title}</title>
  <desc id="desc">Payouts count tokens for which a tested swap increased the buyer's balance.
  Gains count tokens for which a tested round trip returned more WETH than it cost before gas.</desc>
  <style>:root {{ color-scheme: light dark; color: CanvasText; background-color: Canvas; }}</style>
  <text x="12" y="26" font-size="20" font-weight="bold">{title}</text>
  <text x="12" y="50">{total} candidate tokens · Local fork of block {block}</text>"""]

    for heading, top, counts, color in (
        ("Pools that paid the buyer", 82, payouts, "#168579"),
        ("Tokens with a WETH gain before gas", 226, gains, "#6e7f91"),
    ):
        parts.append(f'  <text x="12" y="{top}" font-weight="bold">{heading}</text>')
        bottom = top + 25 * len(counts) + 8
        parts.append(f'  <path d="M{left} {top + 10}V{bottom}" stroke="currentColor"/>')
        for index, (label, count) in enumerate(counts):
            center = top + 24 + index * 25
            width = unit * count
            parts.extend([
                f'  <text x="12" y="{center + 5}">{label}</text>',
                f'  <rect x="{left}" y="{center - 6}" width="{width}" height="12" fill="{color}"/>',
                f'  <text x="{left + width + 7}" y="{center + 5}">{count}</text>',
            ])

    baseline = 284
    ticks = (0, 7, 14)
    parts.append(f'  <path d="M{left} {baseline}h{unit * ticks[-1]}" stroke="currentColor"/>')
    for tick in ticks:
        x = left + unit * tick
        parts.append(f'  <path d="M{x} {baseline}v5" stroke="currentColor"/>')
        parts.append(f'  <text x="{x}" y="305" text-anchor="middle">{tick}</text>')
    parts.append(f'  <text x="{left + unit * 7}" y="324" text-anchor="middle">Number of tokens</text>')
    parts.append(f'  <text x="12" y="350">{cleared} of the {gains[1][1]} cleared the census gas allowance.</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main():
    lesson = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="Render the published or measured figure.")
    parser.add_argument("--log", type=Path, help="measure the counts from this complete Forge log")
    parser.add_argument("--offline", action="store_true", help="use the saved run from the published block")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    directory = lesson / "data" / "online" / str(BLOCK)
    if args.log or args.offline:
        from report import parse

        with (args.log or directory / "fork.log").open() as stream:
            header, _, cases = parse(stream)
        svg = payout_and_gains(*measured_counts(header, cases))
        target = args.output or directory / "payouts-and-gains.svg"
    else:
        svg = payout_and_gains()
        target = args.output or lesson / "figures" / "payouts-and-gains.svg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(svg.encode("utf-8"))


if __name__ == "__main__":
    main()
