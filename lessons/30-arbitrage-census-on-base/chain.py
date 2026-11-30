"""Read complete Base receipts and cache the finalized range for offline replay."""

import gzip
import http.client
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
RPC_URL = "https://mainnet.base.org"  # PF-63
CHAIN_ID = 8453
BLOCK_BATCH = 4
JOVIAN = 1_764_691_201  # Base mainnet activation, PF-64.
DENIM = 1_793_901_600  # Base mainnet activation, PF-66.
CACHE_VERSION = "receipts-v3"  # Check the bloom of every separate tail receipt.


def rpc_batch(calls, url=RPC_URL):
    """Issue one paced JSON-RPC batch. Match unordered replies by request ID."""
    messages = [
        {"id": i, "method": method, "params": params, "jsonrpc": "2.0"}
        for i, (method, params) in enumerate(calls, 1)
    ]
    request = urllib.request.Request(
        url, data=json.dumps(messages if len(messages) > 1 else messages[0]).encode(),
        headers={"Content-Type": "application/json", "Accept-Encoding": "gzip",
                 "User-Agent": "onchain-arb-lesson-30"},
    )
    for attempt in range(5):
        time.sleep(0.3)
        delay = 2 ** (attempt + 1)
        try:
            with urllib.request.urlopen(request, timeout=45) as stream:
                body = stream.read()
                if stream.headers.get("Content-Encoding", "").lower() == "gzip":
                    body = gzip.decompress(body)
            replies = json.loads(body)
            if isinstance(replies, dict):
                replies = [replies]
            for reply in replies:
                if "error" in reply:
                    detail = str(reply["error"])
                    if any(word in detail.lower() for word in ("rate limit", "too many requests", "429")):
                        raise OSError(detail)
                    raise RuntimeError(f"RPC error: {detail}")
            by_id = {r["id"]: r["result"] for r in replies}
            if len(replies) != len(calls) or by_id.keys() != set(range(1, len(calls) + 1)):
                raise ValueError("incomplete JSON-RPC batch")
            return [by_id[i] for i in range(1, len(calls) + 1)]
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504):
                raise
            retry = error.headers.get("Retry-After", "")
            if retry.isdecimal():
                delay = max(delay, int(retry))
            elif retry:
                try:
                    delay = max(delay, parsedate_to_datetime(retry).timestamp() - time.time())
                except (ValueError, TypeError, OverflowError):
                    pass
            reason = f"HTTP {error.code}"
        except (OSError, http.client.IncompleteRead, EOFError, json.JSONDecodeError) as error:
            reason = str(error)
        if attempt == 4:
            raise RuntimeError(f"RPC retries exhausted: {reason}")
        time.sleep(delay)


