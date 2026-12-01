"""Compare the published lesson with a named recording, at the published precision."""

import argparse
import csv
import hashlib
import io
import re
import sys
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

import figures
import near_certain as model
import recording


LESSON = Path(__file__).resolve().parent
# Additional identifiers from the saved reports of the November 30 runs.
COHORT_HASH = {
    "16-22": "9c936a8c8fe184c4cfcab021f88e0c73ddb5d2a1aa29995faa76c7d17ea03de8",
    "17-23": "723e9df12ffe26ab1e114f4d4d4ba7a3c8a64cc26f3bd29ad7a43caf5f56b922",
}
MARKET_QUESTIONS = {
    "7291455": "Ethereum Up or Down - November 24, 2:50PM-2:55PM ET",
    "5866034": "Exact Score: Rangers FC 3 - 2 Aberdeen FC?",
    "7311332": "Ethereum above 1,680 on November 24, 11AM ET?",
    "7030542": "Will CZ post 160-179 posts from November 17 to November 24, 2026?",
}


def equal(left, right):
    """Ignore display-only differences such as 20% vs 20.000%."""
    if left == right:
        return True
    if left.endswith("%") != right.endswith("%"):
        return False
    try:
        return Decimal(left.removesuffix("%").replace(",", "").replace("−", "-")) == Decimal(
            right.removesuffix("%").replace(",", "").replace("−", "-"))
    except InvalidOperation:
        return False


class Comparison:
    def __init__(self):
        self.buffer = io.StringIO()
        self.writer = csv.writer(self.buffer, delimiter="\t", lineterminator="\n")
        self.writer.writerow(("measurement", "published", "measured", "status"))

    def add(self, name, published, measured, status=None):
        published = str(published)
        measured = "missing" if measured is None else str(measured)
        self.writer.writerow((name, published, measured,
                              status or ("match" if equal(published, measured) else "differs")))


def worst_three(rows):
    return sorted(rows, key=lambda r: (r.roi, r.received - r.cost, -r.held, r.market_id))[:3]


def cash(millionths):
    return f"{Decimal(millionths) / model.MICRO:.5f}"


def observed_tables():
    text = (LESSON / "README.md").read_text(encoding="utf-8")
    section = text.split("\n## Observed\n", 1)[1].split("\n## ", 1)[0]
    tables = []
    for paragraph in section.split("\n\n"):
        if paragraph.startswith("| Threshold |"):
            tables.append([line.strip("|").strip().split(" | ")
                           for line in paragraph.splitlines()[2:]])
    if len(tables) != 3 or tuple(map(len, tables)) != (3, 6, 4):
        raise ValueError("the published tables have changed")
    return tables


def compare_group(checks, label, rows, positions, zero, returns, annual, holds, splits=None):
    checks.add(f"{label} positions", positions, len(rows))
    stats = model.summary(rows) if rows else {}
    losses, _, share = zero.partition(" (")
    checks.add(f"{label} zero payouts", losses, stats.get("losses", 0))
    if share:
        percentage = model.percent(Fraction(stats["losses"], len(rows))) if rows else None
        checks.add(f"{label} zero payout share", share.rstrip(")"), percentage)
    if splits is not None:
        checks.add(f"{label} splits", splits, stats.get("splits", 0))
    for metric, published in zip(("mean", "median", "annual"), (*returns, annual)):
        checks.add(f"{label} {metric} return", published,
                   model.percent(stats[metric]) if stats else None)
    for metric, published in holds.items():
        checks.add(f"{label} {metric} hours", published,
                   model.hours(stats[metric + "_hold"]) if stats else None)


def compare_tables(checks, study):
    totals, groups, examples = observed_tables()
    for threshold, positions, zero, splits, mean, median, hours, annual in totals:
        rows = study.rows[model.micro(threshold)]
        holds = dict(zip(("mean", "median", "max"), hours.split(" / ")))
        compare_group(checks, threshold, rows, positions, zero,
                      (mean, median), annual, holds, splits)
    for threshold, group, positions, zero, returns, hours, annual in groups:
        flag = {"No flag": "no dispute flag", "Disputed": "disputed"}[group]
        rows = [row for row in study.rows[model.micro(threshold)] if row.dispute == flag]
        compare_group(checks, f"{threshold} {group}", rows, positions, zero,
                      returns.split(" / "), annual, {"median": hours})
    for thresholds, name, prices, pnl, hours, block in examples:
        market_id, _, side = name.split(", ", 2)
        entry, payout = prices.split(" → ")
        for threshold in thresholds.split(" and "):
            rows = study.rows[model.micro(threshold)]
            row = next((item for item in rows if item.market_id == market_id), None)
            label = f"{threshold} #{market_id}"
            checks.add(f"{label} in bottom three", True, row in worst_three(rows))
            checks.add(f"{label} market question", MARKET_QUESTIONS[market_id], row.question if row else None)
            checks.add(f"{label} side", side, row.side if row else None)
            checks.add(f"{label} entry", entry, Decimal(row.price) / model.MICRO if row else None)
            checks.add(f"{label} payout", payout, Decimal(row.payout) / model.MICRO if row else None)
            checks.add(f"{label} net pUSD", pnl, cash(row.received - row.cost) if row else None)
            checks.add(f"{label} hours", hours, model.hours(row.held) if row else None)
            checks.add(f"{label} block", block, row.block if row else None)
    figure_rows = figures.measured_thresholds(study)
    if figure_rows:
        return figures.returns_by_threshold(figure_rows).encode("utf-8")


