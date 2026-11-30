"""Verify Base pool identities and decode their swap legs (PF-68, PF-69)."""

import re
from dataclasses import astuple, dataclass

import chain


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
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
INDEXED_ADDRESS = re.compile(r"0x0{24}[0-9a-fA-F]{40}")
WORD = re.compile(r"0x[0-9a-fA-F]{64}")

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
        if log["topics"][0].lower() != V4_SWAP and ADDRESS.fullmatch(log["address"])
    }


def abi_address(result):
    if not result or not INDEXED_ADDRESS.fullmatch(result):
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
            if not parameter or not WORD.fullmatch(parameter):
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
    pool: str
    token_in: str
    token_out: str
    amount_in: int
    amount_out: int


def event_words(data, count):
    if len(data) != 2 + 64 * count or not re.fullmatch(r"0x[0-9a-fA-F]+", data):
        return ()
    return tuple(int(data[i:i + 64], 16) for i in range(2, len(data), 64))


def signed(value):
    return value - (1 << 256) if value >= 1 << 255 else value


def valid_price_liquidity_tick(price, liquidity, tick):
    return price < 1 << 160 and liquidity < 1 << 128 and -(1 << 23) <= signed(tick) < 1 << 23


def decode_swap(log, pool, *, net_v2=False):
    """Decode a simple leg, or net V2 amounts for the intervening-swap screen."""
    topics = log["topics"]
    if len(topics) != 3 or not all(INDEXED_ADDRESS.fullmatch(t) for t in topics[1:]):
        return None
    topic = topics[0].lower()
    if topic != SWAP_BY_FACTORY[pool.factory]:
        return None
    pool_id = log["address"].lower()
    if topic in (V3_SWAP, PANCAKE_SWAP):
        # Pancake adds two protocol fee words after the tick.
        words = event_words(log["data"], 7 if topic == PANCAKE_SWAP else 5)
        if not words or not valid_price_liquidity_tick(*words[2:5]):
            return None
        if any(fee >= 1 << 128 for fee in words[5:]):
            return None
        delta0, delta1 = map(signed, words[:2])
    else:
        words = event_words(log["data"], 4)
        if not words:
            return None
        in0, in1, out0, out1 = words
        if not net_v2 and ((in0 and out0) or (in1 and out1)):
            return None
        delta0, delta1 = in0 - out0, in1 - out1
    if delta0 > 0 > delta1:
        return Leg(pool_id, pool.token0, pool.token1, delta0, -delta1)
    if delta1 > 0 > delta0:
        return Leg(pool_id, pool.token1, pool.token0, delta1, -delta0)
    return None


def v4_deltas(log):
    """The swapper pays negative amounts to the manager and receives positive amounts."""
    topics = log["topics"]
    if (len(topics) != 3 or topics[0].lower() != V4_SWAP
            or log["address"].lower() != V4_MANAGER or not WORD.fullmatch(topics[1])
            or not abi_address(topics[2])):
        return None
    words = event_words(log["data"], 6)
    if not words or not valid_price_liquidity_tick(*words[2:5]) or words[5] >= 1 << 24:
        return None
    delta0, delta1 = map(signed, words[:2])
    if not all(-(1 << 127) <= d < 1 << 127 for d in (delta0, delta1)):
        return None
    if (delta0 < 0 < delta1) or (delta1 < 0 < delta0):
        return delta0, delta1
    return None


def v4_legs(logs, manager_swap, pool_swap, pools, target):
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
    pool_id = manager_swap["topics"][1].lower()
    if delta0 < 0:
        manager_leg = Leg(pool_id, pool.token0, pool.token1, -delta0, delta1)
    else:
        manager_leg = Leg(pool_id, pool.token1, pool.token0, -delta1, delta0)
    if manager_leg.token_in != pool_leg.token_out or manager_leg.token_out != pool_leg.token_in:
        return ()

    transfers = {}
    for log in logs:
        topics = log["topics"]
        if not topics or topics[0].lower() != TRANSFER:
            continue
        if (len(topics) == 4 and log["data"] == "0x"
                and all(INDEXED_ADDRESS.fullmatch(t) for t in topics[1:3])
                and WORD.fullmatch(topics[3])):
            continue  # ERC-721 indexes the token ID.
        if len(topics) != 3 or not WORD.fullmatch(log["data"]):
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
    return first_leg, second_leg


def word(value):
    return f"{value:064x}"


def encode_aggregate3(calls):
    """ABI of aggregate3((address,bool,bytes)[]), as in lesson 9 (PF-22)."""
    offsets, tuples = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        payload = bytes.fromhex(data.removeprefix("0x"))
        size = len(payload)
        padded = payload.hex().ljust(((size + 31) // 32) * 64, "0")
        item = word(int(target, 16)) + word(1) + word(96) + word(size) + padded
        offsets.append(word(offset))
        tuples.append(item)
        offset += len(item) // 2
    return "0x82ad56cb" + word(32) + word(len(calls)) + "".join(offsets + tuples)


def decode_aggregate3(result, count):
    data = bytes.fromhex(result.removeprefix("0x"))

    def number(position):
        if position % 32 or position + 32 > len(data):
            raise ValueError("truncated or unaligned Multicall3 response")
        return int.from_bytes(data[position : position + 32], "big")

    if number(0) != 32 or number(32) != count:
        raise ValueError("wrong Multicall3 result count or offset")
    values = []
    next_item = 64 + 32 * count
    for index in range(count):
        item = 64 + number(64 + 32 * index)
        if item != next_item or number(item + 32) != 64:
            raise ValueError("unexpected Multicall3 item offset")
        success = number(item)
        payload = item + 64
        size = number(payload)
        next_item = payload + 32 + ((size + 31) // 32) * 32
        if success not in (0, 1) or next_item > len(data):
            raise ValueError("invalid Multicall3 result")
        value = data[payload + 32 : payload + 32 + size]
        values.append("0x" + value.hex() if success else None)
    return values


def multicall(calls, block_hash):
    """Return one value per getter, using the canonical state at the receipt's hash."""
    values = []
    for i in range(0, len(calls), 100):
        chunk = calls[i:i + 100]
        call = {"to": MULTICALL3, "data": encode_aggregate3(chunk)}
        state = {"blockHash": block_hash, "requireCanonical": True}
        result, = chain.rpc_batch([("eth_call", [call, state])])
        values.extend(decode_aggregate3(result, len(chunk)))
    return values


def get_pools(block, emitters, offline=False):
    """Cache each emitter's factory check, including negative results, by block hash."""
    emitters = {addr.lower() for addr in emitters}
    if not emitters:
        return {}
    height, block_hash = block["number"], block["hash"]
    path = chain.DATA / "pools" / f"{height}-{block_hash}.json.gz"
    cached = chain.read_cache(path) if path.exists() else {}
    missing = emitters - cached.keys()
    if missing:
        if offline:
            raise FileNotFoundError(f"missing pool checks for {len(missing)} emitters at {height}")
        verified = verified_pools(missing, lambda calls: multicall(calls, block_hash))
        for addr in missing:
            cached[addr] = astuple(verified[addr]) if addr in verified else None
        chain.save_cache(path, cached)
    return {addr: Pool(*cached[addr]) for addr in emitters if cached[addr] is not None}
