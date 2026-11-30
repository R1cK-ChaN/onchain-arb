"""Decode core pool logs and match same-block position changes (PF-270 to PF-272)."""

from collections import defaultdict
from dataclasses import dataclass


MINT = "0x7a53080ba414158be7ec69b987b5fb7d07dee101fe85488f0853ae16239d0bde"
BURN = "0x0c396cd989a39f4459b5fa1aed6a9a8dcdbc45908acfd67e028cd568da98982c"
COLLECT = "0x70935338e69775456a85ddef226c395fb668b63fa0115f5f20610b388e6ca9c0"
SWAP = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
INITIALIZE = "0x98636036cb66a9c19a37435efc1e90142190214e8abeb821bdba3f2990dd4c95"

# topic0 -> name, total topics, non-indexed words
LAYOUT = {
    MINT: ("Mint", 4, 4),
    BURN: ("Burn", 4, 3),
    COLLECT: ("Collect", 4, 3),
    SWAP: ("Swap", 3, 5),
    INITIALIZE: ("Initialize", 1, 2),
}


@dataclass(frozen=True)
class Event:
    kind: str
    pool: str
    block: int
    index: int
    tx: str
    owner: str | None = None
    sender: str | None = None
    recipient: str | None = None
    lower: int | None = None
    upper: int | None = None
    liquidity: int | None = None
    amount0: int | None = None
    amount1: int | None = None
    sqrt_price: int | None = None
    tick: int | None = None

    @property
    def position(self):
        return self.pool, self.owner, self.lower, self.upper


def _hex(value, size):
    if (not isinstance(value, str) or not value.startswith("0x")
            or len(value) != 2 + size * 2):
        raise ValueError(f"expected {size} hex bytes")
    body = value[2:].lower()
    if any(c not in "0123456789abcdef" for c in body):
        raise ValueError("malformed hex data")
    return body


def _uint(word, bits):
    if word >= 1 << bits:
        raise ValueError(f"noncanonical uint{bits}")
    return word


def _int(word, bits):
    value = word - (1 << 256) if word >= 1 << 255 else word
    if not -(1 << (bits - 1)) <= value < 1 << (bits - 1):
        raise ValueError(f"noncanonical int{bits}")
    return value


def _address(word):
    return f"0x{_uint(word, 160):040x}"


def position_key(owner, lower, upper):
    """Keccak-256 of the packed address and two signed three-byte ticks."""
    packed = bytes.fromhex(_hex(owner, 20))
    packed += lower.to_bytes(3, "big", signed=True) + upper.to_bytes(3, "big", signed=True)
    # One Keccak-256 rate block. Ethereum uses the original Keccak suffix 0x01.
    padded = packed + b"\x01" + bytes(136 - len(packed) - 2) + b"\x80"
    lanes = [int.from_bytes(padded[i:i + 8], "little") for i in range(0, 136, 8)] + [0] * 8
    # Keccak-f[1600], with (x,y) stored at x + 5*y.
    # https://keccak.team/keccak_specs_summary.html
    rotations = (0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43,
                 25, 39, 41, 45, 15, 21, 8, 18, 2, 61, 56, 14)
    constants = (
        0x1, 0x8082, 0x800000000000808a, 0x8000000080008000, 0x808b, 0x80000001,
        0x8000000080008081, 0x8000000000008009, 0x8a, 0x88, 0x80008009, 0x8000000a,
        0x8000808b, 0x800000000000008b, 0x8000000000008089, 0x8000000000008003,
        0x8000000000008002, 0x8000000000000080, 0x800a, 0x800000008000000a,
        0x8000000080008081, 0x8000000000008080, 0x80000001, 0x8000000080008008,
    )

    def rotate(lane, shift):
        return ((lane << shift) | (lane >> (64 - shift))) & ((1 << 64) - 1)

    for constant in constants:
        parity = [lanes[x] ^ lanes[x + 5] ^ lanes[x + 10] ^ lanes[x + 15] ^ lanes[x + 20]
                  for x in range(5)]
        mixed = [0] * 25
        for x in range(5):
            correction = parity[(x - 1) % 5] ^ rotate(parity[(x + 1) % 5], 1)
            for y in range(5):
                i = x + 5 * y
                dest = y + 5 * ((2 * x + 3 * y) % 5)
                mixed[dest] = rotate(lanes[i] ^ correction, rotations[i])
        for y in range(5):
            start = 5 * y
            row = mixed[start:start + 5]
            for x in range(5):
                lanes[start + x] = row[x] ^ (~row[(x + 1) % 5] & row[(x + 2) % 5])
        lanes[0] ^= constant
    return b"".join(lane.to_bytes(8, "little") for lane in lanes[:4])


