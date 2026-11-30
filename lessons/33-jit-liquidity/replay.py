"""Replay one historical V3 swap with and without the selected mint."""

from collections import defaultdict
from dataclasses import replace

from v3_math import MAX_TICK, Pool, WindowExhausted, quote


def calldata(selector, arg=None):
    if arg is None:
        return "0x" + selector
    return "0x" + selector + f"{arg % (1 << 256):064x}"


def read_words(rpc, block, pool, calls):
    replies = rpc.multicall(block, [(pool, data) for data, _ in calls])
    if len(replies) != len(calls):
        raise ValueError(f"incomplete pool reads at block {block}")
    rows = []
    for reply, (data, size) in zip(replies, calls):
        if not reply or not reply.startswith("0x") or len(reply) != 2 + 64 * size:
            raise ValueError(f"missing or malformed {data[:10]} result at block {block}")
        rows.append([int(reply[i:i+64], 16) for i in range(2, len(reply), 64)])
    return rows


def signed(value):
    return value - (1 << 256) if value >= 1 << 255 else value


def starting_pool(rpc, prefix, swap):
    # A pool initialized in this block starts with empty ticks and zero liquidity.
    initialized_here = any(e.kind == "Initialize" for e in prefix)
    state_block = swap.block if initialized_here else swap.block - 1
    calls = [(calldata("d0c93a7c"), 1), (calldata("ddca3f43"), 1)]  # spacing, fee
    if not initialized_here:
        calls += [(calldata("3850c7bd"), 7), (calldata("1a686502"), 1)]  # slot0, liquidity
    rows = read_words(rpc, state_block, swap.pool, calls)
    spacing, fee = rows[0][0], rows[1][0]
    if not 0 < spacing < 1 << 23 or not 0 <= fee < 1_000_000:
        raise ValueError("invalid pool spacing or fee")
    if initialized_here:
        price = tick = liquidity = 0
    else:
        price, tick, liquidity = rows[2][0], signed(rows[2][1]), rows[3][0]
    for event in prefix:
        if event.kind == "Initialize":
            price, tick, liquidity = event.sqrt_price, event.tick, 0
        elif event.kind == "Swap":
            price, tick, liquidity = event.sqrt_price, event.tick, event.liquidity
        elif event.kind in ("Mint", "Burn") and event.lower <= tick < event.upper:
            liquidity += event.liquidity if event.kind == "Mint" else -event.liquidity
    if price <= 0 or not 0 <= liquidity < 1 << 128:
        raise ValueError("invalid pre-swap price or active liquidity")
    return Pool(price, tick, liquidity, spacing, fee, {}, {}), initialized_here


def changes(prefix):
    """Gross and signed net liquidity changes at both range boundaries (PF-58)."""
    result = defaultdict(lambda: [0, 0])
    for e in prefix:
        if e.kind in ("Mint", "Burn"):
            delta = e.liquidity if e.kind == "Mint" else -e.liquidity
            for tick, net in ((e.lower, delta), (e.upper, -delta)):
                result[tick][0] += delta
                result[tick][1] += net
    return result


