"""Identify a simple cycle of swaps in one Base receipt (PF-68, PF-69)."""

from dataclasses import dataclass


UNISWAP_V2 = "0x8909dc15e40173ff4699343b6eb8132c65e18ec6"
UNISWAP_V3 = "0x33128a8fc17869897dce68ed026d694621f6fdfd"
PANCAKE_V3 = "0x0bfbcf9fa4f9c56b0f40a671ad40e0805a091865"
SOLIDLY_V3 = "0x70fe4a44ea505cfa3a57b95cf2862d4fd5f0f687"
V4_MANAGER = "0x498581ff718922c3f8e6a244956af099b2652b2b"
AERODROME = "0x420dd381b31aef6683db6b902084cb0ffece40da"
SLIPSTREAM = (
    "0x5e7bb104d84c7cb9b682aac2f3d509f5f406809a",
    "0xade65c38cd4849adba595a4323a8c7ddfe89716a",
    "0xf8f2eb4940cfe7d13603dddd87f123820fc061ef",
)

# The indexed addresses appear in a different position in each v2 signature.
V2_SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
AERO_SWAP = "0xb3e2773606abfd36b5bd91394b3a54d1398336c65005baf7bf7a05efeffaf75b"
V3_SWAP = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
PANCAKE_SWAP = "0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83"
V4_SWAP = "0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
SWAP_BY_FACTORY = {
    UNISWAP_V2: V2_SWAP,
    UNISWAP_V3: V3_SWAP,
    PANCAKE_V3: PANCAKE_SWAP,
    SOLIDLY_V3: V3_SWAP,
    AERODROME: AERO_SWAP,
    **dict.fromkeys(SLIPSTREAM, V3_SWAP),
}
SWAP_TOPICS = set(SWAP_BY_FACTORY.values()) | {V4_SWAP}
POOL_SWAP_WORDS = {V2_SWAP: 4, AERO_SWAP: 4, V3_SWAP: 5, PANCAKE_SWAP: 7}

FACTORY = "0xc45a0155"
TOKEN0 = "0x0dfe1681"
TOKEN1 = "0xd21220a7"
FEE = "0xddca3f43"
TICK_SPACING = "0xd0c93a7c"
GET_PAIR = "0xe6a43905"  # getPair(address,address)
GET_POOL = "0x1698ee82"  # getPool(address,address,uint24)
GET_POOL_BY_SPACING = "0x28af8d0b"  # getPool(address,address,int24)
IS_POOL = "0x5b16ebb7"  # isPool(address)


@dataclass(frozen=True)
class Pool:
    factory: str
    token0: str
    token1: str


def swap_logs(logs):
    """All logs with a supported Swap signature, in receipt order."""
    for log in logs:
        if log["topics"] and log["topics"][0].lower() in SWAP_TOPICS:
            yield log


def swap_emitters(logs):
    """Emitter addresses to check with a factory. V4 pools share a manager."""
    return {
        log["address"].lower()
        for log in swap_logs(logs)
        if log["topics"][0].lower() != V4_SWAP
    }


def abi_address(result):
    if not result or len(result) != 66 or not result.startswith("0x" + "0" * 24):
        return None
    if int(result, 16) == 0:
        return None
    return "0x" + result[-40:].lower()


def address_word(address):
    return address[2:].rjust(64, "0")