def position_states(rpc, block, keys):
    """Read (liquidity, tokensOwed0, tokensOwed1) once per distinct position."""
    positions = [event.position for event in keys]
    unique = list(dict.fromkeys(positions))
    calls = [(pool, "0x514ea4bf" + position_key(owner, lower, upper).hex())
             for pool, owner, lower, upper in unique]
    states = {}
    for key, result in zip(unique, rpc.multicall(block, calls), strict=True):
        if result is None:
            states[key] = None
            continue
        data = _hex(result, 5 * 32)
        states[key] = tuple(_uint(int(data[i * 64:(i + 1) * 64], 16), 128) for i in (0, 3, 4))
    return [states[p] for p in positions]


def decode_log(raw):
    """Decode a known topic. Verify the emitting pool separately at the factory."""
    if raw.get("removed"):
        raise ValueError("removed log in a finalized block")
    topics = raw["topics"]
    if not topics or topics[0].lower() not in LAYOUT:
        raise ValueError("unrecognized pool event topic")
    kind, topic_count, data_words = LAYOUT[topics[0].lower()]
    if len(topics) != topic_count:
        raise ValueError(f"wrong number of topics for {kind}")
    indexed = [int(_hex(topic, 32), 16) for topic in topics[1:]]
    data = _hex(raw["data"], data_words * 32)
    words = [int(data[i:i + 64], 16) for i in range(0, len(data), 64)]
    common = dict(kind=kind, pool="0x" + _hex(raw["address"], 20),
                  block=int(raw["blockNumber"], 16), index=int(raw["logIndex"], 16),
                  tx="0x" + _hex(raw["transactionHash"], 32))
    if kind == "Initialize":
        return Event(**common, sqrt_price=_uint(words[0], 160), tick=_int(words[1], 24))
    if kind == "Swap":
        return Event(**common, sender=_address(indexed[0]), recipient=_address(indexed[1]),
                     amount0=_int(words[0], 256), amount1=_int(words[1], 256),
                     sqrt_price=_uint(words[2], 160), liquidity=_uint(words[3], 128),
                     tick=_int(words[4], 24))

    common.update(owner=_address(indexed[0]), lower=_int(indexed[1], 24),
                  upper=_int(indexed[2], 24))
    if common["lower"] >= common["upper"]:
        raise ValueError("invalid position range")
    if kind == "Collect":
        return Event(**common, recipient=_address(words[0]),
                     amount0=_uint(words[1], 128), amount1=_uint(words[2], 128))
    if kind == "Mint":
        common["sender"] = _address(words[0])
    return Event(**common, liquidity=_uint(words[-3], 128),
                 amount0=words[-2], amount1=words[-1])


@dataclass(frozen=True)
class Candidate:
    mint: Event
    burn: Event
    swaps: tuple[Event, ...]


def _ordered(events):
    unique = {}
    for event in events:
        key = event.block, event.index
        if unique.setdefault(key, event) != event:
            raise ValueError(f"conflicting logs at {key}")
    return [unique[key] for key in sorted(unique)]


def find_candidates(events):
    """Return every possible pair. Complex keys can have overlapping candidates."""
    pool_blocks = defaultdict(list)
    for event in _ordered(events):
        pool_blocks[event.block, event.pool].append(event)
    pairs = []
    for group in pool_blocks.values():
        mints = defaultdict(list)
        swaps = []
        for event in group:
            if event.kind == "Swap":
                swaps.append(event)
            elif event.kind == "Mint" and event.liquidity:
                mints[event.position].append(event)
            elif event.kind == "Burn" and event.liquidity:
                for mint in mints[event.position]:
                    enclosed = tuple(s for s in swaps if s.index > mint.index)
                    if enclosed:
                        pairs.append(Candidate(mint, event, enclosed))
    return sorted(pairs, key=lambda c: (c.mint.block, c.mint.index, c.burn.index))


def external_swaps(candidate, tx_senders):
    """Use top-level transaction senders. Pool callers can be shared routers."""
    lp_senders = {tx_senders[e.tx].lower() for e in (candidate.mint, candidate.burn)}
    return tuple(s for s in candidate.swaps if tx_senders[s.tx].lower() not in lp_senders)


def _liquidity_delta(event):
    if event.kind == "Mint":
        return event.liquidity
    if event.kind == "Burn":
        return -event.liquidity
    return 0


def _opening_state(mint, block_events, parent):
    if parent is None and any(e.kind == "Initialize" and e.pool == mint.pool
                              and e.block == mint.block and e.index < mint.index for e in block_events):
        return (0, 0, 0)
    return parent


def completed_cycle(candidate, block_events, opening, closing):
    """Count the mint that opens an empty key and the first burn that empties it."""
    mint, burn = candidate.mint, candidate.burn
    events = _ordered(block_events)
    opening = _opening_state(mint, events, opening)
    edits = [e for e in events if e.block == mint.block and e.position == mint.position
             and e.kind in ("Mint", "Burn") and e.liquidity]
    net = sum(_liquidity_delta(e) for e in edits)
    if opening is not None:
        liquidity = opening[0]
        if closing is not None and liquidity + net != closing[0]:
            return False
    elif closing is not None:
        liquidity = closing[0] - net
    else:
        return False
    for event in edits:
        if event == mint and liquidity != 0:
            return False
        liquidity += _liquidity_delta(event)
        if liquidity < 0:
            raise ValueError("position liquidity below zero in block prefix")
        if event == burn:
            return liquidity == 0
        if event.index > mint.index and liquidity == 0:
            return False
    return False