def save_cache(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
    try:
        with gzip.open(name, "wt", encoding="utf-8", compresslevel=2) as handle:
            json.dump(value, handle, separators=(",", ":"))
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def read_cache(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def header_identity(header, number=None):
    if not header or (number is not None and int(header["number"], 16) != number):
        raise ValueError(f"missing or wrong header for block {number}")
    if not all(re.fullmatch(r"0x[0-9a-fA-F]{64}", header[key]) for key in ("hash", "parentHash")):
        raise ValueError("invalid block hash")
    return {"number": int(header["number"], 16), "hash": header["hash"], "parentHash": header["parentHash"]}


def compact_header(header, number=None):
    block = header_identity(header, number)
    seconds = int(header["timestamp"], 16)
    if header.get("timestampMs") is None:
        if seconds >= DENIM:
            raise ValueError(f"post-Denim block {block['number']} lacks timestampMs")
        millis = seconds * 1000
    else:
        millis = int(header["timestampMs"], 16)
    if millis // 1000 != seconds:
        raise ValueError("inconsistent second and millisecond timestamps")
    return dict(block, timestamp=seconds, timestampMs=millis)


def checked_receipt_bloom(receipt, number, index):
    bloom = int(receipt["logsBloom"], 16)
    logs = receipt.get("logs")
    if not isinstance(logs, list) or bool(bloom) != bool(logs):
        raise ValueError(f"receipt bloom disagrees with logs at {number}, index {index}")
    return bloom


def checked_block(number, header, receipts, reference):
    """Validate all receipts and logs before retaining only fields used by the census."""
    block = compact_header(header, number)
    hashes = header["transactions"]
    if not isinstance(receipts, list) or len(receipts) != len(hashes) or len(set(hashes)) != len(hashes):
        raise ValueError(f"incomplete or duplicate transactions at {number}")
    fields = ("transactionHash", "transactionIndex", "blockNumber", "type", "status", "from",
              "to", "gasUsed", "effectiveGasPrice")
    fee_fields = ("l1Fee", "operatorFeeScalar", "operatorFeeConstant", "daFootprintGasScalar")
    kept = []
    gas = bloom = next_log = 0
    last_logging = None
    for i, receipt in enumerate(sorted(receipts, key=lambda r: int(r["transactionIndex"], 16))):
        tx_hash = hashes[i]
        if (int(receipt["transactionIndex"], 16) != i or receipt["transactionHash"] != tx_hash
                or int(receipt["blockNumber"], 16) != number or receipt["blockHash"] != block["hash"]):
            raise ValueError(f"wrong receipt identity at {number}, index {i}")
        if receipt.get("status") not in ("0x0", "0x1"):
            raise ValueError(f"invalid receipt status at {number}, index {i}")
        gas += int(receipt["gasUsed"], 16)
        if gas != int(receipt["cumulativeGasUsed"], 16):
            raise ValueError(f"wrong cumulative gas at {number}, index {i}")
        receipt_bloom = checked_receipt_bloom(receipt, number, i)
        bloom |= receipt_bloom
        if receipt_bloom:
            last_logging = receipt
        item = {key: receipt[key] for key in fields}
        if int(receipt["type"], 16) != 0x7e:
            has_da_scalar = receipt.get("daFootprintGasScalar") is not None
            if has_da_scalar != (block["timestamp"] >= JOVIAN):
                raise ValueError(f"daFootprintGasScalar disagrees with block time at {number}, index {i}")
        item.update({key: receipt[key] for key in fee_fields if key in receipt})
        item["logs"] = []
        for log in receipt["logs"]:
            if (log.get("removed", False) or int(log["logIndex"], 16) != next_log
                    or int(log["transactionIndex"], 16) != i or log["transactionHash"] != tx_hash
                    or int(log["blockNumber"], 16) != number or log["blockHash"] != block["hash"]):
                raise ValueError(f"wrong log identity or order at {number}, index {i}")
            next_log += 1
            item["logs"].append({key: log[key] for key in ("address", "topics", "data", "logIndex")})
        kept.append(item)
    if gas != int(header["gasUsed"], 16) or bloom != int(header["logsBloom"], 16):
        raise ValueError(f"receipt gas or blooms disagree with block {number}")
    if last_logging is not None:
        # PF-179. A missing suffix can have consecutive indices and unchanged bloom bits.
        identity = ("blockHash", "blockNumber", "transactionHash", "transactionIndex")
        if (not reference or any(reference.get(key) != last_logging[key] for key in identity)
                or reference.get("logs") != last_logging["logs"]):
            raise ValueError(f"final log-bearing receipt differs at block {number}")
    block["receipts"] = kept
    return block


def last_logging_receipts(headers):
    """Walk back from each header's last transaction, batching one lookup per block."""
    pending = []
    for number, header in headers.items():
        if not header:
            raise ValueError(f"missing header at block {number}")
        if header["transactions"] and int(header["logsBloom"], 16):
            pending.append((number, header, len(header["transactions"]) - 1))
    tails = {}
    while pending:
        calls = [("eth_getTransactionReceipt", [h["transactions"][i]]) for _, h, i in pending]
        previous = []
        for (number, header, i), receipt in zip(pending, rpc_batch(calls), strict=True):
            if (not isinstance(receipt, dict) or receipt.get("transactionHash") != header["transactions"][i]
                    or receipt.get("blockHash") != header["hash"] or receipt.get("blockNumber") != hex(number)
                    or receipt.get("transactionIndex") != hex(i)):
                raise ValueError(f"invalid separate receipt for final log check at {number}, index {i}")
            if checked_receipt_bloom(receipt, number, i):
                tails[number] = receipt
            elif i:
                previous.append((number, header, i - 1))
        pending = previous
    return tails


def download_blocks(numbers):
    calls = []
    for number in numbers:
        calls.extend([("eth_getBlockByNumber", [hex(number), False]),
                      ("eth_getBlockReceipts", [hex(number)])])
    results = rpc_batch(calls)
    tails = last_logging_receipts(dict(zip(numbers, results[::2], strict=True)))
    return {n: checked_block(n, header, receipts, tails.get(n))
            for n, header, receipts in zip(numbers, results[::2], results[1::2])}


def load_window(start, end, offline=False, expected_end_hash=None):
    """Return the preceding header and the inclusive, finalized blocks in ascending order."""
    if not 1 <= start <= end:
        raise ValueError("expected a positive inclusive range with a preceding block")
    cache = DATA / CACHE_VERSION
    path = cache / f"window-{start}-{end}.json.gz"
    if offline:
        anchor = read_cache(path)
    else:
        chain_id, finalized, parent, last = rpc_batch([
            ("eth_chainId", []), ("eth_getBlockByNumber", ["finalized", False]),
            ("eth_getBlockByNumber", [hex(start - 1), False]),
            ("eth_getBlockByNumber", [hex(end), False]),
        ])
        anchor = {"chainId": int(chain_id, 16), "finalized": header_identity(finalized),
                  "parent": compact_header(parent, start - 1), "end": compact_header(last, end)}
    parent, last, finalized = anchor["parent"], anchor["end"], anchor["finalized"]
    if (anchor["chainId"] != CHAIN_ID or parent["number"] != start - 1 or last["number"] != end
            or end > finalized["number"] or (end == finalized["number"] and last["hash"] != finalized["hash"])):
        raise ValueError("window does not match the requested finalized Base range")
    if expected_end_hash is not None and expected_end_hash != last["hash"]:
        raise ValueError("the end hash differs from the selected window")

    # Walk back from the canonical end. Reuse any checked block with the expected hash.
    blocks = []
    wanted_hash = last["hash"]
    for high in range(end, start - 1, -BLOCK_BATCH):
        numbers = range(high, max(high - BLOCK_BATCH, start - 1), -1)
        paths = {n: cache / "blocks" / f"{n}.json.gz" for n in numbers}
        cached = {n: read_cache(p) for n, p in paths.items() if p.exists()}
        missing = [n for n in numbers if n not in cached]
        if missing and offline:
            raise FileNotFoundError(f"missing cached block {missing[0]}")
        fetched = download_blocks(missing) if missing else {}
        for n in numbers:
            if n in cached and cached[n]["hash"] != wanted_hash and not offline:
                fetched.update(download_blocks([n]))
            block = fetched[n] if n in fetched else cached[n]
            if block["hash"] != wanted_hash or block["number"] != n:
                raise ValueError(f"block {n} does not connect to the finalized end")
            if blocks and block["timestampMs"] >= blocks[-1]["timestampMs"]:
                raise ValueError(f"timestamps out of order at block {n}")
            if n in fetched:
                save_cache(paths[n], block)
            blocks.append(block)
            wanted_hash = block["parentHash"]
    if any(blocks[0][key] != value for key, value in last.items()):
        raise ValueError("the end block differs from its pinned header")
    if parent["hash"] != wanted_hash or parent["timestampMs"] >= blocks[-1]["timestampMs"]:
        raise ValueError("the preceding header does not connect to this window")
    if not offline:
        save_cache(path, anchor)
    blocks.reverse()
    return parent, blocks
