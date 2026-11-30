"""Uniswap V3 swap steps. Adapted from lesson 16, with exact-output and limits."""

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
    steps: tuple  # (start tick, active liquidity, gross input, output) for paid steps.


class WindowExhausted(ValueError):
    """The requested swap needs a bitmap word outside the snapshot."""

    def __init__(self, word):
        super().__init__(f"bitmap word {word} was not read")
        self.word = word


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
        raise WindowExhausted(word)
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
    """Return next sqrt price, gross input and output. Negative remaining fixes output."""
    zero_for_one = price >= target
    input_delta = amount0_delta if zero_for_one else amount1_delta
    output_delta = amount1_delta if zero_for_one else amount0_delta
    lower, upper = sorted((price, target))
    if remaining >= 0:
        available = remaining * (FEE_DENOMINATOR - fee) // FEE_DENOMINATOR
        needed = input_delta(lower, upper, liquidity, True)
        end = target if available >= needed else price_after_input(
            price, liquidity, available, zero_for_one
        )
    else:
        wanted = -remaining
        if wanted >= output_delta(lower, upper, liquidity, False):
            end = target
        elif zero_for_one:
            end = price - ceil_div(wanted * Q96, liquidity)
        else:
            scaled = liquidity << 96
            end = ceil_div(scaled * price, scaled - wanted * price)

    lower, upper = sorted((price, end))
    net_input = input_delta(lower, upper, liquidity, True)
    out = output_delta(lower, upper, liquidity, False)
    if remaining < 0:
        out = min(out, -remaining)
    if remaining >= 0 and end != target:
        spent = remaining
    else:
        spent = net_input + ceil_div(net_input * fee, FEE_DENOMINATOR - fee)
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


def quote(pool, zero_for_one, amount_specified, limit=None):
    """Walk to the specified amount or price limit, whichever comes first."""
    if not -(1 << 255) <= amount_specified < (1 << 255) or not amount_specified:
        raise ValueError("swap amount must be a nonzero int256")
    minimum, maximum = sqrt_at_tick(-MAX_TICK), sqrt_at_tick(MAX_TICK)
    if limit is None:
        limit = minimum + 1 if zero_for_one else maximum - 1
    price, tick, liquidity = pool.sqrt_price_x96, pool.tick, pool.liquidity
    if not minimum < limit < maximum or (price <= limit if zero_for_one else price >= limit):
        raise ValueError("invalid price limit for this starting price")
    remaining, total_in, total_out, crossings = amount_specified, 0, 0, 0
    steps = []
    while remaining and price != limit:
        boundary, initialized = next_tick(pool, tick, zero_for_one)
        boundary = min(MAX_TICK, max(-MAX_TICK, boundary))
        boundary_price = sqrt_at_tick(boundary)
        target = max(limit, boundary_price) if zero_for_one else min(limit, boundary_price)
        step_start = price
        price, spent, out = swap_step(price, target, liquidity, remaining, pool.fee)
        remaining += -spent if amount_specified > 0 else out
        total_in += spent
        total_out += out
        if spent or out:
            steps.append((tick, liquidity, spent, out))
        if price == boundary_price:
            if initialized:
                change = pool.liquidity_net[boundary]
                liquidity += -change if zero_for_one else change
                if not 0 <= liquidity < 1 << 128:
                    raise ValueError("tick crossing produced invalid active liquidity")
                crossings += 1
            tick = boundary - 1 if zero_for_one else boundary
        elif price != step_start:
            tick = tick_at_price_in_step(price, tick, boundary)
    return Quote(total_out, price, crossings, liquidity, total_in, tick, tuple(steps))
