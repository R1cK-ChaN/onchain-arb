"""Replay the two V2 pools for each token in a finalized window."""

from collections import defaultdict
from math import isqrt

from attribution import swap_amounts
from chain import SWAP_TOPIC, SYNC_TOPIC, WETH


UNI = "Uniswap V2"
SUSHI = "SushiSwap"
FEE_NUM, FEE_DEN = 997, 1000  # PF-4
MAX_RESERVE = 2**112 - 1


def amount_out(size, reserve_in, reserve_out):
    size_with_fee = size * FEE_NUM
    return size_with_fee * reserve_out // (FEE_DEN * reserve_in + size_with_fee)


def best_trade(first_in, first_out, second_in, second_out):
    """Lesson 1's maximum two-floor gross gain, with one input attaining it."""
    a = FEE_NUM**2 * first_out * second_out
    b = FEE_DEN**2 * first_in * second_in
    c = FEE_NUM * (FEE_DEN * second_in + FEE_NUM * first_out)
    if a <= b:
        return 0, 0

    def least_input(target):
        numerator = FEE_DEN * first_in * target
        denominator = FEE_NUM * (first_out - target)
        return (numerator + denominator - 1) // denominator

    limit = MAX_RESERVE - first_in
    first_excess = MAX_RESERVE - second_in + 1
    if first_excess < first_out:
        limit = min(limit, least_input(first_excess) - 1)
    peak = min(limit, (isqrt(a * b) - b) // c)
    best_size = best_gain = 0
    for size, step in ((peak, -1), (peak + 1, 1)):
        # The smooth output bounds both floors. Its gain falls away from peak.
        while 0 < size <= limit and a * size // (b + c * size) - size > best_gain:
            tokens = amount_out(size, first_in, first_out)
            # All inputs on this first-hop output step get the same proceeds.
            cheapest = least_input(tokens)
            gain = amount_out(tokens, second_in, second_out) - cheapest
            if gain > best_gain:
                best_size, best_gain = cheapest, gain
            if step < 0:
                size = cheapest - 1
            elif tokens + 1 < first_out:
                size = least_input(tokens + 1)
            else:
                break
    return best_size, best_gain


def direction(state):
    """Return the venue where spending WETH starts an above-band route (PF-133)."""
    uni_weth, uni_token = state[UNI]
    sushi_weth, sushi_token = state[SUSHI]
    if min(uni_weth, uni_token, sushi_weth, sushi_token) == 0:
        raise ValueError("Cannot compare pool prices with a zero reserve")
    uni_buy = uni_token * sushi_weth
    sushi_buy = sushi_token * uni_weth
    if uni_buy * FEE_NUM**2 > sushi_buy * FEE_DEN**2:
        return UNI
    if sushi_buy * FEE_NUM**2 > uni_buy * FEE_DEN**2:
        return SUSHI
    return None


def weth_first(pool, reserves):
    if pool["token0"].lower() == WETH:
        return tuple(reserves)
    if pool["token1"].lower() == WETH:
        return tuple(reversed(reserves))
    raise ValueError("Tracked pool is missing WETH")


def words(log, count):
    raw = bytes.fromhex(log["data"].removeprefix("0x"))
    if len(raw) != count * 32:
        raise ValueError("Unexpected ABI data length")
    return tuple(int.from_bytes(raw[i:i + 32], "big") for i in range(0, len(raw), 32))


def reserve_writes(window):
    """Group ordered Sync writes by pair. The adjacent Swap labels its Sync."""
    by_symbol = defaultdict(list)
    logs = sorted(window["logs"], key=lambda log: (
        int(log["blockNumber"], 16), int(log["logIndex"], 16)
    ))
    previous_key = None
    previous_tx = None
    seen_hashes = set()
    previous_sync = None
    for log in logs:
        block = int(log["blockNumber"], 16)
        index = int(log["logIndex"], 16)
        key = block, index
        if (key == previous_key or log.get("removed")
                or not window["first"] <= block <= window["last"]):
            raise ValueError(f"Duplicate, removed or out-of-window log at {key}")
        pool_address = log["address"].lower()
        pool = window["pools"][pool_address]
        tx_hash = log["transactionHash"].lower()
        tx_index = int(log["transactionIndex"], 16)
        if previous_key is None or previous_key[0] != block:
            previous_tx = None
            seen_hashes.clear()
        if previous_tx != (tx_index, tx_hash):
            if previous_tx is not None and (tx_index <= previous_tx[0] or tx_hash in seen_hashes):
                raise ValueError(f"Inconsistent transaction order at {key}")
            seen_hashes.add(tx_hash)
            previous_tx = tx_index, tx_hash
        previous_key = key
        topic = log["topics"][0].lower()
        if topic == SYNC_TOPIC:
            reserves = words(log, 2)
            if max(reserves) >= 1 << 112:
                raise ValueError(f"Sync reserves exceed uint112 at {key}")
            position = {
                "block": block, "log_index": index, "tx_index": tx_index,
                "tx_hash": tx_hash, "pool": pool_address, "venue": pool["venue"],
                "trigger": "other_sync", "swap_weth_delta": None, "swap_countertoken_delta": None,
            }
            by_symbol[pool["symbol"]].append((position, weth_first(pool, reserves)))
            previous_sync = position
        elif topic == SWAP_TOPIC:
            # PF-150. A non-swap Sync can appear anywhere else in the stream.
            if (previous_sync is None or previous_sync["pool"] != pool_address
                    or previous_sync["block"] != block or previous_sync["log_index"] + 1 != index
                    or previous_sync["tx_index"] != tx_index or previous_sync["tx_hash"] != tx_hash):
                raise ValueError(f"Swap without its preceding Sync at {key}")
            amounts = swap_amounts(log)
            if amounts is None:
                raise ValueError(f"Malformed Swap at {key}")
            in0, in1, out0, out1 = amounts
            delta = weth_first(pool, (in0 - out0, in1 - out1))
            previous_sync.update(trigger="swap", swap_weth_delta=delta[0],
                                 swap_countertoken_delta=delta[1])
            previous_sync = None
        else:
            raise ValueError(f"Unexpected log signature at {key}")
    return by_symbol


def new_episode(symbol, state, venue, position):
    size = gain = None
    opening_state = None
    if position is not None:
        opening_state = state.copy()
        sell = state[SUSHI if venue == UNI else UNI]
        size, gain = best_trade(*state[venue], sell[1], sell[0])
    return {
        "symbol": symbol, "direction": venue, "opening": position, "closing": None,
        "input_wei": size, "gain_wei": gain, "opening_state": opening_state, "flips": 0,
    }


def replay_window(window):
    """Return fee-band episodes with null endpoints for censored observations."""
    writes = reserve_writes(window)
    pairs = defaultdict(dict)
    for pool in window["pools"].values():
        venues = pairs[pool["symbol"]]
        if pool["venue"] in venues:
            raise ValueError("Duplicate venue for tracked pair")
        venues[pool["venue"]] = pool

    episodes = []
    for symbol, pools in sorted(pairs.items()):
        if pools.keys() != {UNI, SUSHI}:
            raise ValueError(f"Missing one of the two venues for {symbol}")
        state = {venue: weth_first(p, p["initial"]) for venue, p in pools.items()}
        before = direction(state)
        active = None
        if before:
            active = new_episode(symbol, state, before, None)
            episodes.append(active)
        for position, reserves in writes[symbol]:
            venue = position["venue"]
            if position["trigger"] == "swap":
                old_weth, old_token = state[venue]
                expected = (old_weth + position["swap_weth_delta"],
                            old_token + position["swap_countertoken_delta"])
                if expected != reserves:
                    raise ValueError(f"Swap amounts disagree with reserve write at {position['tx_hash']}")
            state[venue] = reserves
            after = direction(state)
            if after != before:
                if before is None:
                    active = new_episode(symbol, state, after, position)
                    episodes.append(active)
                elif after is None:
                    active["closing"] = position
                    active = None
                else:
                    # A Sync can jump across the whole band in one write.
                    active["flips"] += 1
            before = after
        for venue, p in pools.items():
            if state[venue] != weth_first(p, p["final"]):
                raise ValueError(f"Replayed reserves differ from end state: {symbol} {venue}")

    for row in episodes:
        first = row["opening"]["block"] if row["opening"] else window["first"]
        stop = row["closing"]["block"] if row["closing"] else window["last"] + 1
        row["block_ends_outside"] = stop - first
    return episodes
