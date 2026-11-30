"""Pin a finalized Ethereum window and read six V2 pools and closing receipts."""

import gzip
import hashlib
import http.client
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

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
RECEIPT_CHECK = "drpc_receipt_v2_sha256"  # Includes each log's removal flag.


def rpc(calls, url=RPC_URL):
    """Send a small batch. Retry throttling and transient transport errors."""
    messages = [
        {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
        for i, (method, params) in enumerate(calls, 1)
    ]
    request = urllib.request.Request(
        url, data=json.dumps(messages[0] if len(messages) == 1 else messages).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "lesson35"},
    )
    for attempt in range(5):
        time.sleep(0.3)
        wait = 2 ** (attempt + 1)
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                replies = json.load(response)
            if isinstance(replies, dict):
                replies = [replies]
            for item in replies:
                if "error" in item:
                    detail = str(item["error"])
                    if any(x in detail.lower() for x in ("rate limit", "too many requests", "429")):
                        raise OSError(detail)
                    raise ValueError(f"RPC error: {detail}")
            by_id = {r["id"]: r["result"] for r in replies}
            if len(replies) != len(calls) or set(by_id) != set(range(1, len(calls) + 1)):
                raise ValueError("incomplete or duplicate JSON-RPC batch")
            return [by_id[m["id"]] for m in messages]
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(f"RPC returned HTTP {error.code} on {url}") from error
            delay = error.headers.get("Retry-After", "")
            wait = max(wait, int(delay)) if delay.isdecimal() else wait
            reason = f"HTTP {error.code}"
        except (OSError, http.client.IncompleteRead, json.JSONDecodeError) as error:
            reason = str(error)
        if attempt == 4:
            raise RuntimeError(f"RPC retries exhausted: {reason}")
        time.sleep(wait)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
    try:
        with gzip.open(name, "wt", encoding="utf-8") as stream:
            json.dump(data, stream, separators=(",", ":"))
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read(path):
    if not path.is_file():
        raise FileNotFoundError(f"missing {path.name}; run once online to populate data/")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def digest(value):
    """Keep the independent provider's result compact for offline comparisons."""
    serialized = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def check_digest(actual, expected, label):
    if not expected:
        raise ValueError(f"missing independent check for {label}; run once online")
    if actual != expected:
        raise ValueError(f"providers disagree on {label}")


def word(value):
    return f"{int(value, 16) if isinstance(value, str) else value:064x}"


def multicall(calls, block_hash):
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
                                  {"blockHash": block_hash, "requireCanonical": True}])])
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
    for i in range(count):
        item = 64 + number(64 + 32 * i)
        if number(item) != 1 or number(item + 32) != 64:
            raise ValueError("failed Multicall3 read")
        size = number(item + 64)
        payload = data[item + 96:item + 96 + size]
        if len(payload) != size:
            raise ValueError("truncated Multicall3 value")
        outputs.append(payload)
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


def get_pools(parent_hash, last_hash):
    specs = [(symbol, venue) for symbol in TOKENS for venue in FACTORIES]
    calls = [(FACTORIES[v], GET_PAIR + word(WETH) + word(TOKENS[s])) for s, v in specs]
    pairs = [address(raw) for raw in multicall(calls, parent_hash)]
    if len(set(pairs)) != len(specs):
        raise ValueError("factories returned duplicate pool addresses")
    getters = [(pool, selector) for pool in pairs for selector in (TOKEN0, TOKEN1, RESERVES)]
    initial = multicall(getters, parent_hash)
    final = multicall([(pool, RESERVES) for pool in pairs], last_hash)
    pools = {}
    for i, ((symbol, venue), pool) in enumerate(zip(specs, pairs, strict=True)):
        if symbol == "USDC" and pool != USDC_POOLS[venue]:
            raise ValueError("WETH/USDC factory result differs from PF-103")
        offset = 3 * i
        token0, token1 = map(address, initial[offset:offset + 2])
        if {token0, token1} != {WETH, TOKENS[symbol]}:
            raise ValueError(f"token getters disagree with {symbol} factory lookup")
        start = reserves(initial[offset + 2])
        weth_reserve = start[0] if token0 == WETH else start[1]
        if not min(start) or weth_reserve < MIN_WETH:
            raise ValueError(f"{venue} WETH/{symbol} fails the 100 WETH opening depth screen")
        pools[pool] = {"symbol": symbol, "venue": venue, "token0": token0, "token1": token1,
                       "initial": start, "final": reserves(final[i])}
    return pools


def header(value, expected=None):
    if not value:
        raise ValueError("missing block header")
    height = int(value["number"], 16)
    if expected is not None and height != expected:
        raise ValueError("RPC returned the wrong block height")
    return {"number": height, "hash": value["hash"], "parentHash": value["parentHash"],
            "timestamp": int(value["timestamp"], 16)}