def verified_pools(emitters, eth_calls):
    """Read the tokens, then have a known factory vouch for each emitter.

    eth_calls takes (target, calldata) pairs at one pinned block. A call
    that reverts returns None. A failed RPC request must raise.
    """
    addresses = sorted(set(emitters))
    if not addresses:
        return {}
    methods = (FACTORY, TOKEN0, TOKEN1)
    calls = [(addr, method) for addr in addresses for method in methods]
    results = eth_calls(calls)
    if len(calls) != len(results):
        raise ValueError("missing pool metadata responses")

    candidates = {}
    parameter_calls = []
    for i, addr in enumerate(addresses):
        offset = i * len(methods)
        factory, token0, token1 = map(abi_address, results[offset : offset + len(methods)])
        if factory not in SWAP_BY_FACTORY or not token0 or not token1 or token0 >= token1:
            continue
        candidates[addr] = Pool(factory, token0, token1)
        if factory in (UNISWAP_V3, PANCAKE_V3):
            parameter_calls.append((addr, FEE))
        elif factory == SOLIDLY_V3:
            parameter_calls.append((addr, TICK_SPACING))

    values = eth_calls(parameter_calls) if parameter_calls else []
    if len(values) != len(parameter_calls):
        raise ValueError("missing fee or tick spacing responses")
    parameters = {addr: value for (addr, _), value in zip(parameter_calls, values)}
    checks = []
    expectations = []
    for addr, pool in candidates.items():
        factory = pool.factory
        expected = "0x" + address_word(addr)
        tokens = address_word(pool.token0) + address_word(pool.token1)
        if factory == UNISWAP_V2:
            calldata = GET_PAIR + tokens
        elif addr in parameters:
            parameter = parameters[addr]
            if not parameter or len(parameter) != 66:
                continue
            value = int(parameter, 16)
            if factory == SOLIDLY_V3:
                if not 0 < value < (1 << 23):
                    continue
                calldata = GET_POOL_BY_SPACING + tokens + parameter[2:]
            else:
                if value >= 1 << 24:
                    continue
                calldata = GET_POOL + tokens + parameter[2:]
        else:
            calldata = IS_POOL + address_word(addr)
            expected = f"0x{1:064x}"
        checks.append((factory, calldata))
        expectations.append((addr, expected))

    membership = eth_calls(checks) if checks else []
    if len(checks) != len(membership):
        raise ValueError("missing factory membership responses")
    return {
        addr: candidates[addr]
        for (addr, expected), reply in zip(expectations, membership)
        if reply and reply.lower() == expected
    }


@dataclass(frozen=True)
class Leg:
    token_in: str
    token_out: str
    amount_in: int
    amount_out: int


def pool_swap_data(log, pool):
    """Return the data if this log matches its verified pool's Swap event."""
    topics = log["topics"]
    topic = SWAP_BY_FACTORY[pool.factory]
    if len(topics) != 3 or topics[0].lower() != topic:
        return None
    data = bytes.fromhex(log["data"][2:])
    return data if len(data) == 32 * POOL_SWAP_WORDS[topic] else None


def decode_swap(log, pool):
    """Return a simple leg's input and output in raw token units."""
    data = pool_swap_data(log, pool)
    if data is None:
        return None
    topic = log["topics"][0].lower()
    if topic in (V3_SWAP, PANCAKE_SWAP):
        delta0 = int.from_bytes(data[:32], "big", signed=True)
        delta1 = int.from_bytes(data[32:64], "big", signed=True)
        if delta0 > 0 > delta1:
            return Leg(pool.token0, pool.token1, delta0, -delta1)
        if delta1 > 0 > delta0:
            return Leg(pool.token1, pool.token0, delta1, -delta0)
    else:
        in0, in1, out0, out1 = (
            int.from_bytes(data[i : i + 32], "big") for i in range(0, len(data), 32)
        )
        if in0 and out1 and not (in1 or out0):
            return Leg(pool.token0, pool.token1, in0, out1)
        if in1 and out0 and not (in0 or out1):
            return Leg(pool.token1, pool.token0, in1, out0)
    return None


def v4_deltas(log):
    """The swapper pays negative amounts to the manager and receives positive amounts."""
    topics = log["topics"]
    if (len(topics) != 3 or topics[0].lower() != V4_SWAP
            or log["address"].lower() != V4_MANAGER or len(topics[1]) != 66
            or not abi_address(topics[2])):
        return None
    data = bytes.fromhex(log["data"][2:])
    if len(data) != 6 * 32:
        return None
    delta0 = int.from_bytes(data[:32], "big", signed=True)
    delta1 = int.from_bytes(data[32:64], "big", signed=True)
    if not all(-(1 << 127) <= d < 1 << 127 for d in (delta0, delta1)):
        return None
    return delta0, delta1


