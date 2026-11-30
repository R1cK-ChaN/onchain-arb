"""Read complete block receipts and resolve swap emitters on Ethereum mainnet."""

import gzip
import http.client
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

from detect import SWAP_TOPICS

RPC_URL = "https://ethereum-rpc.publicnode.com"
STATE_URL = "https://eth.drpc.org"
DATA = Path(__file__).resolve().parent / "data"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
TOKEN_SELECTORS = ("0dfe1681", "d21220a7")  # token0(), token1()
POOLS_PER_CALL = 64


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
    if not header:
        return delay
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return delay
    return max(delay, seconds)


def rpc_batch(calls, url=RPC_URL):
    """Send one small JSON-RPC batch. Return replies in request order."""
    messages = [
        {"jsonrpc": "2.0", "method": method, "params": params, "id": i}
        for i, (method, params) in enumerate(calls, start=1)
    ]
    request = urllib.request.Request(
        url,
        data=json.dumps(messages if len(messages) > 1 else messages[0]).encode(),
        headers={
            "Content-Type": "application/json",
            "Accept-Encoding": "gzip",
            "User-Agent": "lesson-21-receipt-census",
        },
    )
    for attempt in range(5):
        time.sleep(0.3)
        retry_after = None
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                body = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            replies = json.loads(body)
            if isinstance(replies, dict):
                replies = [replies]
            for reply in replies:
                if "error" in reply:
                    error = reply["error"]
                    # Rate limits can arrive as JSON-RPC errors with HTTP 200.
                    detail = str(error).lower()
                    if any(s in detail for s in ("too many requests", "rate limit", "429")):
                        raise OSError(str(error))
                    raise RuntimeError(f"RPC error: {error}")
            by_id = {r["id"]: r["result"] for r in replies}
            if len(replies) != len(calls) or set(by_id) != set(range(1, len(calls) + 1)):
                raise RuntimeError("incomplete JSON-RPC batch")
            return [by_id[i] for i in range(1, len(calls) + 1)]
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(f"RPC returned HTTP {error.code}") from error
            retry_after = error.headers.get("Retry-After")
            reason = f"HTTP {error.code}"
        except (OSError, http.client.IncompleteRead, EOFError, json.JSONDecodeError) as error:
            reason = str(error)
        if attempt == 4:
            raise RuntimeError(f"RPC retries exhausted: {reason}")
        time.sleep(retry_delay(retry_after, attempt))


def save_cache(path, value):
    """Publish a complete compressed snapshot; an interrupted write is invisible."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
    try:
        with gzip.open(name, "wt", encoding="utf-8", compresslevel=2) as out:
            json.dump(value, out, separators=(",", ":"))
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read_cache(path):
    with gzip.open(path, "rt", encoding="utf-8") as snapshot:
        return json.load(snapshot)


def finalized_head():
    header, = rpc_batch([("eth_getBlockByNumber", ["finalized", False])])
    if not header:
        raise ValueError("RPC did not return a finalized block")
    return int(header["number"], 16), header["hash"]


def check_final_log(height, hashes, receipts):
    """Find the last nonempty receipt independently, starting at the header's last hash."""
    end = len(hashes)
    batch_size = 1
    identity = ("blockHash", "blockNumber", "transactionHash", "transactionIndex")
    while end:
        start = max(0, end - batch_size)
        indices = range(end - 1, start - 1, -1)
        replies = rpc_batch([("eth_getTransactionReceipt", [hashes[i]]) for i in indices])
        for i, reference in zip(indices, replies, strict=True):
            receipt = receipts[i]
            if not reference or any(reference.get(k) != receipt[k] for k in identity):
                raise ValueError(f"wrong separate receipt for the final log check at {height}, index {i}")
            logs = reference.get("logs")
            if not isinstance(logs, list) or len(logs) != len(receipt["logs"]):
                raise ValueError(f"final log count disagrees at {height}, index {i}")
            if logs:
                last = receipt["logs"][-1]
                if any(logs[-1].get(k) != last[k] for k in (*identity, "logIndex")):
                    raise ValueError(f"final log does not match the separate receipt at {height}")
                return
        # Only read a batch if the block ends in transactions with no logs.
        end = start
        batch_size = 8