def get_logs(first, last, pools, url=RPC_URL):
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
        if by_height.setdefault(h["number"], h["hash"]) != h["hash"]:
            raise ValueError("conflicting headers at the same height")
    for h in headers.values():
        if by_height.get(h["number"] - 1, h["parentHash"]) != h["parentHash"]:
            raise ValueError("consecutive headers disagree")
    if (first, last) == (FIRST, LAST) and headers["last"]["hash"] != END_HASH:
        raise ValueError("sample end hash differs from the published observation")


def load_window(first=FIRST, last=LAST, offline=False):
    if not 0 < first <= last:
        raise ValueError("expected 0 < first <= last")
    path = DATA / f"window-{first}-{last}.json.gz"
    cached = read(path) if offline or path.is_file() else None
    result = cached
    if not offline:
        heights = {"parent": first - 1, "first": first, "last": last, "finalized": None}
        calls = [("eth_getBlockByNumber", [hex(n) if n is not None else "finalized", False])
                 for n in heights.values()]
        chain_id, *blocks = rpc([("eth_chainId", []), *calls])
        if int(chain_id, 16) != 1:
            raise ValueError("expected Ethereum mainnet")
        headers = {k: header(b, heights[k]) for k, b in zip(heights, blocks, strict=True)}
        check_headers(headers, first, last)
        # Only reuse a snapshot if its numbered headers still match the chain.
        if (not cached or "drpc_logs_sha256" not in cached
                or any(cached["headers"][k]["hash"] != headers[k]["hash"]
                       for k in ("parent", "first", "last"))):
            pools = get_pools(headers["parent"]["hash"], headers["last"]["hash"])
            result = {"first": first, "last": last, "headers": headers, "pools": pools,
                      "logs": get_logs(first, last, pools),
                      "drpc_logs_sha256": digest(get_logs(first, last, pools, CHECK_RPC))}
    headers = result["headers"]
    check_headers(headers, first, last)
    if result["first"] != first or result["last"] != last:
        raise ValueError("cached window does not match requested bounds")
    check_digest(digest(result["logs"]), result.get("drpc_logs_sha256"), "window logs")
    # Compare hashes where logs repeat a height and at the two known boundary heights.
    block_hashes = {h["number"]: h["hash"] for h in headers.values()}
    for log in result["logs"]:
        height = int(log["blockNumber"], 16)
        if block_hashes.setdefault(height, log["blockHash"]) != log["blockHash"]:
            raise ValueError(f"conflicting hashes at {height}")
    if result is not cached:
        save(path, result)
    return result


def receipt_digest(receipt):
    if not receipt:
        raise ValueError("missing receipt")
    fields = ("transactionHash", "blockHash", "blockNumber", "transactionIndex", "from", "to", "status")
    record = {k: receipt[k] for k in fields}
    record["logs"] = [
        {k: event[k] for k in LOG_FIELDS} | {"removed": event.get("removed")}
        for event in receipt["logs"]
    ]
    return digest(record)


def checked_receipt(tx_hash, receipt, expected, pools):
    if not receipt or receipt["transactionHash"].lower() != tx_hash or int(receipt["status"], 16) != 1:
        raise ValueError(f"missing or unsuccessful receipt for {tx_hash}")
    check_digest(receipt_digest(receipt), receipt.get(RECEIPT_CHECK), f"receipt {tx_hash}")
    for key in ("blockHash", "blockNumber", "transactionIndex"):
        if any(e[key] != receipt[key] for e in expected):
            raise ValueError(f"wrong {key} in receipt for {tx_hash}")
    watched = []
    previous_log_index = None
    for event in receipt["logs"]:
        log_index = int(event["logIndex"], 16)
        if previous_log_index is not None and log_index != previous_log_index + 1:
            raise ValueError(f"nonconsecutive log indices in receipt for {tx_hash}")
        previous_log_index = log_index
        if event.get("removed") or any(event[k] != receipt[k] for k in
                                       ("blockHash", "blockNumber", "transactionIndex", "transactionHash")):
            raise ValueError(f"wrong log identity in receipt for {tx_hash}")
        if (event["address"].lower() in pools and event["topics"]
                and event["topics"][0].lower() in (SYNC_TOPIC, SWAP_TOPIC)):
            watched.append({k: event[k] for k in LOG_FIELDS})
    if watched != expected:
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
    result, missing = {}, []
    paths = {h: DATA / "receipts" / f"{h}.json.gz" for h in hashes}
    for h in sorted(hashes):
        if offline or paths[h].is_file():
            cached = read(paths[h])
            if offline or RECEIPT_CHECK in cached:
                result[h] = checked_receipt(h, cached, expected[h], window["pools"])
                continue
        missing.append(h)
    for start in range(0, len(missing), 2):
        chunk = missing[start:start + 2]
        calls = [("eth_getTransactionReceipt", [h]) for h in chunk]
        replies = rpc(calls)
        checks = rpc(calls, CHECK_RPC)
        for h, reply, check in zip(chunk, replies, checks, strict=True):
            if not reply:
                raise ValueError(f"missing receipt for {h}")
            reply = {**reply, RECEIPT_CHECK: receipt_digest(check)}
            result[h] = checked_receipt(h, reply, expected[h], window["pools"])
            save(paths[h], reply)
    return result
