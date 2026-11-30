"""Detect one simple, amount-matched cycle among a receipt's V2/V3-style swaps."""

import re
from collections import defaultdict
from dataclasses import dataclass


# The event definitions and contract sources are in PF-74 and PF-75.
V2_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
SWAP_TOPICS = {V2_TOPIC, V3_TOPIC}
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
INDEXED_ADDRESS = re.compile(r"0x0{24}[0-9a-fA-F]{40}")


@dataclass(frozen=True)
class Leg:
    pool: str
    token_in: str
    token_out: str
    amount_in: int
    amount_out: int


@dataclass(frozen=True)
class Cycle:
    legs: tuple[Leg, ...]

    @property
    def start_token(self):
        return self.legs[0].token_in

    @property
    def profit(self):
        return self.legs[-1].amount_out - self.legs[0].amount_in


def swap_logs(receipt):
    return [
        log for log in receipt["logs"]
        if log["topics"] and log["topics"][0].lower() in SWAP_TOPICS
    ]


def candidate_pools(receipt):
    """Read token metadata only where the receipt has enough swaps for a cycle."""
    if receipt["status"] not in (1, "0x1"):
        return set()
    logs = swap_logs(receipt)
    if len(logs) < 2:
        return set()
    return {log["address"].lower() for log in logs if ADDRESS.fullmatch(log["address"])}


def signed(word):
    return word - (1 << 256) if word >= 1 << 255 else word


def decode_leg(log, tokens):
    """Decode a pool's two directed amounts. Exclude nonstandard event shapes."""
    topics = log["topics"]
    if len(topics) != 3 or not all(INDEXED_ADDRESS.fullmatch(t) for t in topics[1:]):
        return None
    v2 = topics[0].lower() == V2_TOPIC
    data = log["data"]
    words = 4 if v2 else 5
    if len(data) != 2 + 64 * words or not re.fullmatch(r"0x[0-9a-fA-F]+", data):
        return None
    values = [int(data[i:i + 64], 16) for i in range(2, len(data), 64)]
    token0, token1 = tokens
    pool = log["address"].lower()

    if v2:
        in0, in1, out0, out1 = values
        if in0 and out1 and in1 == out0 == 0:
            return Leg(pool, token0, token1, in0, out1)
        if in1 and out0 and in0 == out1 == 0:
            return Leg(pool, token1, token0, in1, out0)
    else:
        amount0, amount1 = map(signed, values[:2])
        sqrt_price, liquidity, tick = values[2:]
        if (sqrt_price >= 1 << 160 or liquidity >= 1 << 128
                or not -(1 << 23) <= signed(tick) < 1 << 23):
            return None
        if amount0 > 0 > amount1:
            return Leg(pool, token0, token1, amount0, -amount1)
        if amount1 > 0 > amount0:
            return Leg(pool, token1, token0, amount1, -amount0)
    return None


def receipt_cycle(receipt, pairs):
    """Keep a simple losing cycle internally so its later unwind can be checked."""
    if receipt["status"] not in (1, "0x1"):
        return "failed", None
    logs = swap_logs(receipt)
    if len(logs) < 2:
        return "fewer_than_two_swaps", None

    legs = []
    for log in logs:
        pool = log["address"].lower()
        tokens = pairs.get(pool)
        if not tokens:
            return "unknown_pool", None
        leg = decode_leg(log, tokens)
        if leg is None or leg.token_in == leg.token_out:
            return "unsupported_swap", None
        legs.append(leg)

    outgoing = {leg.token_in: leg for leg in legs}
    output_tokens = {leg.token_out for leg in legs}
    if (len({leg.pool for leg in legs}) != len(legs)
            or len(outgoing) != len(legs) or outgoing.keys() != output_tokens):
        return "not_simple_cycle", None

    # One input and one output per token still allows two disconnected cycles.
    # Follow the token links; a callback can emit swaps in a different order.
    route = [legs[0]]
    while route[-1].token_out != route[0].token_in:
        route.append(outgoing[route[-1].token_out])
    if len(route) != len(legs):
        return "not_simple_cycle", None

    differences = [
        i for i, leg in enumerate(route)
        if route[i - 1].amount_out != leg.amount_in
    ]
    if len(differences) > 1:
        return "amount_mismatch", None
    if not differences:
        return "no_gain", None
    start = differences[0]
    cycle = Cycle(tuple(route[start:] + route[:start]))
    if cycle.profit < 0:
        return "no_gain", cycle
    return "arbitrage", cycle


def intervening_swap(receipts, pairs, opening, outer_senders):
    """Look for a third sender swapping on a route pool in the opening direction."""
    directions = {leg.pool: leg.token_in for leg in opening.legs}
    for tx in receipts:
        if tx["status"] not in (1, "0x1") or tx["from"].lower() in outer_senders:
            continue
        for log in swap_logs(tx):
            pool = log["address"].lower()
            if pool in directions:
                leg = decode_leg(log, pairs[pool])
                if leg and leg.token_in == directions[pool]:
                    return True
    return False


def take_matching_opening(index, closing, losses, receipts, pairs):
    """Pair the close with the latest qualifying opening, using that loss once."""
    route = tuple((leg.pool, leg.token_in) for leg in closing.legs)
    tx = receipts[index]
    candidates = losses.get(route, [])
    for position in reversed(range(len(candidates))):
        earlier, opening = candidates[position]
        previous = receipts[earlier]
        senders = {previous["from"].lower(), tx["from"].lower()}
        shared_target = (tx["to"] is not None and previous["to"] is not None
                         and tx["to"].lower() == previous["to"].lower())
        continued_amount = opening.legs[-1].amount_out == closing.legs[0].amount_in
        if len(senders) == 1 or (shared_target and continued_amount):
            if intervening_swap(receipts[earlier + 1:index], pairs, opening, senders):
                candidates.pop(position)
                return True
    return False


def classify_block(receipts, pairs):
    """Classify one block's complete receipts, in transaction-index order."""
    losses = defaultdict(list)
    results = []
    for index, receipt in enumerate(receipts):
        reason, cycle = receipt_cycle(receipt, pairs)
        if cycle is not None:
            if cycle.profit < 0:
                reverse = tuple((leg.pool, leg.token_out) for leg in reversed(cycle.legs))
                losses[reverse].append((index, cycle))
                cycle = None
            elif take_matching_opening(index, cycle, losses, receipts, pairs):
                reason, cycle = "sandwich_unwind", None
        results.append((reason, cycle))
    return results
