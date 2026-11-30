"""Identify simple cycles and screen for same-block unwinds in Base swap logs."""

from collections import defaultdict
from dataclasses import dataclass

from pools import Leg, V4_SWAP, decode_swap, swap_emitters, swap_logs, v4_deltas, v4_legs


@dataclass(frozen=True)
class Cycle:
    legs: tuple[Leg, ...]

    @property
    def start_token(self):
        return self.legs[0].token_in

    @property
    def profit(self):
        return self.legs[-1].amount_out - self.legs[0].amount_in


def candidate_pools(receipt):
    """Look up pool metadata only for receipts with enough swaps to close a loop."""
    if receipt["status"] not in (1, "0x1"):
        return set()
    swaps = list(swap_logs(receipt["logs"]))
    return swap_emitters(swaps) if len(swaps) >= 2 else set()


def simple_cycle(legs):
    """Find the single surplus or loss, allowing callbacks to reorder the events."""
    outgoing = {leg.token_in: leg for leg in legs}
    output_tokens = {leg.token_out for leg in legs}
    if (len({leg.pool for leg in legs}) != len(legs)
            or len(outgoing) != len(legs) or outgoing.keys() != output_tokens):
        return "not_simple_cycle", None

    route = [legs[0]]
    while route[-1].token_out != route[0].token_in:
        route.append(outgoing[route[-1].token_out])
    if len(route) != len(legs):
        return "not_simple_cycle", None  # Two disconnected cycles.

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
    return ("arbitrage" if cycle.profit > 0 else "no_gain"), cycle


def receipt_cycle(receipt, pools):
    if receipt["status"] not in (1, "0x1"):
        return "failed", None
    swaps = list(swap_logs(receipt["logs"]))
    if len(swaps) < 2:
        return "fewer_than_two_swaps", None
    manager_swaps = [log for log in swaps if log["topics"][0].lower() == V4_SWAP]
    if manager_swaps:
        if len(manager_swaps) != 1 or len(swaps) != 2:
            return "unresolved_v4", None
        manager = manager_swaps[0]
        other = swaps[1] if swaps[0] is manager else swaps[0]
        if other["address"].lower() not in pools:
            return "unknown_pool", None
        legs = v4_legs(receipt["logs"], manager, other, pools, receipt["to"])
        return simple_cycle(legs) if legs else ("unresolved_v4", None)

    legs = []
    for log in swaps:
        pool = pools.get(log["address"].lower())
        if pool is None:
            return "unknown_pool", None
        leg = decode_swap(log, pool)
        if leg is None or leg.token_in == leg.token_out:
            return "unsupported_swap", None
        legs.append(leg)
    return simple_cycle(legs)


def intervening_swap(receipts, pools, opening, outer_senders):
    """Find another sender swapping on an opening pool in the opening direction."""
    opening_legs = {leg.pool: leg for leg in opening.legs}
    for tx in receipts:
        if tx["status"] not in (1, "0x1") or tx["from"].lower() in outer_senders:
            continue
        for log in swap_logs(tx["logs"]):
            if log["topics"][0].lower() == V4_SWAP:
                deltas = v4_deltas(log)
                if deltas:
                    leg = opening_legs.get(log["topics"][1].lower())
                    # The opening identified this PoolId's two sorted currencies.
                    if leg and (deltas[0] < 0) == (leg.token_in < leg.token_out):
                        return True
            else:
                pool = log["address"].lower()
                if pool in opening_legs:
                    leg = decode_swap(log, pools[pool], net_v2=True)
                    if leg and leg.token_in == opening_legs[pool].token_in:
                        return True
    return False


def take_matching_opening(index, closing, losses, receipts, pools):
    """Pair a close with the latest qualifying opening, using that loss once."""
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
            if intervening_swap(receipts[earlier + 1:index], pools, opening, senders):
                candidates.pop(position)
                return True
    return False


def classify_block(receipts, pools):
    """Classify every receipt once, in the complete block's transaction order."""
    losses = defaultdict(list)
    results = []
    for index, receipt in enumerate(receipts):
        reason, cycle = receipt_cycle(receipt, pools)
        if cycle is not None:
            if cycle.profit < 0:
                reverse = tuple((leg.pool, leg.token_out) for leg in reversed(cycle.legs))
                losses[reverse].append((index, cycle))
                cycle = None
            elif take_matching_opening(index, cycle, losses, receipts, pools):
                reason, cycle = "sandwich_unwind", None
        results.append((reason, cycle))
    return results
