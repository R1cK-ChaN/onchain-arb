"""Pin a finalized Ethereum window and read six V2 pools and closing receipts."""

from collections import defaultdict
from pathlib import Path
from time import time_ns

from evidence import Evidence

RPC_URL = "https://rpc.mevblocker.io"
CHECK_RPC = "https://eth.drpc.org"
DATA = Path(__file__).resolve().parent / "data"
FIRST, LAST = 16_805_500, 16_805_999
END_HASH = "0x8b7a9ef6672fe249e8730e765709640f53a7778c4d753426f03e2576b8d1fa27"

# PF-1, PF-25, PF-76. The comparison uses the same three tokens in every run.
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
TOKENS = {
    "USDC": "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48",
    "USDT": "0xdac17f958d2ee523a2206206994597c13d831ec7",
    "DAI": "0x6b175474e89094c44da98b954eedeac495271d0f",
}
FACTORIES = {  # PF-2
    "Uniswap V2": "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f",
    "SushiSwap": "0xc0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac",
}
USDC_POOLS = {  # PF-103
    "Uniswap V2": "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc",
    "SushiSwap": "0x397ff1542f962076d0bfe58ea045ffa2d347aca0",
}
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
SYNC_TOPIC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
SWAP_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"

GET_PAIR, TOKEN0, TOKEN1, RESERVES = "e6a43905", "0dfe1681", "d21220a7", "0902f1ac"
MIN_WETH = 100 * 10**18
LOG_FIELDS = ("blockNumber", "blockHash", "transactionHash", "transactionIndex",
              "logIndex", "address", "topics", "data")


def normalize_hex(value):
    if isinstance(value, dict):
        return {key: normalize_hex(item) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize_hex(item) for item in value]
    if isinstance(value, str) and value.startswith(("0x", "0X")):
        return value.lower()
    return value


def word(value):
    return f"{int(value, 16) if isinstance(value, str) else value:064x}"


