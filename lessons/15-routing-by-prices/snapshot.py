"""Read lesson 11's pool universe at one Ethereum block and screen for depth."""

import json
import os
import re
import time
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

from evidence import EvidenceRpc

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
DATA_DIR = Path(__file__).resolve().parent / "data"

# PF-1, PF-2, PF-21 and PF-22.
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
WEI = 10**18
UNISWAP_FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"
SUSHISWAP_FACTORY = "0xc0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
ZERO_ADDRESS = "0x" + "0" * 40
ALL_PAIRS_LENGTH = "0x574f2ba3"
ALL_PAIRS = "0x1e3dd18b"
TOKEN0 = "0x0dfe1681"
TOKEN1 = "0xd21220a7"
GET_PAIR = "0xe6a43905"
GET_RESERVES = "0x0902f1ac"
AGGREGATE3 = "0x82ad56cb"
MONTH = 30 * 86400
CALLS_PER_REQUEST = 300


class Rpc(EvidenceRpc):
    def __init__(self, url, directory, offline=False):
        super().__init__(url or os.environ.get("RPC_URL") or DEFAULT_RPC_URL, directory, offline)
        self.multicall_batches = 0

    def eth_calls(self, calls, block):
        results = []
        for start in range(0, len(calls), CALLS_PER_REQUEST):
            chunk = calls[start : start + CALLS_PER_REQUEST]
            network_before = self.network_requests
            reply = self.call(
                "eth_call", [{"to": MULTICALL3, "data": encode_aggregate3(chunk)}, hex(block)]
            )
            decoded = decode_aggregate3(reply)
            if len(decoded) != len(chunk) or None in decoded:
                raise RuntimeError(f"Incomplete Multicall3 reply at block {block}")
            results.extend(decoded)
            self.multicall_batches += 1
            if self.network_requests > network_before:
                time.sleep(1)
        return results


def encode_aggregate3(calls):
    """Calldata of Multicall3.aggregate3 for (target, calldata) pairs, each
    allowed to fail. PF-22."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        payload = data[2:]
        size = len(payload) // 2
        padded = payload.ljust(-(-size // 32) * 64, "0")
        tail = word(target) + word(1) + word(96) + word(size) + padded
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    return AGGREGATE3 + word(32) + word(len(calls)) + "".join(heads) + "".join(tails)


def decode_aggregate3(result):
    """The (success, returnData) array of aggregate3 as hex strings, with None
    for a call that failed or returned nothing."""
    data = bytes.fromhex(result[2:])

    def read(position, size):
        if position + size > len(data):
            raise ValueError("Truncated Multicall3 reply")
        return data[position : position + size]

    def number(position):
        return int.from_bytes(read(position, 32), "big")

    array = number(0)
    items = array + 32
    decoded = []
    for index in range(number(array)):
        item = items + number(items + 32 * index)
        payload = item + number(item + 32)
        size = number(payload)
        returned = read(payload + 32, size)
        if number(item) and size:
            decoded.append("0x" + returned.hex())
        else:
            decoded.append(None)
    return decoded


def word(value):
    """A number or an address as one 32-byte ABI word, without 0x."""
    if isinstance(value, str):
        return value[2:].rjust(64, "0")
    return f"{value:064x}"


def address(result):
    if len(result) != 66 or not result.startswith("0x" + "00" * 12):
        raise ValueError("Invalid ABI address")
    return "0x" + result[-40:].lower()


def read_pools(rpc, block):
    """All Sushi pools, their Uniswap V2 twins and the tokens' Uniswap V2 WETH pools."""
    count_word, = rpc.eth_calls([(SUSHISWAP_FACTORY, ALL_PAIRS_LENGTH)], block)
    if len(count_word) != 66:
        raise ValueError("Invalid allPairsLength() reply")
    count = int(count_word, 16)
    sushi = [
        address(result)
        for result in rpc.eth_calls(
            [(SUSHISWAP_FACTORY, ALL_PAIRS + word(index)) for index in range(count)], block
        )
    ]
    sides = rpc.eth_calls([(pair, selector) for pair in sushi for selector in (TOKEN0, TOKEN1)], block)
    pools = {}
    wanted = set()
    for index, pair in enumerate(sushi):
        token0, token1 = map(address, sides[2 * index : 2 * index + 2])
        if token0 == token1:
            raise RuntimeError(f"SushiSwap pair {pair} returned identical token0 and token1")
        pools[pair] = {"address": pair, "venue": "SushiSwap", "token0": token0, "token1": token1}
        wanted.add((token0, token1))
        for token in (token0, token1):
            if token != WETH:
                wanted.add(tuple(sorted((token, WETH))))

    wanted = sorted(wanted)
    found = rpc.eth_calls(
        [(UNISWAP_FACTORY, GET_PAIR + word(token0) + word(token1)) for token0, token1 in wanted], block
    )
    for (token0, token1), result in zip(wanted, found):
        pair = address(result)
        if pair != ZERO_ADDRESS:
            pools[pair] = {"address": pair, "venue": "Uniswap V2", "token0": token0, "token1": token1}

    listed = list(pools.values())
    reserves = rpc.eth_calls([(pool["address"], GET_RESERVES) for pool in listed], block)
    for pool, result in zip(listed, reserves):
        if len(result) != 194:
            raise ValueError(f"Invalid reserve reply for {pool['address']}")
        pool["r0"], pool["r1"], pool["ts"] = (int(result[i : i + 64], 16) for i in (2, 66, 130))
    return count, listed


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temp:
        json.dump(value, temp, separators=(",", ":"))
    Path(temp.name).replace(path)


