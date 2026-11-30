"""Measure one YES set and summarize comparable event reads."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction

MICRO = 1_000_000
FEE_STEP = 10
OUTCOME_BANDS = {2: "2-4", 5: "5-9", 10: "10-19", 20: "20+"}


@dataclass(frozen=True)
class Measurement:
    gap: int
    fee: int
    depth: int

    @property
    def ratio(self):
        return Fraction(self.gap, self.fee) if self.fee else None


def measure_side(books, rate, side):
    """All books must have been returned. Prices, fees and sizes are in millionths."""
    if side not in ("bid", "ask"):
        raise ValueError("unknown book side")
    levels = [book[side] for book in books if book[side] is not None]
    if side == "ask" and len(levels) != len(books):
        return None
    # On a sale an empty bid leaves the leg unsold. It contributes no proceeds or fee.
    total = sum(price for price, _ in levels)
    gap = total - MICRO if side == "bid" else MICRO - total
    # PF-16, with the per-leg rounding convention from lesson 8, for one share per leg.
    fee = sum(rate * p * (MICRO - p) // (MICRO**2 * FEE_STEP) * FEE_STEP for p, _ in levels)
    return Measurement(gap, fee, min((size for _, size in levels), default=0))


@dataclass
class Group:
    events: int = 0
    eligible: int = 0
    measured_events: set = field(default_factory=set)
    crossing_events: set = field(default_factory=set)
    gaps: list = field(default_factory=list)
    fees: list = field(default_factory=list)
    ratios: list = field(default_factory=list)
    depths: list = field(default_factory=list)
    spans_ms: list = field(default_factory=list)
    matched_pairs: int = 0
    matched_ms: int = 0

    def add(self, event_id, state):
        self.eligible += 1
        if state is None:
            return
        self.measured_events.add(event_id)
        self.gaps.append(state.gap)
        self.fees.append(state.fee)
        if state.fee:
            self.ratios.append(state.ratio)
        if state.gap > state.fee:
            self.depths.append(state.depth)
            self.crossing_events.add(event_id)


class EventSide:
    """Track consecutive observations of one event on one side of its books."""

    def __init__(self, event_id, groups, interval_ms):
        self.event_id = event_id
        self.groups = groups
        self.interval_ms = interval_ms
        for group in groups:
            group.events += 1
        self.first_ms = None
        self.last_ms = None
        self.last_seq = None
        self.last_fingerprint = None

    def finish_run(self):
        if self.first_ms is not None:
            for group in self.groups:
                group.spans_ms.append(self.last_ms - self.first_ms)
            self.first_ms = None

    def observe(self, state, seq, read_ms, fingerprint):
        for group in self.groups:
            group.add(self.event_id, state)
        if state is None or state.gap <= state.fee:
            self.finish_run()
            return
        if self.first_ms is not None:
            delta = read_ms - self.last_ms
            if seq != self.last_seq + 1 or not 0 < 2 * delta <= 3 * self.interval_ms:
                self.finish_run()
            elif fingerprint == self.last_fingerprint:
                for group in self.groups:
                    group.matched_pairs += 1
                    group.matched_ms += delta
        if self.first_ms is None:
            self.first_ms = read_ms
        self.last_ms = read_ms
        self.last_seq = seq
        self.last_fingerprint = fingerprint


@dataclass
class Analysis:
    by_rate: dict
    by_outcomes: dict
    by_rate_size: dict
    polls: int
    started_ms: int
    ended_ms: int


def analyze(header, polls):
    """Consume validated recording rows once. Missing books break runs on both sides."""
    by_rate = defaultdict(Group)
    by_outcomes = defaultdict(Group)
    by_rate_size = defaultdict(Group)
    trackers = {}
    for event in header["events"]:
        n = len(event["tokens"])
        lower = max(bound for bound in OUTCOME_BANDS if bound <= n)
        for side in ("bid", "ask"):
            groups = (
                by_rate[event["rate"], side],
                by_outcomes[n, side],
                by_rate_size[event["rate"], lower, side],
            )
            if side == "bid" or event["complete"]:
                trackers[event["id"], side] = EventSide(event["id"], groups, header["interval_ms"])

    count = 0
    first_ms = None
    last_ms = None
    for poll in polls:
        count += 1
        if first_ms is None:
            first_ms = poll["started_ms"]
        last_ms = poll["ended_ms"]
        for event in header["events"]:
            books = [poll["books"].get(token) for token in event["tokens"]]
            available = all(book is not None for book in books)
            read_ms = fingerprint = None
            if available:
                read_ms = books[0]["read_ms"]
                if any(book["read_ms"] != read_ms for book in books):
                    raise ValueError(f"event {event['id']} spans book batches")
                fingerprint = tuple((b["hash"], b["timestamp_ms"]) for b in books)
            for side in ("bid", "ask"):
                tracker = trackers.get((event["id"], side))
                if tracker is not None:
                    state = measure_side(books, event["rate"], side) if available else None
                    tracker.observe(state, poll["seq"], read_ms, fingerprint)
    if not count:
        raise ValueError("recording contains no polls")
    for tracker in trackers.values():
        tracker.finish_run()
    return Analysis(dict(by_rate), dict(by_outcomes), dict(by_rate_size), count, first_ms, last_ms)


def percentiles(values, percent=(10, 50, 90, 100), scale=1, places=3):
    """Nearest-rank percentiles of exact values, rounded only for display."""
    if not values:
        return "-"
    ordered = sorted(values)
    ranks = [(p * len(ordered) + 99) // 100 for p in percent]
    return "/".join(f"{float(ordered[rank - 1]) / scale:.{places}f}" for rank in ranks)


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds")


def table(headings, rows):
    cells = [headings, *([str(item) for item in row] for row in rows)]
    widths = [max(map(len, column)) for column in zip(*cells)]
    return ["  ".join(text.rjust(width) for text, width in zip(row, widths)) for row in cells]


def format_report(analysis):
    lines = [
        f"{analysis.polls} polls, {utc(analysis.started_ms)} to {utc(analysis.ended_ms)}",
        "Each observation counts once, including repeated books.",
        "Gap is bids minus 1 or 1 minus asks, in pUSD per set. Edge counts ratios in [0.8, 1.2].",
        "Events and states show measured/eligible. An undefined ratio has zero fee.",
        "Quantile columns give p10/p50/p90/max (nearest rank).",
    ]
    groups = []
    for label, grouped in (("rate", analysis.by_rate), ("outcomes", analysis.by_outcomes)):
        rows = []
        for (key, side), group in sorted(grouped.items(), key=lambda x: (x[0][0], x[0][1] == "ask")):
            name = f"{key / MICRO:.2f}" if label == "rate" else str(key)
            groups.append((f"{label} {name}", side, group))
            edge = sum(Fraction(4, 5) <= ratio <= Fraction(6, 5) for ratio in group.ratios)
            mgap = percentiles(group.gaps, (50,), MICRO, 6)
            mfee = percentiles(group.fees, (50,), MICRO, 6)
            rows.append((name, side, f"{len(group.measured_events)}/{group.events}",
                         f"{len(group.gaps)}/{group.eligible}", len(group.ratios),
                         percentiles(group.ratios), edge, sum(gap > 0 for gap in group.gaps), len(group.depths),
                         len(group.crossing_events), f"{mgap}/{mfee}"))
        lines.append("")
        lines.extend(table((label, "side", "events", "states", "ratios", "ratio p10/p50/p90/max",
                            "edge", "gap>0", "gap>fee", "events>fee", "median gap (pUSD)/fee (USDC)"), rows))

    lines.extend(["", "Fee rate and tradable outcome count together"])
    rows = []
    joint = sorted(analysis.by_rate_size.items(), key=lambda x: (*x[0][:2], x[0][2] == "ask"))
    for (rate, lower, side), group in joint:
        rows.append((f"{rate / MICRO:.2f}", OUTCOME_BANDS[lower], side,
                     f"{len(group.measured_events)}/{group.events}", f"{len(group.gaps)}/{group.eligible}",
                     len(group.ratios), percentiles(group.ratios), percentiles(group.gaps, scale=MICRO, places=6)))
    lines.extend(table(("rate", "outcomes", "side", "events", "states", "ratios", "ratio p10/p50/p90/max",
                        "gap p10/p50/p90/max (pUSD)"), rows))

    lines.extend(["", "Zero-fee observations"])
    rows = []
    for label, side, group in groups:
        gaps = [gap for gap, fee in zip(group.gaps, group.fees) if fee == 0]
        if gaps:
            rows.append((label, side, len(gaps), gaps.count(0), sum(gap > 0 for gap in gaps),
                         percentiles(gaps, scale=MICRO, places=6)))
    if rows:
        lines.extend(table(("group", "side", "states", "gap=0", "gap>0", "gap p10/p50/p90/max (pUSD)"), rows))
    else:
        lines.append("No measured state had zero fee.")

    lines.extend([
        "",
        "Strict exceedances (gap > fee)",
        "Span runs from the first to the last exceedance in a run. A singleton spans zero seconds.",
        "Missed samples and gaps over 1.5 poll intervals end a run.",
        "Matching pairs have identical hashes and book timestamps on every leg in adjacent reads.",
    ])
    rows = []
    for label, side, group in groups:
        if group.depths:
            pairs = len(group.depths) - len(group.spans_ms)
            whole = sum(depth >= MICRO for depth in group.depths)
            rows.append((label, side, len(group.spans_ms), percentiles(group.spans_ms, scale=1000),
                         f"{sum(group.spans_ms) / 1000:.3f}", f"{group.matched_pairs}/{pairs}",
                         f"{group.matched_ms / 1000:.3f}", percentiles(group.depths, scale=MICRO, places=6),
                         f"{whole}/{len(group.depths)}"))
    if rows:
        lines.extend(table(("group", "side", "runs", "span p10/p50/p90/max (s)", "total event-s",
                            "matching pairs/all", "matching event-s", "depth p10/p50/p90/max (sets)",
                            "depth >= 1 set"), rows))
    else:
        lines.append("No measured state exceeded its fee.")
    return "\n".join(lines)
