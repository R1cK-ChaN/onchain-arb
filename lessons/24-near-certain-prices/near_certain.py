"""Measure buying the first near-certain outcome seen before a market ends."""

import argparse
import hashlib
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
from statistics import median

from recording import (
    DATA, WINDOWS, FIDELITY_MINUTES, LOOKBACK, RESOLVED_FROM,
    RESOLVED_UNTIL, Recording, array, cohort, epoch, iso, observations,
)


MICRO = 1_000_000
SHARES = 100
THRESHOLDS = (950_000, 970_000, 990_000)
GROUPS = ("no dispute flag", "disputed", "unknown")
YEAR = 365 * 86400


class Excluded(ValueError):
    """A sampled market that cannot supply the comparison."""


@lru_cache(maxsize=8192)
def micro(value):
    scaled = Fraction(value) * MICRO
    if scaled.denominator != 1 or not 0 <= scaled <= MICRO:
        raise ValueError(f"value outside the millionth grid: {value}")
    return int(scaled)


def fee(price, rate):
    return SHARES * rate * price * (MICRO - price) // (MICRO ** 2 * 10) * 10


def fee_rate(market):
    if market.get("feesEnabled") is False:
        return 0
    schedule = market.get("feeSchedule")
    if market.get("feesEnabled") is True and isinstance(schedule, dict):
        exponent = schedule.get("exponent")
        if not isinstance(exponent, bool) and exponent == 1 and schedule.get("takerOnly") is True:
            try:
                return micro(str(schedule.get("rate")))
            except (ValueError, ZeroDivisionError):
                pass
    raise Excluded("unsupported or missing fee schedule")


@dataclass(frozen=True)
class Market:
    market_id: str
    question: str
    sides: tuple
    payouts: tuple
    start: int
    stop: int
    settled: int
    block: int
    dispute: str
    rate: int


def prepare(market, resolution):
    if resolution and resolution.get("ctf_checked") and not resolution.get("ctf_log"):
        raise Excluded("no matching v1 CTF payout in the scanned blocks")
    if not resolution or resolution.get("status") != "resolved":
        raise Excluded("no resolved condition")
    if not resolution.get("resolved_at") or not resolution.get("resolved_block"):
        raise Excluded("missing settlement time or block")
    settled = epoch(resolution["resolved_at"])
    if not epoch(RESOLVED_FROM) <= settled < epoch(RESOLVED_UNTIL):
        raise Excluded("settled outside the resolution window")
    payouts = resolution.get("payouts")
    if (not isinstance(payouts, list) or len(payouts) != 2
            or not all(type(value) is int and 0 <= value <= MICRO for value in payouts)
            or sum(payouts) != MICRO):
        raise Excluded("missing or invalid settlement payouts")
    if [micro(value) for value in array(market.get("outcomePrices"))] != payouts:
        raise Excluded("Gamma and settlement payouts do not agree")
    if not market.get("closedTime"):
        raise Excluded("missing Gamma close time")
    end = epoch(market["endDate"])
    # Histories use whole seconds. Include only observations at or after each lower bound.
    start = epoch(market["endDate"], round_up=True) - LOOKBACK
    if market.get("acceptingOrdersTimestamp"):
        start = max(start, epoch(market["acceptingOrdersTimestamp"], round_up=True))
    stop = min(end, epoch(market["closedTime"]), settled)
    if start >= stop:
        raise Excluded("trading closed before the entry window")
    history = array(market.get("umaResolutionStatuses"))
    disputed = resolution.get("was_disputed")
    if disputed is True or "disputed" in history:
        group = "disputed"
    else:
        group = "no dispute flag" if disputed is False else "unknown"
    return Market(market["id"], market["question"], tuple(array(market["outcomes"])),
                  tuple(payouts), start, stop, settled, resolution["resolved_block"],
                  group, fee_rate(market))


