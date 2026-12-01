"""Read-only, cached mainnet RPC and Multicall3 (PF-22)."""

import http.client
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from recording import MissingEvidence, RequestRecord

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


class Unavailable(RuntimeError):
    """A recorded transport or RPC failure, including a possible retry."""

    def __init__(self, message, retry=False):
        super().__init__(message)
        self.retry = retry


def rate_limited(detail):
    return any(s in str(detail).lower() for s in ("rate limit", "too many requests", "429"))


def checked_result(query, attempt, raw, decode):
    method = query["method"]
    if attempt.get("transport_error") is not None:
        raise Unavailable(f"{method}: {attempt['transport_error']}", retry=True)
    status = attempt["status"]
    if status != 200:
        detail = raw[:2048].decode(errors="replace")
        retry = status in (429, 502, 503, 504) or rate_limited(detail)
        raise Unavailable(f"{method}: HTTP {status} {detail}", retry)
    try:
        obj = json.loads(raw)
    except ValueError as exc:
        raise Unavailable(f"{method}: invalid JSON: {exc}", retry=True) from exc
    reply_id = obj.get("id") if isinstance(obj, dict) else None
    if type(reply_id) is not int or reply_id != query["id"]:
        raise ValueError(f"{method} expected response ID {query['id']}, got {reply_id!r}")
    if obj.get("jsonrpc") != "2.0" or ("result" in obj) == ("error" in obj):
        raise ValueError(f"{method}: invalid JSON-RPC envelope")
    if "error" in obj:
        error = obj["error"]
        retry = isinstance(error, dict) and error.get("code") in (429, -32005)
        raise Unavailable(f"{method}: {error}", retry or rate_limited(error))
    result = obj["result"]
    if result is None:
        raise Unavailable(f"{method}: returned null")
    return decode(result) if decode else result


def fetch_attempt(request):
    attempt = dict(utc=datetime.now(timezone.utc).isoformat(), status=None, retry_after=None, headers=[])
    raw = None
    try:
        try:
            response = urllib.request.urlopen(request, timeout=45)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            attempt["status"] = response.status
            attempt["headers"] = list(response.headers.items())
            attempt["retry_after"] = response.headers.get("Retry-After")
            raw = response.read()
    except (OSError, http.client.HTTPException, EOFError) as exc:
        attempt["transport_error"] = str(exc)
        if isinstance(exc, http.client.IncompleteRead):
            raw = exc.partial
    return attempt, raw


class Rpc:
    def __init__(self, offline=False, directory=DATA):
        self.offline = offline
        self.directory = directory / "evidence"
        self.requests = 0
        self.unavailable = set()

    def call(self, method, params, *, refresh=False, independent=False, anchor=None, decode=None):
        query = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        url = CHECK_URL if independent else URL
        record = RequestRecord(self.directory, url, query, canonical(anchor)["blockHash"] if anchor else None)
        if self.offline or (not refresh and record.attempts):
            try:
                attempt, raw = record.last_reply()
                outcome = attempt["outcome"]
                reuse_failure = outcome == "unavailable" and (self.offline or record.path in self.unavailable)
                if outcome == "ok" or reuse_failure:
                    try:
                        value = checked_result(query, attempt, raw, decode)
                    except Unavailable as exc:
                        if reuse_failure:
                            raise
                        raise MissingEvidence(f"successful record contains a failed reply: {record.path}") from exc
                    if reuse_failure:
                        raise MissingEvidence(f"failure record contains a successful reply: {record.path}")
                    return value
                if self.offline:
                    raise MissingEvidence(f"no accepted reply for {record.path}")
            except (MissingEvidence, ValueError, KeyError, TypeError) as exc:
                if self.offline:
                    raise MissingEvidence(f"cannot replay {record.path}: {exc}") from exc
        req = urllib.request.Request(url, data=json.dumps(query, sort_keys=True).encode(), headers={
            "Content-Type": "application/json", "User-Agent": "onchain-arb-lesson-33",
        })
        for retry in range(5):
            time.sleep(0.3)
            self.requests += 1
            attempt, raw = fetch_attempt(req)
            try:
                value = checked_result(query, attempt, raw, decode)
            except Unavailable as exc:
                again = exc.retry and retry < 4
                attempt["outcome"] = "retry" if again else "unavailable"
                record.save(attempt, raw)
                if not again:
                    self.unavailable.add(record.path)
                    raise
                time.sleep(retry_delay(attempt["retry_after"], retry))
            except (ValueError, KeyError, TypeError) as exc:
                attempt.update(outcome="invalid", validation_error=str(exc))
                record.save(attempt, raw)
                raise MissingEvidence(f"invalid reply for {record.path}: {exc}") from exc
            else:
                attempt["outcome"] = "ok"
                record.save(attempt, raw)
                return value

    def multicall(self, block, calls):
        if not calls:
            return []
        if isinstance(block, int):
            header = self.call("eth_getBlockByNumber", [hex(block), False], refresh=True)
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
