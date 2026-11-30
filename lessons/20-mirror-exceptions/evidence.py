"""Compare pinned public book views in NO price coordinates (PF-14, PF-15)."""

from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from itertools import groupby


MICRO = 10**6
NS_PER_MS = 1_000_000
OUTCOMES = ("yes", "no")
PATHS = ("batch", "single")


@lru_cache(maxsize=32768)
def to_micro(text):
    """Convert a decimal string exactly, including sizes above float precision."""
    numerator, denominator = Decimal(text).as_integer_ratio()
    units, remainder = divmod(numerator * MICRO, denominator)
    if remainder:
        raise ValueError(f"{text} is finer than one millionth")
    return units


def _depth(book, outcome):
    """Positive resting sizes on each NO side, keyed by NO price."""
    depth = {}
    for no_side, yes_side in (("asks", "bids"), ("bids", "asks")):
        side = no_side if outcome == "no" else yes_side
        levels = {}
        for level in book[side]:
            price = to_micro(level["price"])
            size = to_micro(level["size"])
            if size:
                levels[price if outcome == "no" else MICRO - price] = size
        depth[no_side] = levels
    return depth


def _differences(implied, shown):
    differences = []
    for side, top in (("asks", min), ("bids", max)):
        yes, no = implied[side], shown[side]
        if yes == no:
            continue
        best = {top(yes, default=None), top(no, default=None)}
        for price in sorted(yes.keys() | no.keys()):
            if yes.get(price, 0) != no.get(price, 0):
                differences.append({
                    "side": side, "price": price, "implied": yes.get(price, 0),
                    "shown": no.get(price, 0), "best": price in best,
                })
    return differences


def compare(yes, no):
    """All mismatched levels, including a best price missing from one view."""
    return _differences(_depth(yes, "yes"), _depth(no, "no"))


def has_paired_quote(yes, no):
    """Lesson 7 can sum bids or asks when that side exists on both books."""
    return any(yes[side] and no[side] for side in ("bids", "asks"))


@dataclass
class View:
    asset: str
    timestamp: int
    hash: str
    depth: dict


def request_window_ns(record):
    """Earliest possible start and latest possible end, including old recordings."""
    if "start_ns" in record:
        return record["start_ns"], record["end_ns"]
    # The old recorder floored each reading independently to milliseconds.
    return record["start_ms"] * NS_PER_MS, (record["end_ms"] + 1) * NS_PER_MS - 1


class Sample:
    def __init__(self, sample):
        self.start, self.end = request_window_ns(sample)
        self.windows = {
            outcome: request_window_ns(reply)
            for outcome, reply in sample.get("responses", {}).items()
        }
        if not self.windows:
            self.windows = {
                outcome: request_window_ns({"start_ms": start, "end_ms": end})
                for outcome, (start, end) in sample.get("windows", {}).items()
            }
        self.views = {}
        for outcome in OUTCOMES:
            book = sample[outcome]
            if book is not None:
                self.views[outcome] = View(
                    book["asset_id"], int(book["timestamp"]), book["hash"], _depth(book, outcome)
                )
        self.diffs = []
        self.clear = False
        if len(self.views) == 2:
            yes, no = self.views["yes"], self.views["no"]
            self.diffs = _differences(yes.depth, no.depth)
            self.clear = not self.diffs and yes.timestamp == no.timestamp

    def window(self, outcome):
        return self.windows.get(outcome, (self.start, self.end))


def _conflict(left, right, outcome, original_levels):
    """Show an endpoint difference at a level that triggered this investigation."""
    a, b = left.views.get(outcome), right.views.get(outcome)
    if a is None or b is None or a.asset != b.asset:
        return None
    for difference in original_levels:
        side, price = difference["side"], difference["price"]
        if a.depth[side].get(price, 0) != b.depth[side].get(price, 0):
            return {
                "outcome": outcome, "side": side, "price": price,
                "first_timestamp": a.timestamp, "other_timestamp": b.timestamp,
            }
    return None


def _same_timestamp_evidence(trigger, rounds):
    # A server timestamp can recur on the other route in a different round.
    batches = [trigger] + [row["batch"] for row in rounds]
    for row in rounds:
        single = row["single"]
        for outcome, view in single.views.items():
            for batch in batches:
                other = batch.views.get(outcome)
                if other is not None and other.timestamp == view.timestamp:
                    conflict = _conflict(batch, single, outcome, trigger.diffs)
                    if conflict:
                        return dict(conflict, method="same timestamp")
    return None


def _bracket_evidence(trigger, rounds):
    # A-B-A: one path repeats a pinned token state on either side of a
    # different result from the other path. Overlapping requests cannot
    # establish that order. A changed or missing token breaks the run.
    histories = {
        "batch": [trigger] + [row["batch"] for row in rounds],
        "single": [row["single"] for row in rounds],
    }
    for path, other_path in (("batch", "single"), ("single", "batch")):
        for outcome in OUTCOMES:
            for view, group in groupby(histories[path], key=lambda s: s.views.get(outcome)):
                unchanged = list(group)
                if view is None or len(unchanged) < 2:
                    continue
                before, after = unchanged[0], unchanged[-1]
                left_end, right_start = before.window(outcome)[1], after.window(outcome)[0]
                for between in histories[other_path]:
                    start, end = between.window(outcome)
                    if left_end < start and end < right_start:
                        conflict = _conflict(before, between, outcome, trigger.diffs)
                        if conflict:
                            return dict(conflict, method="bracket", path=path)
    return None


