"""Pinned, cached reads from Base mainnet. Only the Python standard library."""

import json
import re
from pathlib import Path

from evidence import Evidence, digest, json_bytes, write_atomic


BASE_CHAIN_ID = 8453
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"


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


class Reader:
    def __init__(self, url, data_dir, offline=False):
        self.evidence = Evidence(url, data_dir, offline)
        self.batch_dir = Path(data_dir) / "batches" / self.evidence.endpoint_hash
        self.checked_chain = False

    def _on_base(self):
        if not self.checked_chain:
            chain_id, = self.evidence.request([("eth_chainId", [])])
            if int(chain_id, 16) != BASE_CHAIN_ID:
                raise ValueError("endpoint did not return the Base mainnet chain ID")
            self.checked_chain = True

    def finalized_header(self):
        self._on_base()
        header, = self.evidence.request([("eth_getBlockByNumber", ["finalized", False])], fresh=True)
        if not header or int(header["number"], 16) < 0 or not re.fullmatch(r"0x[0-9a-fA-F]{64}", header["hash"]):
            raise ValueError("malformed finalized header")
        return header

    def check_end_hash(self, header):
        """Check a separately requested canonical header, including during replay."""
        self._on_base()
        number = header["number"]
        current, = self.evidence.request([("eth_getBlockByNumber", [number, False])], fresh=True)
        if not current or current["number"] != number or current["hash"] != header["hash"]:
            raise ValueError(f"endpoint no longer confirms the cached hash for block {int(number, 16)}")

    def _batches(self, folder, keys, size):
        """Index request inputs only. A subset still reads and checks the full raw reply."""
        pending = set(keys)
        for path in sorted(folder.glob("*.json")):
            saved = path.read_bytes()
            if path.stem != digest(saved):
                raise ValueError(f"damaged batch index at {path}")
            batch = [tuple(key) if isinstance(key, list) else key for key in json.loads(saved)]
            if pending.intersection(batch):
                yield batch
                pending.difference_update(batch)
            if not pending:
                return
        remaining = [key for key in keys if key in pending]
        for start in range(0, len(remaining), size):
            batch = remaining[start:start + size]
            yield batch
            # Store the input list only after its request succeeded.
            if not self.evidence.offline:
                saved = json_bytes(batch)
                folder.mkdir(parents=True, exist_ok=True)
                write_atomic(folder / f"{digest(saved)}.json", saved)

    def blocks(self, start, end):
        """Read pairs of headers and receipt arrays in small JSON-RPC batches."""
        if start < 0 or end < start:
            raise ValueError("expected a nonnegative, inclusive block range")
        self._on_base()
        numbers = range(start, end + 1)
        found = {}
        for batch in self._batches(self.batch_dir / "blocks", numbers, 5):
            calls = []
            for number in batch:
                calls.extend([("eth_getBlockByNumber", [hex(number), False]),
                              ("eth_getBlockReceipts", [hex(number)])])
            values = iter(self.evidence.request(calls))
            for number in batch:
                header, receipts = next(values), next(values)
                if number in numbers:
                    found[number] = header, validate_block(number, header, receipts)
        parent = None
        for number in numbers:
            header, receipts = found.pop(number)
            if parent is not None and header["parentHash"] != parent:
                raise ValueError(f"disconnected parent at block {number}")
            parent = header["hash"]
            yield header, receipts

    def _state(self, header, kind, keys, batch_size, fetch):
        if not keys:
            return {}
        self._on_base()
        at_block = {"blockHash": header["hash"], "requireCanonical": True}
        folder = self.batch_dir / header["hash"] / kind
        keys = list(dict.fromkeys(keys))
        result = {}
        for chunk in self._batches(folder, keys, batch_size):
            values = fetch(chunk, at_block)
            result.update(zip(chunk, values, strict=True))
        return {key: result[key] for key in keys}

    def contracts(self, addresses, header):
        """Look for deployed runtime code, excluding delegated EOA designators."""
        def fetch(chunk, block):
            codes = self.evidence.request([("eth_getCode", [address, block]) for address in chunk])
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
            result, = self.evidence.request([("eth_call", params)])
            return decode_aggregate3(result, len(chunk))

        keys = [(target.lower(), data.lower()) for target, data in calls]
        results = self._state(header, "getter", keys, 100, fetch)
        return [results[key] for key in keys]
