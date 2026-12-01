"""Apply lesson 21's atomic-cycle and sandwich rules to one watched pool pair."""

from collections import defaultdict
from dataclasses import dataclass
import re


# PF-74 and PF-75. Check the signatures of the whole receipt, including
# swaps on venues outside the two watched pools.
V2_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
INDEXED_ADDRESS = re.compile(r"0x0{24}[0-9a-fA-F]{40}")
V2_DATA = re.compile(r"0x[0-9a-fA-F]{256}")


def signature(log):
    return log["topics"][0].lower() if log["topics"] else None


def receipt_hashes(logs, closing_hashes, pools):
    """Select closes and all possible witnesses to a same-block sandwich unwind."""
    needed = {h.lower() for h in closing_hashes}
    by_block = defaultdict(dict)
    pools = set(pools)
    for log in logs:
        pool = log["address"].lower()
        if pool not in pools or signature(log) != V2_TOPIC:
            continue
        block = int(log["blockNumber"], 16)
        key = (int(log["transactionIndex"], 16), log["transactionHash"].lower())
        by_block[block].setdefault(key, set()).add(pool)

    for swaps in by_block.values():
        both = [key for key, seen in swaps.items() if seen == pools]
        closes = [index for index, tx in both if tx in needed]
        if closes:
            first, last = min(index for index, _ in both), max(closes)
            # A candidate needs an earlier two-pool loss and an intervening
            # swap. Include earlier winners too: one may consume that loss.
            needed.update(tx for index, tx in swaps if first <= index <= last)
    return needed


@dataclass(frozen=True)
class Leg:
    pool: str
    token_in: str
    token_out: str
    amount_in: int
    amount_out: int


def swap_amounts(log):
    """Read the four V2 amounts when the event has an output and a net input."""
    topics = log["topics"]
    if len(topics) != 3 or not all(INDEXED_ADDRESS.fullmatch(t) for t in topics[1:]):
        return None
    data = log["data"]
    if not V2_DATA.fullmatch(data):
        return None
    in0, in1, out0, out1 = (int(data[i:i + 64], 16) for i in range(2, len(data), 64))
    if not (out0 or out1) or max(in0 - out0, in1 - out1) <= 0:
        return None
    return in0, in1, out0, out1


def decode_leg(log, slots):
    """Decode one ordinary, one-sided V2 swap (PF-74)."""
    amounts = swap_amounts(log)
    if amounts is None:
        return None
    in0, in1, out0, out1 = amounts
    pool = log["address"].lower()
    token0, token1 = slots[pool]
    if in0 and out1 and in1 == out0 == 0:
        return Leg(pool, token0, token1, in0, out1)
    if in1 and out0 and in0 == out1 == 0:
        return Leg(pool, token1, token0, in1, out0)
    return None


def receipt_cycle(receipt, slots, pools):
    """Return pool coverage, reason, ordered cycle (including losses), and swap legs."""
    if receipt["status"] not in (1, "0x1"):
        return 0, "failed", None, []
    swaps = [log for log in receipt["logs"] if signature(log) in (V2_TOPIC, V3_TOPIC)]
    watched = [log for log in swaps if signature(log) == V2_TOPIC and log["address"].lower() in pools]
    seen, legs = set(), []
    for log in watched:
        leg = decode_leg(log, slots)
        legs.append(leg)
        if leg is not None or swap_amounts(log) is not None:
            seen.add(log["address"].lower())
    count = len(seen)
    # Both watched pools already connect the same two tokens. Adding another
    # recognized swap would repeat a token or disconnect the cycle.
    if count == 2 and len(swaps) != 2:
        return count, "extra_swaps", None, legs
    if None in legs:
        return count, "unsupported_swap", None, legs
    if count < 2:
        return count, ("one_pool" if count else "no_pool"), None, legs
    a, b = legs
    if a.token_in != b.token_out or b.token_in != a.token_out:
        return count, "not_simple_cycle", None, legs
    differences = [i for i, leg in enumerate(legs) if legs[i - 1].amount_out != leg.amount_in]
    if len(differences) == 2:
        return count, "amount_mismatch", None, legs
    if not differences:
        return count, "no_gain", None, legs
    pivot = differences[0]
    ordered = legs[pivot:] + legs[:pivot]
    reason = "arbitrage" if ordered[-1].amount_out > ordered[0].amount_in else "no_gain"
    return count, reason, ordered, legs


def take_matching_loss(closing, receipt, losses, previous_swaps):
    """Consume the latest matching losing opening, as in lesson 21."""
    route = tuple((leg.pool, leg.token_in) for leg in closing)
    candidates = losses[route]
    for i in reversed(range(len(candidates))):
        earlier, sender, target, opening = candidates[i]
        senders = {receipt["from"].lower(), sender}
        same_target = target is not None and receipt["to"] and target == receipt["to"].lower()
        same_amount = opening[-1].amount_out == closing[0].amount_in
        if len(senders) > 1 and not (same_target and same_amount):
            continue
        directions = {(leg.pool, leg.token_in) for leg in opening}
        if any(
            who not in senders and directions.intersection(trades)
            for who, trades in previous_swaps[earlier + 1:]
        ):
            candidates.pop(i)
            return True
    return False


def classify_closers(receipts, token_slots, pools):
    """Return classification and gross token surplus for each supplied receipt.

    Supply the complete receipts selected by receipt_hashes. The token slots
    and watched pair use lowercase addresses from the pinned Multicall3 read.
    """
    pools = set(pools)
    by_block = defaultdict(list)
    for receipt in receipts.values():
        by_block[int(receipt["blockNumber"], 16)].append(receipt)

    results = {}
    for block in by_block.values():
        losses = defaultdict(list)
        previous_swaps = []
        for tx in sorted(block, key=lambda r: int(r["transactionIndex"], 16)):
            count, reason, cycle, legs = receipt_cycle(tx, token_slots, pools)
            sender = tx["from"].lower()
            target = tx["to"].lower() if tx["to"] else None
            if cycle is not None and reason == "no_gain":
                reverse = tuple((leg.pool, leg.token_out) for leg in reversed(cycle))
                losses[reverse].append((len(previous_swaps), sender, target, cycle))
            elif reason == "arbitrage" and take_matching_loss(cycle, tx, losses, previous_swaps):
                reason = "sandwich_unwind"
            is_arb = reason == "arbitrage"
            results[tx["transactionHash"].lower()] = {
                "pool_count": count,
                "classification": reason,
                "gain_token": cycle[0].token_in if is_arb else None,
                "gain_raw": cycle[-1].amount_out - cycle[0].amount_in if is_arb else None,
                "input_pools": {leg.token_in: leg.pool for leg in cycle} if is_arb else {},
            }
            previous_swaps.append((sender, {(leg.pool, leg.token_in) for leg in legs if leg}))
    return results