@dataclass(frozen=True)
class Position:
    market_id: str
    question: str
    side: str
    entry: int
    settled: int
    block: int
    price: int
    payout: int
    cost: int
    dispute: str

    @property
    def received(self):
        return SHARES * self.payout

    @property
    def roi(self):
        return Fraction(self.received - self.cost, self.cost)

    @property
    def held(self):
        return self.settled - self.entry


def positions(market, histories):
    series = []
    gaps = Counter()
    for side, history in enumerate(histories):
        prices = {}
        for row in history:
            stamp = row["t"]
            if market.start <= stamp < market.stop:
                price = micro(row["p"])
                if prices.setdefault(stamp, price) != price:
                    raise Excluded("conflicting prices for one token at the same second")
        points = sorted((stamp, side, price) for stamp, price in prices.items())
        gaps.update(right[0] - left[0] for left, right in zip(points, points[1:]))
        series.append(points)
    if not any(series):
        raise Excluded("neither side has an in-window observation")
    if not all(series):
        raise Excluded("only one side has an in-window observation")
    ordered = sorted(series[0] + series[1])
    rows = {}
    for threshold in THRESHOLDS:
        first = next((point for point in ordered if point[2] >= threshold), None)
        if first is None:
            continue
        entry, side, price = first
        rows[threshold] = Position(
            market.market_id, market.question, market.sides[side], entry, market.settled,
            market.block, price, market.payouts[side], SHARES * price + fee(price, market.rate),
            market.dispute,
        )
    return rows, gaps


@dataclass
class Study:
    frame: int
    sample: int
    sample_hash: str
    excluded: Counter = field(default_factory=Counter)
    covered: Counter = field(default_factory=Counter)
    settlements: Counter = field(default_factory=Counter)
    rates: Counter = field(default_factory=Counter)
    gaps: Counter = field(default_factory=Counter)
    rows: dict = field(default_factory=lambda: {threshold: [] for threshold in THRESHOLDS})


def run(source, window="16-22", on_covered=None):
    frame, sample = cohort(source, window)
    ids = "\n".join(market["conditionId"] for market in sample)
    study = Study(frame, len(sample), hashlib.sha256(ids.encode()).hexdigest())
    for market, resolution, histories in observations(source, sample, window):
        try:
            details = prepare(market, resolution)
            study.settlements["CTF log" if resolution.get("ctf_log") else "Data API"] += 1
            entries, gaps = positions(details, histories)
        except Excluded as reason:
            study.excluded[str(reason)] += 1
            continue
        study.covered[details.dispute] += 1
        if on_covered is not None:
            on_covered(market, resolution, details)
        study.rates[details.rate] += 1
        study.gaps.update(gaps)
        for threshold, position in entries.items():
            study.rows[threshold].append(position)
    return study


def summary(rows):
    returns = [row.roi for row in rows]
    held = [Fraction(row.held) for row in rows]
    profit = sum(row.received - row.cost for row in rows)
    capital_seconds = sum(row.cost * row.held for row in rows)
    return {
        "losses": sum(row.payout == 0 for row in rows),
        "splits": sum(0 < row.payout < MICRO for row in rows),
        "mean": sum(returns) / len(rows), "median": median(returns),
        "mean_hold": sum(held) / len(rows), "median_hold": median(held), "max_hold": max(held),
        "annual": Fraction(profit * YEAR, capital_seconds),
    }


def percent(value):
    return f"{float(value * 100):.3f}%"


def hours(seconds):
    thousandths = round(Fraction(seconds) * 1000 / 3600)
    whole, remainder = divmod(thousandths, 1000)
    return f"{whole}.{remainder:03d}"


