"""Single-cycle and greedy integer benchmarks on a fixed set of V2 pools."""

from collections import defaultdict
from dataclasses import dataclass
from math import isqrt

MAX_RESERVE = 2**112 - 1  # PF-23


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4, including the floor in the pair's smallest output unit."""
    paid = 997 * amount_in
    return paid * reserve_out // (1000 * reserve_in + paid)


def quote(hops, amount):
    for reserve_in, reserve_out in hops:
        amount = amount_out(amount, reserve_in, reserve_out)
    return amount


def min_input(hops, target):
    """Smallest input reaching at least the integer target, if possible."""
    for reserve_in, reserve_out in reversed(hops):
        if target >= reserve_out:
            return None
        denominator = 997 * (reserve_out - target)
        target = (1000 * reserve_in * target + denominator - 1) // denominator
    return target


def max_cycle_input(hops):
    """Largest initial amount that fits all input reserves after integer hops (PF-23)."""
    limit = MAX_RESERVE
    for hop in reversed(hops):
        # The first input that sends limit + 1 or more into the suffix is too large.
        first_excess = min_input([hop], limit + 1)
        limit = MAX_RESERVE - hop[0]
        if first_excess is not None:
            limit = min(limit, first_excess - 1)
    return limit


@dataclass(frozen=True)
class Size:
    amount_in: int
    profit: int
    upper: int


def size_cycle(hops):
    """Size a cycle, replay it in integers, and bound any missed profit."""
    # The unrounded path has output a*d/(b+c*d). Compose one swap at a time.
    a, b, c = 1, 1, 0
    for x, y in hops:
        a, b, c = 997 * y * a, 1000 * x * b, 1000 * x * c + 997 * a
    if a <= b:
        return Size(0, 0, 0)
    limit = max_cycle_input(hops)
    optimum = (isqrt(a * b) - b) // c
    if limit <= optimum:
        # The unrounded gain increases up to the optimum.
        optimum = limit
        upper = a * limit // (b + c * limit) - limit
    else:
        # Integer profit <= floor((a+b-2*sqrt(a*b))/c).
        upper = (a + b - (isqrt(4 * a * b - 1) + 1)) // c

    # With coarse token units many inputs buy exactly the same amount.
    # Try the cheapest input that crosses each nearby output threshold.
    candidates = {0, optimum, min(optimum + 1, limit)}
    out = optimum
    for i, (x, y) in enumerate(hops, 1):
        out = amount_out(out, x, y)
        for target in (out, out + 1):
            needed = min_input(hops[:i], target)
            if needed is not None and needed <= limit:
                candidates.add(needed)

    def best_of(amounts):
        return max((quote(hops, amount) - amount, -amount) for amount in amounts)

    profit, negative_input = best_of(candidates)
    if profit == upper:
        return Size(-negative_input, profit, upper)

    # Any input that beats this candidate must also do so on the unrounded
    # curve: c*d^2 - (a-b-c*goal)*d + b*goal <= 0. Search that interval
    # when any token along the route has at most 65 possible balances.
    goal = profit + 1
    linear = a - b - c * goal
    root = isqrt(linear * linear - 4 * c * b * goal)
    low = -((root - linear) // (2 * c))
    high = min(limit, (linear + root) // (2 * c))
    for i in range(len(hops)):
        # Any feasible path pays at most high WETH and gets at least low+goal.
        start = min_input(hops[i:], low + goal)
        stop = quote(hops[:i], high)
        if start is None or start > stop:
            return Size(-negative_input, profit, profit)
        if stop - start <= 64:
            # For a given intermediate balance, the cheapest prefix dominates
            # every other input that produces exactly that balance.
            sizes = {min_input(hops[:i], target) for target in range(start, stop + 1)}
            sizes.discard(None)
            profit, negative_input = max((profit, negative_input), best_of(sizes))
            return Size(-negative_input, profit, profit)
    return Size(-negative_input, profit, upper)


class EnumerationLimit(ValueError):
    """Exhaustive simple-cycle enumeration exceeded the lesson's work budget."""


def simple_cycles(pools, weth, max_hops=None):
    """Yield directed WETH cycles with no repeated token before returning."""
    if max_hops is not None and max_hops < 2:
        raise ValueError("max_hops must be at least two")
    edges = defaultdict(list)
    for index, pool in enumerate(pools):
        a, b = pool["token0"], pool["token1"]
        if a != b and pool["r0"] > 0 and pool["r1"] > 0:
            edges[a].append((b, index, 0))
            edges[b].append((a, index, 1))
    limit = max_hops or len(edges)
    stack = [(weth, frozenset([weth]), ())]
    examined = 0
    while stack:
        token, seen, path = stack.pop()
        for other, index, side in edges[token]:
            examined += 1
            if examined > 500_000:
                raise EnumerationLimit("simple-cycle enumeration exceeded 500,000 edge visits")
            hop = (index, side)
            if other == weth:
                # A two-hop cycle must use two different parallel pools.
                if path and path[0][0] != index:
                    yield path + (hop,)
            elif other not in seen and len(path) + 1 < limit:
                stack.append((other, seen | {other}, path + (hop,)))


@dataclass(frozen=True)
class Step:
    pools: tuple
    amount_in: int
    profit: int
    upper: int


@dataclass
class Baselines:
    cycle_count: int
    best_profit: int
    best_upper: int
    greedy_profit: int
    steps: list
    remaining_upper: int
    max_step_gap: int


def cycle_baselines(pools, weth, max_hops=None):
    """Re-rank after each greedy fill. Copy reserves so the router sees the same start."""
    pools = sorted(pools, key=lambda p: p["address"])
    reserves = [[p["r0"], p["r1"]] for p in pools]
    routes = list(simple_cycles(pools, weth, max_hops))
    by_pool = defaultdict(set)
    for i, path in enumerate(routes):
        for index, _ in path:
            by_pool[index].add(i)

    def size(path):
        hops = [(reserves[j][side], reserves[j][1 - side]) for j, side in path]
        return size_cycle(hops)

    sizes = [size(path) for path in routes]
    best_upper = max((s.upper for s in sizes), default=0)
    best_profit = max((s.profit for s in sizes), default=0)
    steps = []
    max_step_gap = 0
    while sizes:
        i = max(range(len(sizes)), key=lambda i: sizes[i].profit)
        selected = sizes[i]
        if selected.profit == 0:
            break
        round_upper = max(s.upper for s in sizes)
        max_step_gap = max(max_step_gap, round_upper - selected.profit)
        path = routes[i]
        addresses = tuple(pools[j]["address"] for j, _ in path)
        steps.append(Step(addresses, selected.amount_in, selected.profit, round_upper))
        amount = selected.amount_in
        affected = set()
        for j, side in path:
            out = amount_out(amount, reserves[j][side], reserves[j][1 - side])
            reserves[j][side] += amount
            reserves[j][1 - side] -= out
            amount = out
            affected.update(by_pool[j])
        for j in affected:
            sizes[j] = size(routes[j])
    return Baselines(
        cycle_count=len(routes),
        best_profit=best_profit,
        best_upper=best_upper,
        greedy_profit=sum(s.profit for s in steps),
        steps=steps,
        remaining_upper=max((s.upper for s in sizes), default=0),
        max_step_gap=max_step_gap,
    )