def swept_collections(events, frames_by_tx):
    """Identify successful collections that exhausted both token balances (PF-272)."""
    by_call = defaultdict(list)
    for event in _ordered(events):
        if event.kind == "Collect":
            by_call[event.tx, event.pool].append(event)
    proven = set()
    for (tx, pool), logs in by_call.items():
        frames = frames_by_tx.get(tx) or []
        calls = [f for f in frames if f.kind == "CALL" and f.to == pool
                 and f.data.startswith("0x4f1eb3d8")]
        if len(logs) != len(calls):
            continue
        for log, call in zip(logs, calls):
            payload = call.data[10:]
            if len(payload) < 5 * 64:
                continue
            try:
                fields = [int(payload[i * 64:(i + 1) * 64], 16) for i in range(5)]
            except ValueError:
                continue
            expected = [int(log.recipient, 16), log.lower % (1 << 256), log.upper % (1 << 256)]
            if call.sender != log.owner or fields[:3] != expected:
                continue
            # If requested > paid, core took the entire amount owed. The
            # maximum uint128 request also exhausts a uint128 balance exactly.
            maximum = (1 << 128) - 1
            if all(request == maximum or paid < request < maximum
                   for paid, request in zip((log.amount0, log.amount1), fields[3:])):
                proven.add((log.block, log.index))
    return proven


def position_account(candidate, block_events, opening, closing, swept=()):
    """Cash collected through the next change at this key, within the same block.

    opening/closing are the (liquidity, tokensOwed0, tokensOwed1) state at
    the parent and at block end. Position balances are fungible within a key.
    """
    mint, burn = candidate.mint, candidate.burn
    events = _ordered(block_events)
    opening = _opening_state(mint, events, opening)
    same_key = [e for e in events if e.block == mint.block and e.position == mint.position]
    changes = [e for e in same_key if e.kind in ("Mint", "Burn") and e.liquidity]
    next_change = next((e.index for e in changes if e.index > burn.index), None)
    collects = [e for e in same_key if e.kind == "Collect" and e.index > mint.index
                and (next_change is None or e.index < next_change)]
    collected = [sum(e.amount0 for e in collects), sum(e.amount1 for e in collects)]
    burns = [e for e in changes if e.kind == "Burn" and mint.index < e.index <= burn.index]
    above_principal = [collected[0] - sum(e.amount0 for e in burns),
                       collected[1] - sum(e.amount1 for e in burns)]

    reasons = []
    if mint.liquidity != sum(e.liquidity for e in burns):
        reasons.append("minted and burned liquidity differ")
    if any(e.kind == "Mint" and mint.index < e.index < burn.index for e in changes):
        reasons.append("additional mint at the same key")
    principal_delta = None
    if not reasons and len(burns) == 1:
        principal_delta = [burn.amount0 - mint.amount0, burn.amount1 - mint.amount1]

    net = sum(_liquidity_delta(e) for e in changes)
    if opening is None and closing is not None:
        # Only liquidity can be reconstructed from the block's edits.
        opening = (closing[0] - net, None, None)
    elif opening is not None and closing is not None and closing[0] != opening[0] + net:
        reasons.append("position liquidity disagrees with block state")
    if opening is None:
        reasons.append("position state unavailable")
    else:
        liquidity, owed0, owed1 = opening
        for e in same_key:
            if e.index >= mint.index:
                break
            if e.kind in ("Mint", "Burn"):
                if liquidity:
                    owed0 = owed1 = None  # This update can credit unobserved fee growth.
                liquidity += _liquidity_delta(e)
            elif e.kind == "Collect":
                if (e.block, e.index) in swept:
                    owed0 = owed1 = 0
                elif owed0 is not None:
                    owed0 -= e.amount0
                    owed1 -= e.amount1
        if owed0 is None:
            reasons.append("opening amounts owed unknown")
        elif liquidity != 0 or owed0 != 0 or owed1 != 0:
            reasons.append("position had prior liquidity or amounts owed")
    if min(above_principal) < 0:
        reasons.append("collections did not cover burned principal in both tokens")
    if not collects:
        reasons.append("no collection in this window")
    fees = None if reasons else above_principal
    if len(burns) > 1:
        reasons.append("principal valuation requires a single burn")
    return dict(collects=collects, collected=collected, collect_less_burn=above_principal,
                principal_delta=principal_delta, fees=fees,
                closing_owed=None if closing is None else list(closing[1:]), reasons=reasons)
