"""Round a price solution and find a funding schedule in smallest token units."""

from collections import Counter, defaultdict, deque
from dataclasses import dataclass

from baselines import MAX_RESERVE, amount_out, min_input


class ReserveLimit(ValueError):
    """A proposed integer trade cannot fit in this pair."""


@dataclass(frozen=True)
class Swap:
    pool: str
    token_in: str
    token_out: str
    amount_in: int
    amount_out: int


def quote(pool, token_in, amount):
    """Each pool is used once, against its pinned reserves (PF-4, PF-23)."""
    if token_in == pool["token0"]:
        x, y, token_out = pool["r0"], pool["r1"], pool["token1"]
    elif token_in == pool["token1"]:
        x, y, token_out = pool["r1"], pool["r0"], pool["token0"]
    else:
        raise ValueError("input token is absent from pool")
    if amount < 0:
        raise ValueError("negative swap input")
    if x + amount > MAX_RESERVE:
        raise ReserveLimit(f'input exceeds reserve limit for {pool["address"]}')
    return Swap(pool["address"], token_in, token_out, amount, amount_out(amount, x, y))


def buy_at_least(pool, token_out, target, *, partial=False):
    if pool["token0"] == token_out:
        token_in, x, y = pool["token1"], pool["r1"], pool["r0"]
    else:
        token_in, x, y = pool["token0"], pool["r0"], pool["r1"]
    if partial:
        target = min(target, amount_out(MAX_RESERVE - x, x, y))
    amount = min_input([(x, y)], target)
    if amount is None:
        raise ReserveLimit(f'rounded output reaches the reserve in {pool["address"]}')
    return quote(pool, token_in, amount)


def round_trades(pools, solution, base, divisor=0):
    """Balance integer trades on a tree of active pools rooted at the base.

    Each non-tree trade fixes one independent size. Round its more valuable
    raw unit first. Then a single remaining pool can settle each leaf's balance.
    """
    by_address = {pool["address"]: pool for pool in pools}
    edges = defaultdict(list)
    for trade in sorted(solution.trades, key=lambda trade: trade.pool):
        edges[trade.token_in].append((trade.token_out, trade.pool))
        edges[trade.token_out].append((trade.token_in, trade.pool))
    parent = {base: None}
    queue = deque([base])
    while queue:
        token = queue.popleft()
        for other, address in edges[token]:
            if other not in parent:
                parent[other] = address
                queue.append(other)

    tree = set(parent.values())
    swaps = []
    net = Counter()

    def rounding(size):
        return int(size) // divisor if divisor else round(size)

    def add(swap):
        if swap.amount_out > 0:
            swaps.append(swap)
            net[swap.token_in] -= swap.amount_in
            net[swap.token_out] += swap.amount_out

    for trade in solution.trades:
        # A component with no active connection to the base cannot pay out base.
        if trade.token_in not in parent or trade.pool in tree:
            continue
        pool = by_address[trade.pool]
        if solution.prices[trade.token_out] > solution.prices[trade.token_in]:
            add(buy_at_least(pool, trade.token_out, rounding(trade.amount_out), partial=True))
        else:
            add(quote(pool, trade.token_in, rounding(trade.amount_in)))
    for token in reversed(parent):
        if token == base:
            continue
        pool = by_address[parent[token]]
        if net[token] > 0:
            reserve = pool["r0"] if token == pool["token0"] else pool["r1"]
            add(quote(pool, token, min(net[token], MAX_RESERVE - reserve)))
        elif net[token] < 0:
            add(buy_at_least(pool, token, -net[token]))
    if any(value < 0 for token, value in net.items() if token != base):
        raise ValueError("unfunded token after rounding")
    return swaps


def funding_order(swaps, base):
    """Produce one order, its sufficient starting inventory and its net flow.

    Spend available balances first. When blocked, front the missing base
    amount if possible. A remaining dependency cycle may need token inventory.
    This construction does not minimize the starting inventory.
    """
    pending = list(swaps)
    balance = Counter()
    upfront = Counter()
    ordered = []
    while pending:
        def priority(swap):
            short = max(0, swap.amount_in - balance[swap.token_in])
            return (bool(short), bool(short and swap.token_in != base), swap.pool)

        swap = min(pending, key=priority)
        pending.remove(swap)
        short = max(0, swap.amount_in - balance[swap.token_in])
        if short:
            upfront[swap.token_in] += short
            balance[swap.token_in] += short
        balance[swap.token_in] -= swap.amount_in
        balance[swap.token_out] += swap.amount_out
        ordered.append(swap)
    balance.subtract(upfront)
    return ordered, upfront, balance


def replay(pools, ordered, upfront):
    """Independently check the schedule with all working capital present at entry."""
    unused = {pool["address"]: pool for pool in pools}
    balance = Counter(upfront)
    for swap in ordered:
        if balance[swap.token_in] < swap.amount_in:
            raise ValueError(f"insufficient input for {swap.pool}")
        if quote(unused.pop(swap.pool), swap.token_in, swap.amount_in) != swap or not swap.amount_out:
            raise ValueError(f"integer quote mismatch for {swap.pool}")
        balance[swap.token_in] -= swap.amount_in
        balance[swap.token_out] += swap.amount_out
    balance.subtract(upfront)
    return balance


def integer_route(pools, solution, base):
    # A rounded non-tree target may ask a tree pool to deliver one unit
    # more than fits. Retry with whole units rounded down, then smaller sizes.
    # Once all non-tree sizes round to zero, every tree balance is zero too.
    divisor = 0
    while True:
        try:
            swaps = round_trades(pools, solution, base, divisor)
            break
        except ReserveLimit:
            divisor = max(1, 2 * divisor)
    ordered, upfront, expected = funding_order(swaps, base)
    net = replay(pools, ordered, upfront)
    if net != expected or any(value < 0 for token, value in net.items() if token != base):
        raise ArithmeticError("integer replay did not settle the planned balances")
    if net[base] < 0:
        return [], {}, Counter(), f"No trades selected because rounding loses {-net[base]} raw base units"
    note = None
    if divisor:
        note = (f"Rounded non-tree sizes down at 1/{divisor} scale to fit reserve capacity."
                if swaps else "No trades fit after rounding within reserve capacity.")
    return ordered, upfront, net, note
