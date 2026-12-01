"""Read-only, cached mainnet RPC and Multicall3 (PF-22)."""

import gzip
import hashlib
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
URL = "https://eth.drpc.org"
CHECK_URL = "https://rpc.mevblocker.io"
MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"
FACTORY = "0x1f98431c8ad98523631ae4a59f267346ea31f984"  # PF-55
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"  # PF-1


def word(value):
    if isinstance(value, str):
        value = int(value, 16)
    return (value % (1 << 256)).to_bytes(32, "big")


def aggregate(calls):
    # aggregate3, allowing failed probes of contracts which only share a topic.
    heads, tails = [], []
    offset = len(calls) * 32
    for target, calldata in calls:
        payload = bytes.fromhex(calldata[2:])
        item = word(target) + word(1) + word(96) + word(len(payload)) + payload
        item += bytes(-len(payload) % 32)
        heads.append(word(offset))
        tails.append(item)
        offset += len(item)
    return "0x82ad56cb" + (word(32) + word(len(calls)) + b"".join(heads + tails)).hex()


def decode_batch(result, count):
    if not isinstance(result, str) or not result.startswith("0x"):
        raise ValueError("expected a hex Multicall3 result")
    data = bytes.fromhex(result[2:])

    def number(pos):
        if pos % 32 or pos + 32 > len(data):
            raise ValueError("truncated Multicall3 word")
        return int.from_bytes(data[pos:pos + 32], "big")

    if number(0) != 32 or number(32) != count:
        raise ValueError("incomplete Multicall3 batch")
    rows = []
    next_item = 64 + 32 * count
    for i in range(count):
        pos = 64 + number(64 + 32 * i)
        if pos != next_item or number(pos + 32) != 64:
            raise ValueError("unexpected Multicall3 item offset")
        ok = number(pos)
        body = pos + 64
        length = number(body)
        next_item = body + 32 + ((length + 31) // 32) * 32
        if ok not in (0, 1) or next_item > len(data):
            raise ValueError("invalid Multicall3 result")
        payload = data[body + 32:body + 32 + length]
        rows.append("0x" + payload.hex() if ok and payload else None)
    return rows


class CacheMiss(Exception):
    """An offline rerun needs evidence that has never been fetched."""


def retry_delay(header, attempt):
    backoff = 2 ** (attempt + 1)
    if not header:
        return backoff
    try:
        return max(backoff, int(header))
    except ValueError:
        try:
            return max(backoff, parsedate_to_datetime(header).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return backoff


def canonical(block_hash):
    if not isinstance(block_hash, str) or not re.fullmatch(r"0x[0-9a-fA-F]{64}", block_hash):
        raise ValueError("expected a block hash for historical state")
    return {"blockHash": block_hash.lower(), "requireCanonical": True}


class BlockState:
    """Resolve the two heights used by a position replay from its own header."""

    def __init__(self, rpc, header):
        self.rpc = rpc
        height = int(header["number"], 16)
        self.hashes = {height: header["hash"], height - 1: header["parentHash"]}

    def multicall(self, height, calls):
        return self.rpc.multicall(self.hashes[height], calls)


class Rpc:
    def __init__(self, offline=False, directory=DATA):
        self.offline = offline
        self.directory = directory / "rpc" / "v2"
        if not offline:
            self.directory.mkdir(parents=True, exist_ok=True)
        self.requests = 0

    def call(self, method, params, *, refresh=False, independent=False, anchor=None, decode=None):
        query = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        payload = json.dumps(query, sort_keys=True).encode()
        key = hashlib.sha256(payload).hexdigest()
        source = "mevblocker-" if independent else ""
        if anchor is not None:
            source += canonical(anchor)["blockHash"] + "-"
        path = self.directory / f"{source}{method}-{key}.json.gz"
        failure = path.with_suffix(".error.json")
        if (self.offline and method in ("trace_transaction", "debug_traceTransaction")
                and not path.exists() and not failure.exists()):
            path = self.directory.parent / path.name
        if method == "eth_getBlockByNumber" and not self.offline:
            refresh = True
        if path.exists() and not refresh:
            try:
                with gzip.open(path, "rt") as src:
                    result = json.load(src)
                return decode(result) if decode else result
            except (ValueError, OSError, EOFError):
                if self.offline:
                    raise
        if self.offline:
            if failure.exists():
                raise RuntimeError(json.loads(failure.read_text()))
            raise CacheMiss(f"missing cached {path.name}")

        def unavailable(reason):
            message = f"{method}: {reason}"
            failure.write_text(json.dumps(message))
            return RuntimeError(message)
        req = urllib.request.Request(CHECK_URL if independent else URL, data=payload, headers={
            "Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-33",
        })
        for attempt in range(5):
            time.sleep(0.3)
            self.requests += 1
            try:
                with urllib.request.urlopen(req, timeout=45) as reply:
                    obj = json.load(reply)
            except urllib.error.HTTPError as exc:
                detail = exc.read(2048).decode(errors="replace")
                limited = any(x in detail.lower() for x in ("rate limit", "too many requests", "429"))
                if (exc.code not in (429, 502, 503, 504) and not limited) or attempt == 4:
                    raise unavailable(f"HTTP {exc.code} {detail}") from exc
                time.sleep(retry_delay(exc.headers.get("Retry-After"), attempt))
                continue
            except (OSError, http.client.IncompleteRead, EOFError, json.JSONDecodeError) as exc:
                if attempt == 4:
                    raise unavailable(str(exc)) from exc
                time.sleep(2 ** (attempt + 1))
                continue
            reply_id = obj.get("id") if isinstance(obj, dict) else None
            if type(reply_id) is not int or reply_id != query["id"]:
                raise RuntimeError(f"{method} expected response ID {query['id']}, got {reply_id!r}")
            error = obj.get("error")
            if error:
                limited = isinstance(error, dict) and error.get("code") in (429, -32005)
                if attempt < 4 and (limited or any(x in str(error).lower()
                                                   for x in ("rate limit", "too many requests", "429"))):
                    time.sleep(2 ** (attempt + 1))
                    continue
                raise unavailable(error)
            result = obj["result"]
            if result is None:
                raise unavailable("returned null")
            value = decode(result) if decode else result
            with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as tmp:
                tmp.write(gzip.compress(json.dumps(result).encode()))
            os.replace(tmp.name, path)
            return value

    def multicall(self, block, calls):
        if not calls:
            return []
        if isinstance(block, int):
            header = self.call("eth_getBlockByNumber", [hex(block), False])
            if int(header["number"], 16) != block:
                raise ValueError("unexpected block number for Multicall")
            block = header["hash"]
        state = canonical(block)
        results = []
        for start in range(0, len(calls), 64):
            chunk = calls[start:start + 64]
            results.extend(self.call("eth_call", [{"to": MULTICALL, "data": aggregate(chunk)}, state],
                                     decode=lambda result: decode_batch(result, len(chunk))))
        return results


def log_identity(log):
    return (int(log["blockNumber"], 16), log["blockHash"].lower(), int(log["transactionIndex"], 16),
            log["transactionHash"].lower(), int(log["logIndex"], 16), log["address"].lower(),
            tuple(topic.lower() for topic in log["topics"]), log["data"].lower(), log.get("removed", False))


def read_logs(rpc, start, end, topics, addresses=None, *, independent=False, anchor=None):
    seen = set()
    rows = []
    topic_filter = topics[0] if isinstance(topics[0], list) else [topics[0]]
    for first in range(start, end + 1, 100):
        last = min(first + 99, end)
        query = {"fromBlock": hex(first), "toBlock": hex(last), "topics": topics}
        if addresses is not None:
            query["address"] = sorted(addresses)
        for log in rpc.call("eth_getLogs", [query], independent=independent, anchor=anchor):
            block = int(log["blockNumber"], 16)
            key = block, int(log["logIndex"], 16)
            if log.get("removed") or not first <= block <= last or key in seen:
                raise ValueError("out-of-range, duplicate or removed log")
            if addresses is not None and log["address"].lower() not in addresses:
                raise ValueError("unexpected emitter in filtered result")
            if not log["topics"] or log["topics"][0].lower() not in topic_filter:
                raise ValueError("unexpected topic in filtered result")
            seen.add(key)
            rows.append(log)
    return rows


def checked_logs(rpc, start, end, topics, addresses=None, *, anchor):
    rows = read_logs(rpc, start, end, topics, addresses, anchor=anchor)
    other = read_logs(rpc, start, end, topics, addresses, independent=True, anchor=anchor)
    if sorted(map(log_identity, rows)) != sorted(map(log_identity, other)):
        raise ValueError(f"range logs disagree between providers at {start}–{end}")
    return rows


def pool_ranking(rpc, block, counts, top):
    """Validate each contender through getPool at the end of the window (PF-55)."""
    ordered = sorted(counts, key=lambda addr: (-counts[addr], addr))
    pools = {}
    for start in range(0, len(ordered), 16):
        batch = ordered[start:start + 16]
        selectors = ("0x0dfe1681", "0xd21220a7", "0xddca3f43")  # token0/1, fee
        result = iter(rpc.multicall(block, [(a, s) for a in batch for s in selectors]))
        checks, meta = [], {}
        for a in batch:
            fields = [next(result) for _ in selectors]
            if any(f is None or len(f) != 66 for f in fields):
                continue
            t0, t1, fee = (int(f, 16) for f in fields)
            if not 0 < t0 < t1 < 1 << 160 or not 0 <= fee < 1_000_000:
                continue
            checks.append((FACTORY, "0x1698ee82" + "".join(f[2:] for f in fields)))
            meta[a] = dict(token0=f"0x{t0:040x}", token1=f"0x{t1:040x}", fee=fee, swaps=counts[a])
        for a, r in zip(meta, rpc.multicall(block, checks), strict=True):
            if r is None or not re.fullmatch(r"0x0{24}[0-9a-fA-F]{40}", r):
                raise ValueError("canonical factory returned an invalid address word")
            if int(r, 16) == int(a, 16):
                pools[a] = meta[a]
                if len(pools) == top:
                    return pools
    return pools