def report(study, read_times, window="16-22"):
    end_from, end_until = WINDOWS[window]
    print(f"Scheduled ends [{end_from}, {end_until}); resolutions [{RESOLVED_FROM}, {RESOLVED_UNTIL})")
    print(f"Public responses: {len(read_times)}, {iso(min(read_times))} to {iso(max(read_times))}")
    print(f"Frame: {study.frame}; sampled: {study.sample}; condition-list SHA-256: {study.sample_hash}")
    print(f"Entry window: last {LOOKBACK // 3600} hours; requested fidelity: {FIDELITY_MINUTES} min")
    print(f"Settlement sources before history coverage: {dict(sorted(study.settlements.items()))}")
    print(f"Both histories covered: {sum(study.covered.values())}, {dict(sorted(study.covered.items()))}")
    for reason, count in sorted(study.excluded.items()):
        print(f"Excluded: {count} {reason}")
    print(f"Applied fee rates (millionths) among covered markets: {dict(sorted(study.rates.items()))}")
    observations_count = sum(study.gaps.values()) + 2 * sum(study.covered.values())
    print(f"In-window price observations on covered markets: {observations_count}")
    accumulated = 0
    for gap, count in sorted(study.gaps.items()):
        accumulated += count
        if accumulated * 2 >= sum(study.gaps.values()):
            print(f"Within-token spacing: median (nearest rank) {gap}s, max {max(study.gaps)}s")
            break
    print("\nthreshold | dispute | entries | zero payouts (%) | splits | mean ROI | median ROI | "
          "mean / median / max hours | simple annual rate")
    for threshold, rows in study.rows.items():
        for group in ("all", *GROUPS):
            selected = rows if group == "all" else [row for row in rows if row.dispute == group]
            label = f"{threshold / MICRO:.2f} | {group} | {len(selected)}"
            if not selected:
                print(f"{label} | -- | -- | -- | -- | -- | --")
                continue
            stats = summary(selected)
            losses = stats["losses"]
            holds = " / ".join(hours(stats[key]) for key in ("mean_hold", "median_hold", "max_hold"))
            print(f"{label} | {losses} ({percent(Fraction(losses, len(selected)))}) | "
                  f"{stats['splits']} | {percent(stats['mean'])} | {percent(stats['median'])} | "
                  f"{holds} | {percent(stats['annual'])}")
        fees = sum(row.cost - SHARES * row.price for row in rows)
        profit = sum(row.received - row.cost for row in rows)
        print(f"  Net P&L {profit / MICRO:.5f} pUSD, entry fees {fees / MICRO:.5f} pUSD; "
              f"first prices >0.99: {sum(row.price > 990000 for row in rows)}, "
              f"exactly 1: {sum(row.price == MICRO for row in rows)}")
        worst = sorted(rows, key=lambda row: (row.roi, row.received - row.cost, -row.held, row.market_id))
        for row in worst[:3]:
            print(f"  #{row.market_id} {row.question} [{row.side}] {row.price / MICRO:g} -> "
                  f"{row.payout / MICRO:g}, {percent(row.roi)}, "
                  f"{(row.received - row.cost) / MICRO:.5f} pUSD; {iso(row.entry)} to "
                  f"{iso(row.settled)} ({hours(row.held)}h), block {row.block}, {row.dispute}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", nargs="?", const="", metavar="NAME",
                      help="save or resume public reads under data/NAME")
    mode.add_argument("--replay", "--offline", nargs="?", const="", metavar="NAME",
                      help="use only the responses stored under data/NAME")
    parser.add_argument("--window", choices=WINDOWS, default="16-22",
                        help="November 24 scheduled-end hours in UTC")
    args = parser.parse_args()
    offline = args.replay is not None
    name = args.replay if offline else args.record
    if not name:
        name = f"dec01-{args.window}"
        legacy = f"nov24-{args.window}"
        if offline and not (DATA / name).exists() and (DATA / legacy).is_dir():
            name = legacy
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        parser.error("recording name must use only letters, numbers, hyphens or underscores")
    source = Recording(DATA / name, offline=offline)
    try:
        study = run(source, args.window)
        report(study, source.read_times, args.window)
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f"Could not measure the sample: {error}")


if __name__ == "__main__":
    main()
