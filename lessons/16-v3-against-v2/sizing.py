"""Size both USDC -> WETH -> USDC routes in individual micro-USDC."""

from dataclasses import replace
from fractions import Fraction
from functools import lru_cache

from v3_math import FEE_DENOMINATOR, MAX_TICK, Q96, WindowExhausted, next_tick, quote, sqrt_at_tick


def v2_output(amount, reserve_in, reserve_out):
    return Fraction(997 * amount * reserve_out, 1000 * reserve_in + 997 * amount)


def round_trip(pool, reserve0, reserve1, v3_first, amount_usdc):
    """Return USDC out, or None if V2 would revert on a zero requested output."""
    if amount_usdc < 0:
        raise ValueError("USDC input must be nonnegative")
    if amount_usdc == 0:
        return 0  # No swap is submitted.
    v3_input = amount_usdc if v3_first else int(v2_output(amount_usdc, reserve0, reserve1))
    if v3_input == 0:
        return None  # V2 would have to send zero WETH on the first leg (PF-23).
    result = quote(pool, v3_first, v3_input)
    if result.amount_in_used != v3_input:
        raise ValueError("V3 reached its price limit before the full round trip")
    if v3_first:
        usdc_out = int(v2_output(result.amount_out, reserve1, reserve0))
        return usdc_out if usdc_out > 0 else None
    return result.amount_out


def marginal_rate(pool, reserve0, reserve1, v3_first):
    """Fee-adjusted USDC per USDC at the first V3 price that can trade."""
    # With a positive fee the spendable part of one raw unit rounds to zero.
    # This locates the first liquid price without moving it (PF-57, PF-58).
    # A zero-fee pool needs a positive fee only for this price probe.
    probe_pool = pool if pool.fee else replace(pool, fee=1)
    probe = quote(probe_pool, v3_first, 1)
    if not probe.amount_in_used:
        raise ValueError("no V3 liquidity before the price limit")
    price_ratio = Fraction(probe.sqrt_price_x96**2 * reserve0, Q96**2 * reserve1)
    fee = Fraction(FEE_DENOMINATOR - pool.fee, FEE_DENOMINATOR)
    return (price_ratio if v3_first else 1 / price_ratio) * fee * Fraction(997, 1000)


def smooth_v3(pool, zero_for_one, amount):
    """Bound output with fractional swaps inside the saved tick ranges.

    If the next word is missing or the next boundary reaches a protocol
    extreme, value the remaining input at the last marginal price.
    """
    def oriented_price(sqrt_x96):
        # sqrt(output / input) decreases in the swap direction on both routes.
        return Fraction(sqrt_x96, Q96) if zero_for_one else Fraction(Q96, sqrt_x96)

    remaining = amount * Fraction(FEE_DENOMINATOR - pool.fee, FEE_DENOMINATOR)
    price = oriented_price(pool.sqrt_price_x96)
    tick, liquidity, out = pool.tick, pool.liquidity, 0
    while remaining:
        try:
            boundary, initialized = next_tick(pool, tick, zero_for_one)
        except WindowExhausted:
            # Even unlimited liquidity beyond this word could only hold the
            # current marginal price. Exact quotes still require every word.
            return out + remaining * price**2
        if abs(boundary) >= MAX_TICK:
            return out + remaining * price**2
        target = oriented_price(sqrt_at_tick(boundary))
        needed = liquidity * (1 / target - 1 / price)
        if remaining < needed:
            return out + remaining * liquidity * price / (liquidity / price + remaining)
        remaining -= needed
        out += liquidity * (price - target)
        if initialized:
            change = pool.liquidity_net[boundary]
            liquidity += -change if zero_for_one else change
        price = target
        tick = boundary - 1 if zero_for_one else boundary
    return out


def first_true(low, high, predicate):
    """First integer satisfying a false-then-true predicate on this interval."""
    while low < high:
        mid = (low + high) // 2
        if predicate(mid):
            high = mid
        else:
            low = mid + 1
    return low


def best_size(pool, reserve0, reserve1, v3_first):
    """Return a globally maximizing (input, gross gain), in micro-USDC."""
    size, gain = 0, 0

    def check(amount):
        nonlocal size, gain
        out = round_trip(pool, reserve0, reserve1, v3_first, amount)
        if out is None:
            return
        actual = out - amount
        if actual > gain:
            size, gain = amount, actual

    @lru_cache(maxsize=256)
    def upper_gain(amount):
        if v3_first:
            middle = smooth_v3(pool, True, amount)
            return v2_output(middle, reserve1, reserve0) - amount
        middle = v2_output(amount, reserve0, reserve1)
        return smooth_v3(pool, False, middle) - amount

    # Swap prices move against the trader. The fee-adjusted spot product
    # bounds every positive size, even if a later tick has greater liquidity.
    if marginal_rate(pool, reserve0, reserve1, v3_first) > 1:
        high = 1
        while upper_gain(high) > 0:
            high *= 2
        # The upper bound is concave. Its peak on the integer inputs
        # bounds even an integer curve with local dips from rounding.
        peak = first_true(0, high, lambda n: upper_gain(n + 1) <= upper_gain(n))
        ceiling = int(upper_gain(peak))
        if ceiling > 0:
            check(peak)
        if gain < ceiling:
            # Only this contiguous interval can improve on the current gain
            # by a whole micro-USDC. Evaluate the actual contracts throughout.
            threshold = gain + 1
            low = first_true(0, peak, lambda n: upper_gain(n) >= threshold)
            past = first_true(peak, high, lambda n: upper_gain(n) < threshold)
            for amount in range(low, past):
                check(amount)
                if gain == ceiling:
                    break

    for neighbor in (size - 1, size + 1):
        if neighbor >= 0:
            check(neighbor)
    return size, gain
