"""Solve the continuous, zero-gas routing problem with WETH as numeraire."""

from collections import defaultdict, deque
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil, isqrt

from baselines import MAX_RESERVE

FEE = Decimal("0.997")  # PF-4
PRECISION = 72


@dataclass(frozen=True)
class Trade:
    pool: str
    token_in: str
    token_out: str
    amount_in: Decimal
    amount_out: Decimal


@dataclass
class Solution:
    prices: dict
    trades: list
    net: dict
    upper: Decimal
    residual: Decimal
    iterations: int


def best_trade(pool, prices):
    """Maximise p_out * output - p_in * input on one continuous PF-4 curve."""
    a, b = pool["token0"], pool["token1"]
    x, y = pool["r0"], pool["r1"]
    value_in, value_out = prices[a] * x, prices[b] * y
    if value_in > value_out:
        a, b = b, a
        x, y = y, x
        value_in, value_out = value_out, value_in
    if FEE * value_out <= value_in or x == MAX_RESERVE:
        return None
    factor = (FEE * value_out / value_in).sqrt()
    amount_in = x * (factor - 1) / FEE
    if amount_in >= MAX_RESERVE - x:
        amount_in = Decimal(MAX_RESERVE - x)
        amount_out = y * FEE * amount_in / (x + FEE * amount_in)
    else:
        amount_out = y * (factor - 1) / factor
    return Trade(pool["address"], a, b, amount_in, amount_out)


def upper_wei(pools, prices):
    """Certify an integer upper bound when the base token's raw unit costs one.

    At any positive prices, the sum of the best marked gains bounds every
    base-only payout. Finite Decimal prices convert exactly to fractions.
    Bound each square root from below to round toward a safe upper bound.
    """
    prices = {token: Fraction(p) for token, p in prices.items()}
    total = Fraction(0)
    scale = 10**12
    for pool in pools:
        x, y = pool["r0"], pool["r1"]
        price_in, price_out = prices[pool["token0"]], prices[pool["token1"]]
        small, large = price_in * x, price_out * y
        if small > large:
            small, large = large, small
            price_in, x = price_out, y
        adjusted = small * Fraction(1000, 997)
        if large > adjusted:
            product = adjusted * large
            capacity_value = price_in * (MAX_RESERVE - x)
            # If the marginal output still pays for more input at the limit,
            # the pool's maximum gain is exactly its mark at that limit.
            if (adjusted + capacity_value)**2 <= product:
                total += large * capacity_value / (adjusted + capacity_value) - capacity_value
            else:
                scaled = product * scale**2
                root_floor = isqrt(scaled.numerator // scaled.denominator)
                total += adjusted + large - 2 * Fraction(root_floor, scale)
    return ceil(total)


@dataclass(frozen=True)
class Neighbor:
    token: str
    reserve: int
    other_reserve: int
    spot_root: Decimal  # sqrt(other reserve / own reserve)


def coordinate_minimum(token, neighbors, roots, fee_root):
    """Set one square-root price to minimise the dual with the others fixed.

    Each pool's net token flow increases with the price until capacity binds.
    For a square-root price s, s times that flow is linear between the
    no-trade thresholds and the two thresholds where a reserve fills.
    """
    largest_low, smallest_high = Decimal(0), Decimal("Infinity")
    bands = []
    for edge in neighbors:
        center = edge.spot_root * roots[edge.token]
        low, high = center * fee_root, center / fee_root
        largest_low, smallest_high = max(largest_low, low), min(smallest_high, high)
        bands.append((low, high, edge))

    if largest_low <= smallest_high:
        if largest_low < roots[token] < smallest_high:
            return roots[token]
        return (largest_low + smallest_high) / 2
    # Below the smallest high there can only be token inputs. Above the
    # largest low there can only be outputs. Keep the breakpoints in between.
    points = {smallest_high, largest_low}
    flows = []
    for low, high, edge in bands:
        capacity = MAX_RESERVE - edge.reserve
        other_paid = FEE * (MAX_RESERVE - edge.other_reserve)
        max_output = edge.reserve * other_paid / (edge.other_reserve + other_paid)
        sell_weight = edge.reserve / FEE
        full_in = low * sell_weight / (sell_weight + capacity)
        full_other = high * (1 + other_paid / edge.other_reserve)
        points.update(p for p in (full_in, low, high, full_other) if smallest_high < p < largest_low)
        flows.append((low, high, sell_weight, edge.reserve, capacity, max_output))

    def scaled_net(s):
        net = Decimal(0)
        for low, high, sell_weight, reserve, capacity, max_output in flows:
            if s < low:
                net += max(sell_weight * (s - low), -capacity * s)
            elif s > high:
                net += min(reserve * (s - high), max_output * s)
        return net

    points = sorted(points)
    left, right = 0, len(points) - 1
    while right - left > 1:
        mid = (left + right) // 2
        if scaled_net(points[mid]) < 0:
            left = mid
        else:
            right = mid
    a, b = points[left], points[right]
    net_a, net_b = scaled_net(a), scaled_net(b)
    if net_a == 0:
        return a
    return a - net_a * (b - a) / (net_b - net_a)


def evaluate(pools, roots, base, iterations):
    prices = {token: s * s for token, s in roots.items()}
    net = dict.fromkeys(roots, Decimal(0))
    trades = []
    for pool in pools:
        trade = best_trade(pool, prices)
        if trade is not None:
            trades.append(trade)
            net[trade.token_in] -= trade.amount_in
            net[trade.token_out] += trade.amount_out
    upper = sum(prices[token] * flow for token, flow in net.items())
    residual = sum(abs(prices[token] * flow) for token, flow in net.items() if token != base)
    return Solution(prices, trades, net, upper, residual, iterations)


def solve(pools, base, tolerance=Decimal("1e-8"), max_iterations=10000):
    """Cyclic coordinate descent. Tolerance is total non-base imbalance in base units."""
    with localcontext() as ctx:
        ctx.prec = PRECISION
        fee_root = FEE.sqrt()
        neighbors = defaultdict(list)
        for pool in pools:
            a, b = pool["token0"], pool["token1"]
            x, y = pool["r0"], pool["r1"]
            if a == b or min(x, y) <= 0:
                raise ValueError("each pool needs distinct tokens and positive reserves")
            if max(x, y) > MAX_RESERVE:
                raise ValueError("initial reserves exceed the PF-23 limit")
            ratio = (Decimal(y) / x).sqrt()
            neighbors[a].append(Neighbor(b, x, y, ratio))
            neighbors[b].append(Neighbor(a, y, x, 1 / ratio))

        # Start from reserve ratios along the deepest available direct edges.
        # This also handles connected graphs without a direct WETH pool per token.
        roots = {base: Decimal(1)}
        queue = deque([base])
        while queue:
            token = queue.popleft()
            for edge in sorted(neighbors[token], key=lambda edge: -edge.reserve):
                if edge.token not in roots:
                    roots[edge.token] = roots[token] / edge.spot_root
                    queue.append(edge.token)
        if len(roots) != len(neighbors):
            raise ValueError("all pools must be connected to the base token")
        tokens = sorted(token for token in roots if token != base)

        solution = evaluate(pools, roots, base, 0)
        for iteration in range(1, max_iterations + 1):
            if solution.residual <= tolerance:
                break
            for token in tokens:
                roots[token] = coordinate_minimum(token, neighbors[token], roots, fee_root)
            solution = evaluate(pools, roots, base, iteration)
        if solution.residual > tolerance:
            raise RuntimeError(f"price iteration limit reached, residual {solution.residual} base units")
        return solution