def multicall(calls, block_hash, rpc):
    """ABI encode PF-22 aggregate3 with allowFailure=false for every read."""
    offsets, tuples = [], []
    offset = 32 * len(calls)
    for target, payload in calls:
        offsets.append(word(offset))
        size = len(payload) // 2
        padded = payload.ljust(64 * ((size + 31) // 32), "0")
        tail = word(target) + word(0) + word(96) + word(size) + padded
        tuples.append(tail)
        offset += len(tail) // 2
    data = "0x82ad56cb" + word(32) + word(len(calls)) + "".join(offsets + tuples)
    result, = rpc([("eth_call", [{"to": MULTICALL3, "data": data},
                                  {"blockHash": block_hash, "requireCanonical": True}])], RPC_URL)
    return decode_multicall(result, len(calls))


def decode_multicall(result, count):
    data = bytes.fromhex(result.removeprefix("0x"))

    def number(pos):
        if pos < 0 or pos + 32 > len(data):
            raise ValueError("truncated Multicall3 word")
        return int.from_bytes(data[pos:pos + 32], "big")

    if number(0) != 32 or number(32) != count:
        raise ValueError("wrong Multicall3 result count")
    outputs = []
    next_item = 64 + 32 * count
    for i in range(count):
        item = 64 + number(64 + 32 * i)
        if item != next_item:
            raise ValueError("unexpected Multicall3 item offset")
        if number(item) != 1 or number(item + 32) != 64:
            raise ValueError("failed Multicall3 read")
        size = number(item + 64)
        next_item = item + 96 + (size + 31) // 32 * 32
        if next_item > len(data):
            raise ValueError("truncated Multicall3 value")
        outputs.append(data[item + 96:item + 96 + size])
    return outputs


def address(data):
    if len(data) != 32 or any(data[:12]) or not any(data[12:]):
        raise ValueError("missing pool or malformed address")
    return "0x" + data[12:].hex()


def reserves(data):
    if len(data) != 96:
        raise ValueError("malformed getReserves reply")
    values = [int.from_bytes(data[i:i + 32], "big") for i in (0, 32)]
    if max(values) >= 2**112:
        raise ValueError("reserve out of range")
    return values


def check_pools(pools):
    """Check the six decoded pool records before using their reserve units."""
    remaining = {(symbol, venue) for symbol in TOKENS for venue in FACTORIES}
    for address_key, pool in pools.items():
        symbol, venue = pool["symbol"], pool["venue"]
        if (symbol, venue) not in remaining:
            raise ValueError(f"unexpected or duplicate pool for {symbol} on {venue}")
        remaining.remove((symbol, venue))
        if [pool["token0"], pool["token1"]] != sorted((WETH, TOKENS[symbol])):
            raise ValueError(f"token getters disagree with {symbol} factory lookup or token order")
        if symbol == "USDC" and address_key != USDC_POOLS[venue]:
            raise ValueError("WETH/USDC factory result differs from PF-103")
        for values in (pool["initial"], pool["final"]):
            if len(values) != 2 or any(type(value) is not int or not 0 <= value < 2**112 for value in values):
                raise ValueError("reserve out of range")
        start = pool["initial"]
        weth_reserve = start[0] if pool["token0"] == WETH else start[1]
        if not min(start) or weth_reserve < MIN_WETH:
            raise ValueError(f"{venue} WETH/{symbol} fails the 100 WETH opening depth screen")
    if remaining:
        raise ValueError("missing tracked pools")


def get_pools(parent_hash, last_hash, rpc):
    specs = [(symbol, venue) for symbol in TOKENS for venue in FACTORIES]
    calls = [(FACTORIES[v], GET_PAIR + word(WETH) + word(TOKENS[s])) for s, v in specs]
    pairs = [address(raw) for raw in multicall(calls, parent_hash, rpc)]
    if len(set(pairs)) != len(specs):
        raise ValueError("factories returned duplicate pool addresses")
    getters = [(pool, selector) for pool in pairs for selector in (TOKEN0, TOKEN1, RESERVES)]
    initial = multicall(getters, parent_hash, rpc)
    final = multicall([(pool, RESERVES) for pool in pairs], last_hash, rpc)
    pools = {}
    for i, ((symbol, venue), pool) in enumerate(zip(specs, pairs, strict=True)):
        offset = 3 * i
        token0, token1 = map(address, initial[offset:offset + 2])
        pools[pool] = {"symbol": symbol, "venue": venue, "token0": token0, "token1": token1,
                       "initial": reserves(initial[offset + 2]), "final": reserves(final[i])}
    check_pools(pools)
    return pools


def header(value, expected=None):
    if not value:
        raise ValueError("missing block header")
    height = int(value["number"], 16)
    if expected is not None and height != expected:
        raise ValueError("RPC returned the wrong block height")
    return {"number": height, "hash": value["hash"], "parentHash": value["parentHash"],
            "timestamp": int(value["timestamp"], 16)}


def get_logs(first, last, pools, url, rpc):
    logs = []
    for start in range(first, last + 1, 100):
        stop = min(start + 99, last)
        query = {"fromBlock": hex(start), "toBlock": hex(stop), "address": list(pools),
                 "topics": [[SYNC_TOPIC, SWAP_TOPIC]]}
        batch, = rpc([("eth_getLogs", [query])], url)
        if not isinstance(batch, list):
            raise ValueError("missing getLogs result")
        for event in batch:
            if (event.get("removed") or event["address"].lower() not in pools
                    or event["topics"][0].lower() not in (SYNC_TOPIC, SWAP_TOPIC)
                    or not start <= int(event["blockNumber"], 16) <= stop):
                raise ValueError("log does not match the requested window, pools and topics")
            logs.append({k: event[k] for k in LOG_FIELDS})
    logs.sort(key=lambda e: (int(e["blockNumber"], 16), int(e["logIndex"], 16)))
    positions = {(int(e["blockNumber"], 16), int(e["logIndex"], 16)) for e in logs}
    if len(positions) != len(logs):
        raise ValueError("duplicate log position")
    return logs


def check_headers(headers, first, last):
    for name, number in (("parent", first - 1), ("first", first), ("last", last)):
        if headers[name]["number"] != number:
            raise ValueError("headers do not cover the requested range")
    if headers["finalized"]["number"] < last:
        raise ValueError("window extends past the finalized head")
    by_height = {}
    for h in headers.values():
        for height, field in ((h["number"], "hash"), (h["number"] - 1, "parentHash")):
            block_hash = h[field].lower()
            if by_height.setdefault(height, block_hash) != block_hash:
                raise ValueError(f"conflicting header hashes at {height}")
    if (first, last) == (FIRST, LAST) and by_height[last] != END_HASH:
        raise ValueError("sample end hash differs from the published observation")
    return by_height


def window_directory(first, last):
    return DATA / f"raw-{first}-{last}"


def read_headers(first, last, rpc, group):
    heights = {"parent": first - 1, "first": first, "last": last, "finalized": None}
    calls = [("eth_getBlockByNumber", [hex(n) if n is not None else "finalized", False])
             for n in heights.values()]
    chain_id, *blocks = rpc([("eth_chainId", []), *calls], RPC_URL, group=group)
    if int(chain_id, 16) != 1:
        raise ValueError("expected Ethereum mainnet")
    return {k: header(b, heights[k]) for k, b in zip(heights, blocks, strict=True)}


def recheck_headers(directory, first, last, offline):
    checks = directory / "boundary-checks"
    latest = max(checks.glob("check-*"), default=None)
    if latest is not None:
        try:
            recorded = read_headers(first, last, Evidence(latest, True).rpc, "closing-headers")
        except FileNotFoundError:
            # Resume the recorded retry sequence, including its outstanding delay.
            if offline:
                raise
            return read_headers(first, last, Evidence(latest, False).rpc, "closing-headers")
        if offline:
            return recorded
    elif offline:
        raise FileNotFoundError(f"missing boundary header recheck in {checks}")
    # A complete earlier observation stays on disk when a new one is taken.
    fresh = checks / f"check-{time_ns()}"
    return read_headers(first, last, Evidence(fresh, False).rpc, "closing-headers")


def load_window(first=FIRST, last=LAST, offline=False):
    if not 0 < first <= last:
        raise ValueError("expected 0 < first <= last")
    directory = window_directory(first, last)
    rpc = Evidence(directory, offline).rpc
    headers = read_headers(first, last, rpc, "opening-headers")
    block_hashes = check_headers(headers, first, last)
    pools = get_pools(headers["parent"]["hash"], headers["last"]["hash"], rpc)
    logs = get_logs(first, last, pools, RPC_URL, rpc)
    other_logs = get_logs(first, last, pools, CHECK_RPC, rpc)
    if normalize_hex(logs) != normalize_hex(other_logs):
        raise ValueError("providers disagree on window logs")
    for log in logs:
        height = int(log["blockNumber"], 16)
        block_hash = log["blockHash"].lower()
        if block_hashes.setdefault(height, block_hash) != block_hash:
            raise ValueError(f"conflicting hashes at {height}")

    checked = recheck_headers(directory, first, last, offline)
    check_headers(checked, first, last)
    for key in ("parent", "first", "last"):
        if normalize_hex(headers[key]) != normalize_hex(checked[key]):
            raise ValueError(f"{key} boundary header changed during log collection")
    return {"first": first, "last": last, "headers": headers, "pools": pools, "logs": logs}


def receipt_record(receipt):
    if not receipt:
        raise ValueError("missing receipt")
    fields = ("transactionHash", "blockHash", "blockNumber", "transactionIndex", "from", "to", "status")
    record = {k: receipt[k] for k in fields}
    record["logs"] = [
        {k: event[k] for k in LOG_FIELDS} | {"removed": event.get("removed")}
        for event in receipt["logs"]
    ]
    return record


def check_receipt_bloom(receipt):
    if not receipt:
        raise ValueError("missing receipt")
    bloom, logs = receipt.get("logsBloom"), receipt.get("logs")
    if not isinstance(bloom, str) or not isinstance(logs, list) or bool(int(bloom, 16)) != bool(logs):
        raise ValueError("receipt bloom disagrees with logs")


def checked_receipt(tx_hash, receipt, expected, pools):
    if not receipt or receipt["transactionHash"].lower() != tx_hash.lower() or int(receipt["status"], 16) != 1:
        raise ValueError(f"missing or unsuccessful receipt for {tx_hash}")
    check_receipt_bloom(receipt)
    for key in ("blockHash", "blockNumber", "transactionIndex"):
        if any(e[key].lower() != receipt[key].lower() for e in expected):
            raise ValueError(f"wrong {key} in receipt for {tx_hash}")
    watched = []
    previous_log_index = None
    for event in receipt["logs"]:
        log_index = int(event["logIndex"], 16)
        if previous_log_index is not None and log_index != previous_log_index + 1:
            raise ValueError(f"nonconsecutive log indices in receipt for {tx_hash}")
        previous_log_index = log_index
        if event.get("removed") or any(event[k].lower() != receipt[k].lower() for k in
                                       ("blockHash", "blockNumber", "transactionIndex", "transactionHash")):
            raise ValueError(f"wrong log identity in receipt for {tx_hash}")
        if (event["address"].lower() in pools and event["topics"]
                and event["topics"][0].lower() in (SYNC_TOPIC, SWAP_TOPIC)):
            watched.append({k: event[k] for k in LOG_FIELDS})
    if normalize_hex(watched) != normalize_hex(expected):
        raise ValueError(f"receipt and getLogs disagree on watched logs in {tx_hash}")
    return receipt


def load_receipts(window, hashes, offline=False):
    """Read full receipts only for transactions used by attribution."""
    hashes = {h.lower() for h in hashes}
    expected = defaultdict(list)
    for event in window["logs"]:
        tx_hash = event["transactionHash"].lower()
        if tx_hash in hashes:
            expected[tx_hash].append(event)
    if hashes != expected.keys():
        raise ValueError("receipt requested outside this window's watched transactions")
    rpc = Evidence(window_directory(window["first"], window["last"]), offline).rpc
    result = {}
    ordered = sorted(hashes)
    for start in range(0, len(ordered), 2):
        chunk = ordered[start:start + 2]
        calls = [("eth_getTransactionReceipt", [h]) for h in chunk]
        primary = rpc(calls, RPC_URL)
        secondary = rpc(calls, CHECK_RPC)
        for h, reply, other in zip(chunk, primary, secondary, strict=True):
            check_receipt_bloom(other)
            if normalize_hex(receipt_record(reply)) != normalize_hex(receipt_record(other)):
                raise ValueError(f"providers disagree on receipt {h}")
            result[h] = checked_receipt(h, reply, expected[h], window["pools"])
    return result