def is_verified_swap(log, pools):
    """Recognize a supported Swap event even when it has no simple route leg."""
    address = log["address"].lower()
    if address == V4_MANAGER:
        return v4_deltas(log) is not None
    pool = pools.get(address)
    return pool is not None and pool_swap_data(log, pool) is not None


def v4_cycle(logs, manager_swap, pool_swap, pools, target):
    """Resolve the two V4 currencies from one verified pool and exactly three ERC-20 transfers."""
    pool_address = pool_swap["address"].lower()
    pool = pools.get(pool_address)
    deltas = v4_deltas(manager_swap)
    if not pool or not deltas or not target:
        return ()
    target = target.lower()
    pool_leg = decode_swap(pool_swap, pool)
    if not pool_leg or len({target, pool_address, V4_MANAGER}) != 3:
        return ()
    # V4's Swap identifies the PoolId, not the tokens. The second pool
    # supplies the candidate pair in sorted order. Check both tokens and
    # both amounts against transfers at both venues before accepting it.
    delta0, delta1 = deltas
    if delta0 < 0 < delta1:
        manager_leg = Leg(pool.token0, pool.token1, -delta0, delta1)
    elif delta1 < 0 < delta0:
        manager_leg = Leg(pool.token1, pool.token0, -delta1, delta0)
    else:
        return ()
    if manager_leg.token_in != pool_leg.token_out or manager_leg.token_out != pool_leg.token_in:
        return ()

    transfers = {}
    for log in logs:
        topics = log["topics"]
        if not topics or topics[0].lower() != TRANSFER:
            continue
        if len(topics) == 4 and log["data"] == "0x":
            continue  # ERC-721 indexes the token ID and has no data word.
        if len(topics) != 3 or len(log["data"]) != 66:
            return ()
        sender, recipient = map(abi_address, topics[1:])
        if not sender or not recipient or sender in transfers:
            return ()
        transfers[sender] = (recipient, log["address"].lower(), int(log["data"], 16))
    if set(transfers) != {target, pool_address, V4_MANAGER}:
        return ()
    first, second = V4_MANAGER, pool_address
    first_leg, second_leg = manager_leg, pool_leg
    if transfers[target][0] == pool_address:
        first, second = pool_address, V4_MANAGER
        first_leg, second_leg = pool_leg, manager_leg
    if first_leg.amount_out != second_leg.amount_in:
        return ()
    expected = {
        target: (first, first_leg.token_in, first_leg.amount_in),
        first: (second, first_leg.token_out, first_leg.amount_out),
        second: (target, second_leg.token_out, second_leg.amount_out),
    }
    if transfers != expected:
        return ()
    return (first_leg.token_in, first_leg.token_out, second_leg.token_out)


def cycle_route(logs, pools, target=None):
    """Token path in a simple receipt-order cycle. An empty tuple means no match."""
    swaps = list(swap_logs(logs))
    manager_swaps = [log for log in swaps if log["topics"][0].lower() == V4_SWAP]
    if manager_swaps:
        if len(manager_swaps) != 1 or len(swaps) != 2:
            return ()
        manager_swap = manager_swaps[0]
        pool_swap = swaps[1] if swaps[0] is manager_swap else swaps[0]
        return v4_cycle(logs, manager_swap, pool_swap, pools, target)
    legs = []
    seen_pools = set()
    for log in swaps:
        address = log["address"].lower()
        if address in seen_pools or address not in pools:
            return ()
        leg = decode_swap(log, pools[address])
        if leg is None:
            return ()
        legs.append(leg)
        seen_pools.add(address)

    tokens = [leg.token_in for leg in legs]
    if len(legs) < 2 or len(set(tokens)) != len(tokens):
        return ()
    # Traverse the wraparound as well. A callback can emit the first swap
    # last, so choose the token with the residual as the start of the ring.
    residuals = []
    for i, leg in enumerate(legs):
        previous = legs[i - 1]
        if previous.token_out != leg.token_in:
            return ()
        if previous.amount_out != leg.amount_in:
            residuals.append(i)
    if len(residuals) > 1:
        return ()
    start = residuals[0] if residuals else 0
    return tuple(tokens[start:] + tokens[:start] + [tokens[start]])
