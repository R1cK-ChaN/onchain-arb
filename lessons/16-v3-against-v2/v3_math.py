"""An exact-input V3 swap on one pool's pinned state."""

from dataclasses import dataclass
from functools import lru_cache

Q96 = 1 << 96
FEE_DENOMINATOR = 1_000_000
MAX_UINT256 = (1 << 256) - 1
MAX_TICK = 887272

# TickMath.getSqrtRatioAtTick in Uniswap/v3-core v1.0.0. Factor i represents
# sqrt(1.0001 ** -(2 ** i)) in Q128.128, with core's exact constants.
TICK_FACTORS = (
    0xfffcb933bd6fad37aa2d162d1a594001,
    0xfff97272373d413259a46990580e213a,
    0xfff2e50f5f656932ef12357cf3c7fdcc,
    0xffe5caca7e10e4e61c3624eaa0941cd0,
    0xffcb9843d60f6159c9db58835c926644,
    0xff973b41fa98c081472e6896dfb254c0,
    0xff2ea16466c96a3843ec78b326b52861,
    0xfe5dee046a99a2a811c461f1969c3053,
    0xfcbe86c7900a88aedcffc83b479aa3a4,
    0xf987a7253ac413176f2b074cf7815e54,
    0xf3392b0822b70005940c7a398e4b70f3,
    0xe7159475a2c29b7443b29c7fa6e889d9,
    0xd097f3bdfd2022b8845ad8f792aa5825,
    0xa9f746462d870fdf8a65dc1f90e061e5,
    0x70d869a156d2a1b890bb3df62baf32f7,
    0x31be135f97d08fd981231505542fcfa6,
    0x9aa508b5b7a84e1c677de54f3e99bc9,
    0x5d6af8dedb81196699c329225ee604,
    0x2216e584f5fa1ea926041bedfe98,
    0x48a170391f7dc42444e8fa2,
)


@dataclass(frozen=True)
class Pool:
    sqrt_price_x96: int
    tick: int
    liquidity: int
    tick_spacing: int
    fee: int
    bitmap: dict[int, int]  # Word index -> 256 initialization flags, including zero words.
    liquidity_net: dict[int, int]  # Tick index -> signed change moving to the right.


@dataclass(frozen=True)
class Quote:
    amount_out: int
    sqrt_price_x96: int
    crossings: int
    liquidity: int
    amount_in_used: int
    tick: int


@dataclass(frozen=True)
class SwapStep:
    boundary: int
    spent: int
    crossed: bool
    liquidity_change: int


class WindowExhausted(ValueError):
    """The requested swap needs a bitmap word outside the snapshot."""


def ceil_div(numerator, denominator):
    return (numerator + denominator - 1) // denominator


@lru_cache(maxsize=2048)
def sqrt_at_tick(tick):
    absolute = abs(tick)
    if absolute > MAX_TICK:
        raise ValueError(f"tick out of range: {tick}")
    ratio = 1 << 128
    for bit, factor in enumerate(TICK_FACTORS):
        if absolute & (1 << bit):
            ratio = (ratio * factor) >> 128
    if tick > 0:
        ratio = MAX_UINT256 // ratio
    return ceil_div(ratio, 1 << 32)


def next_tick(pool, tick, zero_for_one):
    """Return the next initialized tick or the edge of one bitmap word."""
    compressed = tick // pool.tick_spacing  # Floor even for negative ticks.
    if not zero_for_one:
        compressed += 1
    word, bit = divmod(compressed, 256)
    if word not in pool.bitmap:
        raise WindowExhausted(f"bitmap word {word} was not read")
    flags = pool.bitmap[word]
    if zero_for_one:
        candidates = flags & ((1 << (bit + 1)) - 1)
        position = candidates.bit_length() - 1 if candidates else 0
    else:
        candidates = flags & ~((1 << bit) - 1)
        lowest = candidates & -candidates
        position = lowest.bit_length() - 1 if candidates else 255
    return (256 * word + position) * pool.tick_spacing, bool(candidates)