def compact_block(height, header, receipts):
    """Match every receipt and log to its block before filtering on swap topics."""
    if not header or int(header["number"], 16) != height or not isinstance(receipts, list):
        raise ValueError(f"missing block or receipts at {height}")
    block_hash = header["hash"]
    hashes = header["transactions"]
    if len(hashes) != len(receipts) or len(set(hashes)) != len(hashes):
        raise ValueError(f"incomplete or duplicate transaction list at {height}")
    kept = []
    next_log = 0
    block_bloom = 0
    ordered = sorted(receipts, key=lambda r: int(r["transactionIndex"], 16))
    for index, receipt in enumerate(ordered):
        if (
            int(receipt["transactionIndex"], 16) != index
            or receipt["transactionHash"] != hashes[index]
            or receipt["blockHash"] != block_hash
            or int(receipt["blockNumber"], 16) != height
        ):
            raise ValueError(f"receipt does not match block {height}, index {index}")
        fields = ("transactionHash", "transactionIndex", "status", "from", "to",
                  "gasUsed", "effectiveGasPrice")
        item = {key: receipt[key] for key in fields}
        item["logs"] = []
        bloom = int(receipt["logsBloom"], 16)
        if bool(bloom) != bool(receipt["logs"]):
            raise ValueError(f"receipt bloom disagrees with logs at {height}, index {index}")
        block_bloom |= bloom
        for log in receipt["logs"]:
            if (
                log.get("removed", False)
                or int(log["logIndex"], 16) != next_log
                or log["transactionHash"] != hashes[index]
                or int(log["transactionIndex"], 16) != index
                or log["blockHash"] != block_hash
                or int(log["blockNumber"], 16) != height
            ):
                raise ValueError(f"log does not match block {height}, index {index}")
            next_log += 1
            if log["topics"] and log["topics"][0].lower() in SWAP_TOPICS:
                item["logs"].append({k: log[k] for k in ("address", "topics", "data", "logIndex")})
        kept.append(item)
    if block_bloom != int(header["logsBloom"], 16):
        raise ValueError(f"receipt blooms disagree with the block bloom at {height}")
    if block_bloom:
        # Consecutive log indices alone cannot reveal a missing suffix (PF-179).
        check_final_log(height, hashes, ordered)
    return {
        "number": height, "hash": block_hash, "parentHash": header["parentHash"],
        "timestamp": int(header["timestamp"], 16), "receipts": kept,
    }


def get_block(height, offline=False):
    # Earlier snapshots did not independently locate the block's final log.
    path = DATA / "blocks-v3" / f"block-{height}.json.gz"
    if offline:
        if not path.exists():
            raise FileNotFoundError(f"no checked receipt cache for block {height}; run online first")
        return read_cache(path)
    read_header = ("eth_getBlockByNumber", [hex(height), False])
    read_receipts = ("eth_getBlockReceipts", [hex(height)])
    if path.exists():
        header, = rpc_batch([read_header])
        if not header or int(header["number"], 16) != height:
            raise ValueError(f"missing header at {height}")
        cached = read_cache(path)
        if cached["hash"] == header["hash"]:
            return cached
        receipts, = rpc_batch([read_receipts])
    else:
        header, receipts = rpc_batch([read_header, read_receipts])
    block = compact_block(height, header, receipts)
    save_cache(path, block)
    return block


def encode_pool_calls(pools):
    """Encode the token0/token1 getter calls with allowFailure set (PF-22)."""
    # Each tuple contains five words: target, allowFailure, offset, length, selector.
    calls = [(address, selector) for address in pools for selector in TOKEN_SELECTORS]
    heads, tails = [], []
    for i, (address, selector) in enumerate(calls):
        heads.append(f"{32 * len(calls) + 160 * i:064x}")
        params = (int(address, 16), 1, 96, 4)
        tails.append("".join(f"{n:064x}" for n in params) + selector.ljust(64, "0"))
    return "0x82ad56cb" + f"{32:064x}{len(calls):064x}" + "".join(heads + tails)


def decode_pool_calls(result, count):
    data = bytes.fromhex(result.removeprefix("0x"))

    def word(offset):
        if offset < 0 or offset + 32 > len(data):
            raise ValueError("truncated Multicall3 result")
        return int.from_bytes(data[offset:offset + 32], "big")

    if word(0) != 32 or word(32) != count:
        raise ValueError("wrong Multicall3 result count")
    addresses = []
    for i in range(count):
        item = 64 + word(64 + i * 32)
        success = word(item)
        payload = item + word(item + 32)
        size = word(payload)
        if success not in (0, 1) or payload + 32 + size > len(data):
            raise ValueError("invalid Multicall3 return data")
        address = word(payload + 32) if success and size == 32 else 0
        addresses.append(f"0x{address:040x}" if 0 < address < 2**160 else None)
    return addresses


def get_pairs(height, block_hash, pools, offline=False):
    """Map emitters to token pairs at this exact block. None means unusable getters."""
    pools = {address.lower() for address in pools}
    if not pools:
        return {}
    path = DATA / f"pairs-{height}-{block_hash}.json.gz"
    cached = read_cache(path) if path.exists() else {}
    missing = sorted(pools - cached.keys())
    if missing and offline:
        raise FileNotFoundError(f"no cached token getters for {len(missing)} pools at {height}")
    for start in range(0, len(missing), POOLS_PER_CALL):
        chunk = missing[start:start + POOLS_PER_CALL]
        call = {"to": MULTICALL3, "data": encode_pool_calls(chunk)}
        state = {"blockHash": block_hash, "requireCanonical": True}
        result, = rpc_batch([("eth_call", [call, state])], STATE_URL)
        addresses = decode_pool_calls(result, 2 * len(chunk))
        for pool, token0, token1 in zip(chunk, addresses[::2], addresses[1::2]):
            cached[pool] = [token0, token1] if token0 and token1 and token0 != token1 else None
    if missing:
        save_cache(path, cached)
    return {pool: tuple(cached[pool]) if cached[pool] else None for pool in pools}