class TickWindow:
    """Share each pinned bitmap/ticks batch across observed and alternate quotes."""

    def __init__(self, rpc, swap, start, prefix, mint, zero_for_one, initialized_here,
                 alternate_start):
        self.rpc = rpc
        self.swap = swap
        self.left = zero_for_one
        self.empty = initialized_here
        self.observed = start
        self.without = None
        self.frontier = start.tick
        self.versions = [(start, changes(prefix))]
        if mint is None:
            return
        supplied = mint.liquidity if mint.lower <= start.tick < mint.upper else 0
        if alternate_start is None:
            alternate_start = start.sqrt_price_x96, start.tick, start.liquidity - supplied
        price, tick, liquidity = alternate_start
        self.without = replace(start, sqrt_price_x96=price, tick=tick, liquidity=liquidity,
                               bitmap={}, liquidity_net={})
        self.frontier = max(tick, start.tick) if zero_for_one else min(tick, start.tick)
        self.versions.append((self.without, changes(e for e in prefix if e.index != mint.index)))
        if not 0 <= self.without.liquidity < 1 << 128:
            raise ValueError("invalid active liquidity without mint")

    def load(self, word):
        spacing = self.observed.tick_spacing
        minimum, maximum = (-MAX_TICK) // spacing // 256, MAX_TICK // spacing // 256
        if self.left is False and word == maximum + 1:
            # The exclusive rightward search can start just past the last usable tick.
            for state, _ in self.versions:
                state.bitmap[word] = 0
            return
        if not minimum <= word <= maximum:
            raise ValueError(f"bitmap word {word} lies outside the pool tick domain")
        # Most swaps fit in one word. Batch adjacent words on a longer walk.
        size = 1 if len(self.observed.bitmap) < 8 else 8
        step = -1 if self.left else 1
        words = [word + step * n for n in range(size)]
        words = [w for w in words if minimum <= w <= maximum and w not in self.observed.bitmap]
        if not self.empty:
            replies = read_words(self.rpc, self.swap.block - 1, self.swap.pool,
                                 [(calldata("5339c296", w), 1) for w in words])
            parents = [r[0] for r in replies]
        else:
            parents = [0] * len(words)
        for w, parent in zip(words, parents):
            self.load_ticks(w, parent)

    def load_ticks(self, word, parent):
        spacing = self.observed.tick_spacing
        ticks = [(word * 256 + bit) * spacing for bit in range(256) if parent & (1 << bit)]
        # The swap walks in one direction. Opposite-side bits cannot be crossed.
        ticks = [t for t in ticks if (t <= self.frontier) == self.left]
        rows = read_words(self.rpc, self.swap.block - 1, self.swap.pool,
                          [(calldata("f30dba93", t), 8) for t in ticks]) if ticks else []
        old = {}
        for tick, row in zip(ticks, rows):
            if not row[0] or row[7] != 1:
                raise ValueError(f"tick {tick} disagrees with its pinned bitmap")
            old[tick] = (row[0], signed(row[1]))
        for state, deltas in self.versions:
            bitmap = parent
            state.liquidity_net.update({t: net for t, (_, net) in old.items()})
            for tick, (delta_gross, delta_net) in deltas.items():
                target_word, bit = divmod(tick // spacing, 256)
                if target_word != word or (tick <= self.frontier) != self.left:
                    continue
                gross, net = old.get(tick, (0, 0))
                gross += delta_gross
                net += delta_net
                if gross < 0 or abs(net) > gross:
                    raise ValueError(f"invalid reconstructed liquidity at tick {tick}")
                if gross:
                    bitmap |= 1 << bit
                    state.liquidity_net[tick] = net
                else:
                    bitmap &= ~(1 << bit)
                    state.liquidity_net.pop(tick, None)
            state.bitmap[word] = bitmap

    def quote(self, state, amount, limit):
        while True:
            try:
                return quote(state, self.left, amount, limit)
            except WindowExhausted as missing:
                self.load(missing.word)


def swap_direction(swap):
    if swap.amount0 or swap.amount1:
        return swap.amount0 > 0 or swap.amount1 < 0
    return None


def remaining_mint(prefix, mint):
    """Track the opening deposit of a completed cycle that started with zero liquidity."""
    remaining = mint.liquidity
    topped_up = False
    for event in prefix:
        if event.index <= mint.index or event.position != mint.position or not event.liquidity:
            continue
        if event.kind == "Mint":
            topped_up = True
        elif event.kind == "Burn":
            if topped_up:
                raise ValueError("burn after another deposit makes the remaining minted share ambiguous")
            remaining -= event.liquidity
            if remaining < 0:
                raise ValueError("burn exceeds the opening deposit")
    return remaining


def compare_swap(rpc, events, mint, swap, *, amount_specified=None, price_limit=None,
                 alternate_start=None, zero_for_one=None):
    """Compare a single pool call from its observed pre-swap price.

    A trace fixes the amount convention and limit. Without one, try both filled
    amount conventions at the default extreme. Only compare a model if its
    amounts, final price, tick and liquidity reproduce the actual event.
    """
    direction = swap_direction(swap)
    left = direction if zero_for_one is None else zero_for_one
    spent, received = (swap.amount0, -swap.amount1) if left else (swap.amount1, -swap.amount0)
    traced = amount_specified is not None and price_limit is not None
    result = dict(observed_input=spent, observed_output=received,
                  input_token=None if left is None else int(not left),
                  mode_source="pool call" if traced else "receipt benchmarks",
                  comparisons=[], steps=[], start_share=None)
    try:
        if left is None:
            raise ValueError("zero-amount swap needs the pool call direction and specified amount")
        if (direction is not None and direction != left) or spent < 0 or received < 0:
            raise ValueError("swap deltas disagree with the pool call direction")
        if (amount_specified is None) != (price_limit is None):
            raise ValueError("incomplete pool call parameters")
        prefix = sorted((e for e in events if e.pool == swap.pool and e.block == swap.block
                         and e.index < swap.index), key=lambda e: e.index)
        if mint not in prefix:
            raise ValueError("selected mint is absent from the pool prefix")
        remaining = remaining_mint(prefix, mint)
        start, empty = starting_pool(rpc, prefix, swap)
        supplied = remaining if mint.lower <= start.tick < mint.upper else 0
        if supplied > start.liquidity:
            raise ValueError("minted share exceeds active liquidity")
        # Removing only the opening mint leaves its partial burn unfunded.
        removable = mint if remaining == mint.liquidity else None
        window = TickWindow(rpc, swap, start, prefix, removable, left, empty, alternate_start)
        result["start_share"] = [supplied, start.liquidity]
        result["start_tick"] = start.tick
        result["start_sqrt_price"] = start.sqrt_price_x96
        if window.without is not None:
            result["no_jit_start_sqrt_price"] = window.without.sqrt_price_x96
            result["no_jit_start_tick"] = window.without.tick
            result["no_jit_start_liquidity"] = window.without.liquidity
        amounts = [amount_specified] if traced else [spent] + ([-received] if received else [])
        for amount in amounts:
            mode = "exact input" if amount > 0 else "exact output"
            case = dict(mode=mode, amount_specified=amount, price_limit=price_limit)
            result["comparisons"].append(case)
            try:
                actual = window.quote(window.observed, amount, price_limit)
                if ((actual.amount_in_used, actual.amount_out, actual.sqrt_price_x96,
                     actual.tick, actual.liquidity) !=
                    (spent, received, swap.sqrt_price, swap.tick, swap.liquidity)):
                    raise ValueError("with-mint replay differs from the Swap event")
                case["verified"] = True
                result["steps"] = [
                    dict(start_tick=tick, share=[remaining if mint.lower <= tick < mint.upper else 0,
                                                 liquidity], gross_input=step_in, output=step_out)
                    for tick, liquidity, step_in, step_out in actual.steps
                ]
                if window.without is None:
                    case["reason"] = "intervening burn requires the removed mint"
                    continue
                alt = window.quote(window.without, amount, price_limit)
                case.update(no_jit_input=alt.amount_in_used, no_jit_output=alt.amount_out,
                            no_jit_sqrt_price=alt.sqrt_price_x96, no_jit_tick=alt.tick,
                            no_jit_liquidity=alt.liquidity,
                            no_jit_full_fill=(alt.amount_in_used == amount if amount > 0
                                              else alt.amount_out == -amount),
                            input_saved=alt.amount_in_used - spent if received == alt.amount_out else None,
                            extra_output=received - alt.amount_out if spent == alt.amount_in_used else None)
            except (ValueError, OSError, RuntimeError) as error:
                case["reason"] = str(error)
    except (ValueError, OSError, RuntimeError) as error:
        result["reason"] = str(error)
    return result


def compare_episode(rpc, events, mint, swaps, arguments):
    """Carry the alternate state through verified calls with matching fills.

    After the path breaks, compare each later call from its observed pre-swap price.
    """
    targets = {s.index for s in swaps}
    if not targets:
        return {}
    last = max(targets)
    sequence = sorted((e for e in events if e.pool == mint.pool and e.block == mint.block
                       and mint.index < e.index <= last), key=lambda e: e.index)
    results = {}
    alternate = None
    path_error = None
    for e in sequence:
        if e.kind in ("Mint", "Burn") and alternate is not None:
            price, tick, active = alternate
            if e.lower <= tick < e.upper:
                active += e.liquidity if e.kind == "Mint" else -e.liquidity
            alternate = price, tick, active
        if e.kind != "Swap":
            continue
        args = arguments.get(e.index)
        direction = swap_direction(e)
        if args and direction is not None and args[0] != direction:
            path_error = f"pool call direction disagrees with swap at log {e.index}"
            args = None
        kwargs = dict(zero_for_one=args[0], amount_specified=args[1], price_limit=args[2]) if args else {}
        carried = None if path_error else alternate
        row = compare_swap(rpc, events, mint, e, alternate_start=carried, **kwargs)
        case = row["comparisons"][0] if args and row["comparisons"] else {}
        if carried is not None and args and "no_jit_input" not in case:
            path_error = f"alternate path at log {e.index}: " + (
                case.get("reason") or row.get("reason") or "unavailable"
            )
            row = compare_swap(rpc, events, mint, e, **kwargs)
        row["baseline"] = "observed pre-swap price" if path_error else "without mint from episode start"
        row["path_reason"] = path_error
        if e.index in targets:
            results[e.index] = row
        if path_error:
            continue
        if not args or "no_jit_input" not in case:
            path_error = f"missing verified call or alternate state at log {e.index}"
        else:
            # A changed fill can alter router control flow or trigger a revert.
            old_fill = row["observed_input"] if args[1] > 0 else row["observed_output"]
            new_fill = case["no_jit_input"] if args[1] > 0 else case["no_jit_output"]
            if new_fill != old_fill:
                path_error = f"alternate filled amount changed at log {e.index}"
            else:
                alternate = case["no_jit_sqrt_price"], case["no_jit_tick"], case["no_jit_liquidity"]
    return results