def _stable_span_ms(rounds):
    """Lower bound between follow-ups sharing the same mismatched pair on both routes."""
    previous, since = None, 0
    span = 0
    for row in rounds:
        batch, single = row["batch"], row["single"]
        if not batch.diffs or batch.views != single.views:
            previous = None
        elif batch.views != previous:
            previous, since = batch.views, max(batch.end, single.end)
        else:
            span = max(span, min(batch.start, single.start) - since)
    return span // NS_PER_MS


def _original_episode(trigger, rounds):
    """Keep reads through the first round that loses the original mismatch."""
    original = {(d["side"], d["price"]) for d in trigger.diffs}
    for row in rounds:
        # The final round can provide evidence of different endpoints or a
        # catch-up. An unrelated later mismatch cannot explain this trigger.
        yield row
        if any(len(sample.views) < 2 for sample in row.values()):
            break
        if not any((d["side"], d["price"]) in original
                   for sample in row.values() for d in sample.diffs):
            break


def _catch_up(trigger, rounds):
    yes, no = (trigger.views[outcome] for outcome in OUTCOMES)
    if yes.timestamp == no.timestamp:
        return None
    older, newer = ("yes", "no") if yes.timestamp < no.timestamp else ("no", "yes")
    leader = trigger.views[newer]
    previous = dict.fromkeys(PATHS, trigger.views[older].timestamp)
    for row in rounds:
        for path, sample in row.items():
            follower = sample.views.get(older)
            if (sample.views.get(newer) != leader or follower is None
                    or not previous[path] <= follower.timestamp <= leader.timestamp):
                return None
            previous[path] = follower.timestamp
        if all(
            sample.clear and sample.views[older].hash != trigger.views[older].hash
            for sample in row.values()
        ):
            return older
    return None


def classify(trigger, rounds):
    """Classify one screening mismatch and return its observed timing bounds.

    last_seen_ms is a lower bound on the span between observed mismatches.
    first_clear_ms is an upper bound from detection to the first round with
    two timestamp-matched mirrors after the final observed mismatch. Neither
    measures what happened between reads. None means no such round was seen.
    """
    trigger = Sample(trigger)
    if not trigger.diffs:
        raise ValueError("the trigger must contain a mirror mismatch")
    rounds = [{path: Sample(row[path]) for path in PATHS} for row in rounds]
    for row in rounds:
        for sample in row.values():
            if any(view.asset != trigger.views[side].asset for side, view in sample.views.items()):
                raise ValueError("follow-up asset_id disagrees with trigger")
    best_levels = [level for level in trigger.diffs if level["best"]]
    last_seen = 0
    first_clear = None
    clear_round = None
    reappeared = False
    cross_depth_rounds = 0
    reproduced_on_both = False
    for index, row in enumerate(rounds):
        batch, single = row["batch"].views, row["single"].views
        if len(batch) == len(single) == 2:
            cross_depth_rounds += any(batch[s].depth != single[s].depth for s in OUTCOMES)
            reproduced_on_both |= batch == single == trigger.views
        mismatches = [sample for sample in row.values() if sample.diffs]
        if mismatches:
            last_seen = max(last_seen, max(sample.start for sample in mismatches) - trigger.end)
            best_levels.extend(level for sample in mismatches for level in sample.diffs
                               if level["best"])
            reappeared |= first_clear is not None
            first_clear = clear_round = None
        elif first_clear is None and all(sample.clear for sample in row.values()):
            first_clear = max(sample.end for sample in row.values()) - trigger.start
            clear_round = index

    episode = list(_original_episode(trigger, rounds))
    endpoint = _same_timestamp_evidence(trigger, rounds) or _bracket_evidence(trigger, episode)
    stable_span = _stable_span_ms(episode)
    lagging = _catch_up(trigger, episode)
    if endpoint:
        kind = "endpoints"
    elif stable_span >= 2000:
        kind = "stable"
    elif lagging:
        kind = "lag"
    elif clear_round == 0 and not reappeared:
        kind = "gone"
    else:
        kind = "unresolved"
    return {
        "kind": kind, "best": bool(best_levels), "last_seen_ms": last_seen // NS_PER_MS,
        "best_price_differs": any(d["implied"] == 0 or d["shown"] == 0 for d in best_levels),
        "first_clear_ms": None if first_clear is None else (first_clear + NS_PER_MS - 1) // NS_PER_MS,
        "lagging": lagging, "endpoint": endpoint,
        "stable_span_ms": stable_span, "reappeared": reappeared,
        "cross_depth_rounds": cross_depth_rounds, "reproduced_on_both": reproduced_on_both,
    }