def amount0_delta(lower, upper, liquidity, round_up):
    numerator = (liquidity << 96) * (upper - lower)
    denominator = lower * upper
    # Successive floors (or ceilings) by positive integers equal one
    # floor (or ceiling) by their product.
    return ceil_div(numerator, denominator) if round_up else numerator // denominator


def amount1_delta(lower, upper, liquidity, round_up):
    numerator = liquidity * (upper - lower)
    return ceil_div(numerator, Q96) if round_up else numerator // Q96


def price_after_input(price, liquidity, net_input, zero_for_one):
    if not zero_for_one:
        return price + (net_input << 96) // liquidity
    scaled_liquidity = liquidity << 96
    denominator = scaled_liquidity + net_input * price
    if denominator <= MAX_UINT256:
        return ceil_div(scaled_liquidity * price, denominator)
    # SqrtPriceMath uses an alternate denominator when uint256 would overflow.
    return ceil_div(scaled_liquidity, scaled_liquidity // price + net_input)


def swap_step(price, target, liquidity, remaining, fee):
    """Return (next sqrt price, gross input spent, output) for one step."""
    zero_for_one = price >= target
    if zero_for_one:
        needed = amount0_delta(target, price, liquidity, True)
    else:
        needed = amount1_delta(price, target, liquidity, True)

    net_available = remaining * (FEE_DENOMINATOR - fee) // FEE_DENOMINATOR
    if net_available >= needed:
        end = target
        spent = needed + ceil_div(needed * fee, FEE_DENOMINATOR - fee)
    else:
        end = price_after_input(price, liquidity, net_available, zero_for_one)
        # At an interior price core takes the leftover input as the fee.
        spent = remaining
    if zero_for_one:
        out = amount1_delta(end, price, liquidity, False)
    else:
        out = amount0_delta(price, end, liquidity, False)
    return end, spent, out


def tick_at_price_in_step(price, tick, boundary):
    """Find the greatest tick whose square root price does not exceed the swap price."""
    lower, upper = sorted((tick, boundary))
    while lower < upper:
        middle = (lower + upper + 1) // 2
        if sqrt_at_tick(middle) <= price:
            lower = middle
        else:
            upper = middle - 1
    return lower


def quote(pool, zero_for_one, amount_in, *, steps=None):
    """Walk one exact-input swap, using the Quoter's default price limit."""
    if not 0 <= amount_in < (1 << 255):
        raise ValueError("exact input must fit a nonnegative int256")
    limit = sqrt_at_tick(-MAX_TICK) + 1 if zero_for_one else sqrt_at_tick(MAX_TICK) - 1
    price, tick, liquidity = pool.sqrt_price_x96, pool.tick, pool.liquidity
    if amount_in and (price <= limit if zero_for_one else price >= limit):
        raise ValueError("default price limit must be strictly beyond the starting price")
    remaining, total_out, crossings = amount_in, 0, 0
    while remaining and price != limit:
        boundary, initialized = next_tick(pool, tick, zero_for_one)
        boundary = min(MAX_TICK, max(-MAX_TICK, boundary))
        boundary_price = sqrt_at_tick(boundary)
        target = max(limit, boundary_price) if zero_for_one else min(limit, boundary_price)
        step_start = price
        step_liquidity = liquidity
        price, spent, out = swap_step(price, target, liquidity, remaining, pool.fee)
        remaining -= spent
        total_out += out
        if price == boundary_price:
            if initialized:
                change = pool.liquidity_net[boundary]
                liquidity += -change if zero_for_one else change
                crossings += 1
            tick = boundary - 1 if zero_for_one else boundary
        elif price != step_start:
            tick = tick_at_price_in_step(price, tick, boundary)
        if steps is not None:
            steps.append(SwapStep(boundary, spent, initialized and price == boundary_price,
                                  liquidity - step_liquidity))
    return Quote(total_out, price, crossings, liquidity, amount_in - remaining, tick)