def compare_main(checks, study, covered):
    count = sum(study.covered.values())
    checks.add("eligible conditions", 9244, study.frame)
    checks.add("sampled", 800, study.sample)
    checks.add("covered", 753, count)
    from_logs = sum(bool(resolution.get("ctf_log")) for _, resolution, _ in covered)
    checks.add("Data API settlements", 642, len(covered) - from_logs)
    checks.add("Polygon log settlements", 111, from_logs)
    checks.add("excluded", 47, sum(study.excluded.values()))
    checks.add("outside settlement window", 27, study.excluded["settled outside the resolution window"])
    checks.add("without matching payout log", 20,
               study.excluded["no matching v1 CTF payout in the scanned blocks"])
    by_settlement = sorted((info.settled, info.block) for _, _, info in covered)
    for name, index, stamp, block in (("earliest", 0, "2026-11-24T12:13:34Z", 97877963),
                                     ("latest", -1, "2026-11-25T07:30:02Z", 97924222)):
        checks.add(f"{name} settlement UTC", stamp,
                   recording.iso(by_settlement[index][0]) if by_settlement else None)
        checks.add(f"{name} settlement block", block, by_settlement[index][1] if by_settlement else None)
    gap_count = sum(study.gaps.values())
    checks.add("distinct token/time points", 472116, gap_count + 2 * count)
    seen = 0
    median_gap = None
    for gap, n in sorted(study.gaps.items()):
        seen += n
        if 2 * seen >= gap_count:
            median_gap = gap
            break
    checks.add("median gap seconds", 60, median_gap)
    checks.add("longest gap seconds", 153, max(study.gaps, default=None))
    for rate, n in (("0.01", 114), ("0.05", 639)):
        checks.add(f"markets with fee rate {rate}", n, study.rates[model.micro(rate)])
    flagged = [(m, r) for m, r, _ in covered if "disputed" in recording.array(m.get("umaResolutionStatuses"))]
    checks.add("Gamma disputed", 13, len(flagged))
    checks.add("Gamma disputed, Data API false", 13,
               sum(r.get("was_disputed") is False for _, r in flagged))
    # Gamma has several event pages for the same match. Each names the game.
    games = {event.get("gameId") for m, _ in flagged for event in m.get("events", [])}
    checks.add("games among Gamma disputed", 1, len(games) if None not in games else None)
    checks.add("disputed markets on Rangers vs Aberdeen", 13, sum(
        any("rangers" in event.get("title", "").lower() and "aberdeen" in event.get("title", "").lower()
            for event in m.get("events", [])) for m, _ in flagged))
    checks.add("no dispute flag", 740, study.covered["no dispute flag"])
    checks.add("sports by fee type", 628, sum(
        (market.get("feeType") or "").startswith("sports_fees") for market, _, _ in covered))
    svg = compare_tables(checks, study)
    original_svg = (LESSON / "figures/returns-by-threshold.svg").read_bytes()
    checks.add("figure SHA-256", hashlib.sha256(original_svg).hexdigest(),
               hashlib.sha256(svg).hexdigest() if svg else None)

    checks.add("0.95 positive payouts", 299, sum(r.payout > 0 for r in study.rows[950000]))
    eth = []
    for threshold in (950000, 970000):
        rows = study.rows[threshold]
        eth.append(next((r for r in rows if r.market_id == "7291455"), None))
        worst_loss = min((r.received - r.cost for r in rows), default=None)
        checks.add(f"{Decimal(threshold) / model.MICRO} largest cash loss market", "7291455",
                   ",".join(sorted(r.market_id for r in rows if r.received - r.cost == worst_loss)))
    checks.add("same ETH Up purchase at 0.95 and 0.97", True, eth[0] is not None and eth[0] == eth[1])
    high = study.rows[990000]
    paid = sum(model.SHARES * r.price for r in high)
    cost = sum(r.cost for r in high)
    received = sum(r.received for r in high)
    checks.add("0.99 prices above threshold", 108, sum(r.price > 990000 for r in high))
    checks.add("0.99 full payouts", 123, sum(r.payout == model.MICRO for r in high))
    checks.add("0.99 payout pUSD", "12300", cash(received))
    checks.add("0.99 purchase pUSD", "12230.05000", cash(paid))
    checks.add("0.99 entry fees pUSD", "2.05831", cash(cost - paid))
    checks.add("0.99 net gain pUSD", "67.89169", cash(received - cost))
    checks.add("100 shares at 0.99 loss before fees pUSD", "99", cash(model.SHARES * 990000))
    checks.add("one extra loss before fees exceeds the 0.99 gain", True, model.SHARES * 990000 > received - cost)
    end = {info.market_id: market["endDate"] for market, _, info in covered}
    checks.add("threshold entries outside the last six hours", 0, sum(
        not (r.market_id in end and recording.epoch(end[r.market_id], round_up=True) - 21600
             <= r.entry < recording.epoch(end[r.market_id]))
        for rows in study.rows.values() for r in rows))
    return svg


