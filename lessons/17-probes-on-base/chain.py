"""Pinned, cached reads from Base mainnet. Only the Python standard library."""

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


BASE_CHAIN_ID = 8453
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"


def read_json(path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with gzip.open(temporary, "wt", compresslevel=2, encoding="utf-8") as handle:
            json.dump(value, handle, separators=(",", ":"))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def validate_block(number, header, receipts, parent=None):
    if not header or int(header["number"], 16) != number:
        raise ValueError(f"wrong or missing header for block {number}")
    if not all(re.fullmatch(r"0x[0-9a-fA-F]{64}", header[key]) for key in ("hash", "parentHash")):
        raise ValueError(f"malformed block hash at {number}")
    if parent is not None and header["parentHash"] != parent:
        raise ValueError(f"disconnected parent at block {number}")
    transactions = header["transactions"]
    if not isinstance(receipts, list) or len(transactions) != len(receipts):
        raise ValueError(f"incomplete receipt set at block {number}")
    receipts = sorted(receipts, key=lambda receipt: int(receipt["transactionIndex"], 16))
    if len(set(transactions)) != len(transactions):
        raise ValueError(f"duplicate transaction in block {number}")
    gas = 0
    next_log = 0
    block_bloom = 0
    for index, (tx_hash, receipt) in enumerate(zip(transactions, receipts)):
        if (
            receipt["transactionHash"] != tx_hash
            or int(receipt["transactionIndex"], 16) != index
            or receipt["blockHash"] != header["hash"]
            or int(receipt["blockNumber"], 16) != number
        ):
            raise ValueError(f"mismatched receipt at block {number}, position {index}")
        gas += int(receipt["gasUsed"], 16)
        if gas != int(receipt["cumulativeGasUsed"], 16):
            raise ValueError(f"wrong cumulative gas at block {number}, position {index}")
        bloom = int(receipt["logsBloom"], 16)
        if bool(bloom) != bool(receipt["logs"]):
            raise ValueError(f"receipt bloom disagrees with logs at block {number}, position {index}")
        block_bloom |= bloom
        for log in receipt["logs"]:
            if (
                int(log["logIndex"], 16) != next_log
                or log["transactionHash"] != tx_hash
                or log["blockHash"] != header["hash"]
                or log.get("removed", False)
            ):
                raise ValueError(f"mismatched log at block {number}, position {index}")
            next_log += 1
    if gas != int(header["gasUsed"], 16):
        raise ValueError(f"receipt gas sum differs from header at block {number}")
    if block_bloom != int(header["logsBloom"], 16):
        raise ValueError(f"receipt blooms disagree with the block bloom at {number}")
    return receipts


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
    for index in range(count):
        item = 64 + number(64 + 32 * index)
        success = number(item)
        payload = item + number(item + 32)
        size = number(payload)
        if success not in (0, 1) or payload + 32 + size > len(data):
            raise ValueError("invalid Multicall3 result")
        value = data[payload + 32 : payload + 32 + size]
        values.append("0x" + value.hex() if success else None)
    return values


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                seconds = 0
        delay = max(delay, seconds)
    return delay


class Reader:
    def __init__(self, url, data_dir, offline=False):
        self.url = url
        self.data_dir = Path(data_dir)
        self.offline = offline
        self.checked_chain = False

    def _request(self, calls):
        """One HTTP request, with response IDs matched even for an unordered batch."""
        if self.offline:
            raise RuntimeError("offline cache miss")
        entries = [
            {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
            for i, (method, params) in enumerate(calls, start=1)
        ]
        body = entries if len(entries) > 1 else entries[0]
        request = urllib.request.Request(
            self.url, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Accept-Encoding": "gzip",
                     "User-Agent": "onchain-arb-lesson-17"},
        )
        for attempt in range(5):
            retry_after = None
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    if response.headers.get("Content-Encoding", "").lower() == "gzip":
                        reply = json.loads(gzip.decompress(response.read()))
                    else:
                        reply = json.load(response)
                replies = reply if isinstance(reply, list) else [reply]
                errors = [str(item["error"]) for item in replies if "error" in item]
                if errors:
                    message = errors[0]
                    if not any(hint in message.lower() for hint in
                               ("rate limit", "too many requests", "429", "temporarily unavailable")):
                        raise RuntimeError(message)
                else:
                    results = {item["id"]: item["result"] for item in replies}
                    if len(replies) != len(entries) or results.keys() != set(range(1, len(entries) + 1)):
                        raise ValueError("JSON-RPC response IDs differ from request")
                    time.sleep(0.20)
                    return [results[entry["id"]] for entry in entries]
            except urllib.error.HTTPError as error:
                if error.code not in (408, 429, 500, 502, 503, 504):
                    raise
                message = f"HTTP {error.code}"
                retry_after = error.headers.get("Retry-After")
            except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.IncompleteRead) as error:
                message = str(error)
            if attempt == 4:
                raise RuntimeError(f"{entries[0]['method']} failed after retries: {message}")
            time.sleep(retry_delay(retry_after, attempt))

    def _on_base(self):
        if not self.checked_chain:
            chain_id, = self._request([("eth_chainId", [])])
            if int(chain_id, 16) != BASE_CHAIN_ID:
                raise ValueError("endpoint did not return the Base mainnet chain ID")
            self.checked_chain = True

    def finalized_number(self):
        self._on_base()
        header, = self._request([("eth_getBlockByNumber", ["finalized", False])])
        return int(header["number"], 16)

    def check_end_hash(self, header):
        """Anchor the parent-linked range to the endpoint's current canonical chain."""
        if self.offline:
            return
        self._on_base()
        number = header["number"]
        current, = self._request([("eth_getBlockByNumber", [number, False])])
        if not current or current["number"] != number or current["hash"] != header["hash"]:
            raise ValueError(f"endpoint no longer confirms the cached hash for block {int(number, 16)}")

    def blocks(self, start, end):
        """Yield complete headers and receipts, ordered by block and transaction."""
        if start < 0 or end < start:
            raise ValueError("expected a nonnegative, inclusive block range")
        parent = None
        for number in range(start, end + 1):
            path = self.data_dir / "blocks" / f"{number}.json.gz"
            if path.exists():
                record = read_json(path)
                header, receipts = record["header"], record["receipts"]
                receipts = validate_block(number, header, receipts, parent)
            else:
                if self.offline:
                    raise RuntimeError(f"missing cached block {number}")
                self._on_base()
                header, receipts = self._request([
                    ("eth_getBlockByNumber", [hex(number), False]),
                    ("eth_getBlockReceipts", [hex(number)]),
                ])
                receipts = validate_block(number, header, receipts, parent)
                write_json(path, {"header": header, "receipts": receipts})
            parent = header["hash"]
            yield header, receipts

    def _state(self, header, kind, keys, batch_size, fetch):
        # Each result belongs to one block hash, including when replayed offline
        # or when a different threshold requests a subset of these getters.
        folder = self.data_dir / "state" / header["hash"] / kind
        result, missing = {}, {}
        for key in dict.fromkeys(keys):
            digest = hashlib.sha256(json.dumps(key).encode()).hexdigest()
            path = folder / f"{digest}.json.gz"
            if path.exists():
                result[key] = read_json(path)
            else:
                missing[key] = path
        if missing and self.offline:
            raise RuntimeError(f"missing cached {kind} at block {int(header['number'], 16)}")
        pending = list(missing)
        at_block = {"blockHash": header["hash"], "requireCanonical": True}
        for start in range(0, len(pending), batch_size):
            self._on_base()
            chunk = pending[start : start + batch_size]
            values = fetch(chunk, at_block)
            for key, value in zip(chunk, values, strict=True):
                write_json(missing[key], value)
                result[key] = value
        return result

    def contracts(self, addresses, header):
        """Look for deployed runtime code, excluding delegated EOA designators."""
        def fetch(chunk, block):
            codes = self._request([("eth_getCode", [address, block]) for address in chunk])
            flags = []
            for code in codes:
                if not isinstance(code, str) or not code.startswith("0x"):
                    raise ValueError("malformed eth_getCode result")
                runtime = bytes.fromhex(code[2:])
                delegated = len(runtime) == 23 and runtime.startswith(bytes.fromhex("ef0100"))
                flags.append(bool(runtime) and not delegated)
            return flags

        keys = sorted({address.lower() for address in addresses})
        return self._state(header, "contract", keys, 10, fetch)

    def multicall(self, calls, header):
        """Read view functions through Multicall3 at this header's state (PF-22)."""
        def fetch(chunk, block):
            params = [{"to": MULTICALL3, "data": encode_aggregate3(chunk)}, block]
            result, = self._request([("eth_call", params)])
            return decode_aggregate3(result, len(chunk))

        keys = [(target.lower(), data.lower()) for target, data in calls]
        results = self._state(header, "getter", keys, 100, fetch)
        return [results[key] for key in keys]