def finalized_header(rpc):
    header = rpc.call("eth_getBlockByNumber", ["finalized", False])
    if not header or not re.fullmatch(r"0x[0-9a-fA-F]{64}", header.get("hash", "")):
        raise ValueError("Missing finalized block hash")
    return header


def load_snapshot(block=None, data_dir=DATA_DIR, rpc_url=None, offline=False):
    """Rebuild from checked RPC replies, fetching any missing ones when online."""
    selection = None
    selected = None
    if block is None:
        if offline:
            raise ValueError("--offline requires --block to select the recorded evidence")
        data_dir.mkdir(parents=True, exist_ok=True)
        selection = Path(mkdtemp(dir=data_dir, prefix="finalized-")).name
        selected = finalized_header(Rpc(rpc_url, data_dir / selection))
        block = int(selected["number"], 16)
    root = data_dir / f"rpc-{block}"
    rpc = Rpc(rpc_url, root, offline)
    # Remember which finalized selection to check when replaying by height.
    pointer = rpc.directory / f"selection-{rpc.endpoint_sha256}.json"
    if selected is None and pointer.exists():
        name = json.loads(pointer.read_text())
        if not isinstance(name, str) or not re.fullmatch(r"finalized-[a-z0-9_]+", name):
            raise ValueError(f"Invalid finalized selection in {pointer}")
        selected = finalized_header(Rpc(rpc_url, data_dir / name, offline=True))
    if selected is not None:
        if int(selected["number"], 16) != block:
            raise ValueError(f"Wrong finalized selection for block {block}")
        # Separate different hashes at one height, including interrupted reads.
        rpc = Rpc(rpc_url, root / selected["hash"], offline)

    header = rpc.call("eth_getBlockByNumber", [hex(block), False])
    if not header or int(header["number"], 16) != block:
        raise ValueError(f"Missing header for block {block}")
    if selected is not None and selected["hash"] != header["hash"]:
        raise RuntimeError(f"Finalized hash differs from pinned header for block {block} in {rpc.directory}")
    try:
        sushi_count, pools = read_pools(rpc, block)
    except (ValueError, RuntimeError) as error:
        # Raw replies are preserved even when ABI decoding fails.
        message = (f"{error}. Evidence: {rpc.directory}. Rerun to resume, or move the directory aside "
                   "for a fresh capture.")
        raise RuntimeError(message) from error
    confirmed = rpc.call("eth_getBlockByNumber", [hex(block), False], confirm_after_reads=True)
    if not confirmed or int(confirmed["number"], 16) != block or header["hash"] != confirmed["hash"]:
        raise RuntimeError(f"Block {block} changed during the read. "
                           f"Move {rpc.directory} aside before starting a fresh capture.")
    snapshot = {
        "block": block,
        "hash": header["hash"],
        "timestamp": int(header["timestamp"], 16),
        "sushi_count": sushi_count,
        "multicall_batches": rpc.multicall_batches,
        "pools": pools,
    }
    if offline:
        return snapshot
    write_json(data_dir / f"pools-{block}.json", snapshot)
    if selection is not None:
        write_json(pointer, selection)
    return snapshot


def filter_pools(pools, timestamp, min_depth=WEI):
    """Require a recent reserve update and a WETH-denominated reserve floor."""
    if min_depth <= 0:
        raise ValueError("Minimum depth must be positive")
    counts = dict(empty=0, stale=0, shallow=0, unpriced=0)
    recent = []
    marks = {}
    for pool in pools:
        if not pool["r0"] or not pool["r1"]:
            counts["empty"] += 1
            continue
        # PF-20: the pair stores the update timestamp modulo 2**32.
        if (timestamp - pool["ts"]) % 2**32 > MONTH:
            counts["stale"] += 1
            continue
        recent.append(pool)
        for side in (0, 1):
            if pool[f"token{side}"] == WETH:
                token = pool[f"token{1 - side}"]
                weth = pool[f"r{side}"]
                other = pool[f"r{1 - side}"]
                if weth >= min_depth and (token not in marks or weth > marks[token][0]):
                    marks[token] = (weth, other)

    kept = []
    for pool in recent:
        tokens = (pool["token0"], pool["token1"])
        if WETH in tokens:
            deep = pool[f"r{tokens.index(WETH)}"] >= min_depth
        elif all(token in marks for token in tokens):
            # Smallest token units cancel. Compare fractions by cross multiplication.
            deep = all(
                pool[f"r{i}"] * marks[token][0] >= min_depth * marks[token][1]
                for i, token in enumerate(tokens)
            )
        else:
            counts["unpriced"] += 1
            continue
        if deep:
            kept.append(pool)
        else:
            counts["shallow"] += 1
    return kept, counts