def compare_earlier(checks, study):
    low = study.rows[950000]
    checks.add("0.95 positions", 304, len(low))
    checks.add("0.95 zero payouts", 4, sum(r.payout == 0 for r in low))
    checks.add("0.95 mean return", "1.113%", model.percent(model.summary(low)["mean"]) if low else None)
    puck = next((row for row in study.rows[990000] if row.market_id == "7290731"), None)
    checks.add("#7290731 seconds", 7299, puck.held if puck else None)
    checks.add("#7290731 exact hours", "2.0275", Decimal(puck.held) / 3600 if puck else None)
    checks.add("#7290731 displayed hours", "2.028", model.hours(puck.held) if puck else None)

    # Commit 0140a7d used the float formatter below. Include every holding time the
    # report printed, including group summaries and the three selected rows.
    changes = set()
    for threshold, rows in study.rows.items():
        displayed = [(row.market_id, row.held) for row in worst_three(rows)]
        for group in ("all", *model.GROUPS):
            selected = rows if group == "all" else [r for r in rows if r.dispute == group]
            if selected:
                stats = model.summary(selected)
                displayed.extend((f"{threshold}/{group}/{key}", stats[key])
                                 for key in ("mean_hold", "median_hold", "max_hold"))
        for name, seconds in displayed:
            if f"{float(seconds / 3600):.3f}" != model.hours(seconds):
                changes.add(name)
    checks.add("only changed holding-time display", "7290731", ",".join(sorted(changes)))


def build_comparison(study, covered, read_times, window, original=False):
    checks = Comparison()
    main = window == "16-22"
    first, last, count = (("11:59:01", "12:03:53", 250) if main else ("10:08:56", "10:13:29", 253))
    status = None if original else "separate recording"
    checks.add("responses read", count, len(read_times), status)
    checks.add("first read UTC", f"2026-11-30T{first}Z", recording.iso(min(read_times)), status)
    checks.add("last read UTC", f"2026-11-30T{last}Z", recording.iso(max(read_times)), status)
    checks.add("ordered sample condition-list SHA-256", COHORT_HASH[window], study.sample_hash)
    svg = None
    if main:
        svg = compare_main(checks, study, covered)
    else:
        compare_earlier(checks, study)
    return checks.buffer.getvalue(), svg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", metavar="NAME", help="record or resume under data/")
    mode.add_argument("--offline", metavar="NAME", help="replay only the responses under data/")
    parser.add_argument("--window", choices=("16-22", "17-23"), default="16-22")
    parser.add_argument("--original", action="store_true", help="compare original read times")
    parser.add_argument("--figure", type=Path, help="write the figure rebuilt from measured rows")
    args = parser.parse_args()
    name = args.record or args.offline
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
        parser.error("invalid recording name")
    if args.figure and args.window != "16-22":
        parser.error("the published figure covers the 16-22 window")
    source = recording.Recording(recording.DATA / name, offline=args.offline is not None)
    covered = []
    try:
        study = model.run(source, window=args.window, on_covered=lambda m, r, d: covered.append((m, r, d)))
        tsv, svg = build_comparison(study, covered, source.read_times, args.window, args.original)
        sys.stdout.write(tsv)
        if args.figure:
            if svg is None:
                raise ValueError("one or more thresholds have no positions for the figure")
            args.figure.write_bytes(svg)
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Could not audit the recording: {error}")


if __name__ == "__main__":
    main()
