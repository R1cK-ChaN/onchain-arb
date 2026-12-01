"""Pinned, read-only inputs for lesson 12. All downloaded data stays in data/."""

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from evidence import Evidence, ProviderError

FIRST_BLOCK, LAST_BLOCK = 26_519_000, 26_527_999
DATA = Path(__file__).resolve().parent / "data"

RPC = "https://rpc.mevblocker.io"
LOG_RPC = "https://ethereum-rpc.publicnode.com"
ARCHIVE_RPC = "https://rpc.mevblocker.io/archive"
SQD = "https://portal.sqd.dev/datasets/ethereum-mainnet/stream"
BINANCE = "https://data-api.binance.vision/api/v3/klines"  # PF-19
FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"  # PF-2
POOL = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"  # PF-149
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"  # PF-5
SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"  # PF-125
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22


@dataclass
class Block:
    number: int
    timestamp: int
    hash: str
    events: list


class RpcError(RuntimeError):
    """The provider returned a JSON-RPC error for this request."""


def rpc_result(read, url, method, params, request_id):
    request = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    reply = json.loads(read(url, request))
    if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
        raise RuntimeError(f"unexpected {method} response from {url} for block {request_id}")
    if type(reply.get("id")) is not int or reply["id"] != request_id:
        raise RuntimeError(f"unexpected {method} response id for block {request_id}")
    if "error" in reply:
        raise RpcError(f"{method} from {url} for block {request_id}: {reply['error']}")
    if "result" not in reply:
        raise RuntimeError(f"missing {method} result for block {request_id}")
    return reply["result"]


def pinned_reserves(read, rpc, header):
    """Verify the boundary header and read this pool and factory at its hash (PF-22, PF-200)."""
    block = header.number
    result = rpc_result(read, rpc, "eth_getBlockByNumber", [hex(block), False], block)
    if (not isinstance(result, dict) or int(result["number"], 16) != block
            or result["hash"].lower() != header.hash or int(result["timestamp"], 16) != header.timestamp):
        raise RuntimeError(f"SQD and state RPC disagree on the header at block {block}")
    get_pair = "e6a43905" + USDC[2:].zfill(64) + WETH[2:].zfill(64)
    calls = [(POOL, "0dfe1681"), (POOL, "d21220a7"), (POOL, "0902f1ac"), (FACTORY, get_pair)]

    def word(value):
        return f"{value:064x}"

    heads, tails = [], []
    offset = 32 * len(calls)
    for target, payload in calls:
        size = len(payload) // 2
        padded = payload.ljust(((size + 31) // 32) * 64, "0")
        tail = target[2:].zfill(64) + word(0) + word(96) + word(size) + padded
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    calldata = "0x82ad56cb" + word(32) + word(len(calls)) + "".join(heads) + "".join(tails)
    query = {"to": MULTICALL3, "data": calldata}
    pin = {"blockHash": header.hash, "requireCanonical": True}
    result = rpc_result(read, rpc, "eth_call", [query, pin], block)
    data = bytes.fromhex(result[2:])

    def number(position):
        return int.from_bytes(data[position : position + 32], "big")

    start = number(0) + 32
    if number(start - 32) != len(calls):
        raise RuntimeError(f"incomplete Multicall3 result at block {block}")
    values = []
    for i, size in enumerate((32, 32, 96, 32)):
        item = start + number(start + i * 32)
        payload = item + number(item + 32)
        value = data[payload + 32 : payload + 32 + size]
        if number(item) != 1 or number(payload) != size or len(value) != size:
            raise RuntimeError(f"bad Multicall3 result for call {i} at block {block}")
        values.append(value)
    if int.from_bytes(values[3], "big") != int(POOL, 16):
        raise RuntimeError(f"factory getPair(USDC,WETH) does not match {POOL} at block {block}")
    if [v[-20:].hex() for v in values[:2]] != [USDC[2:], WETH[2:]]:
        raise RuntimeError(f"unexpected token order for {POOL} at block {block}")
    return [int.from_bytes(values[2][:32], "big"), int.from_bytes(values[2][32:64], "big")]


def pair_events(logs, block):
    """Attach each Swap's four gross amounts to its immediately preceding Sync (PF-150)."""
    events = []
    previous_index = -1
    for log in sorted(logs, key=lambda item: item["logIndex"]):
        index = log["logIndex"]
        if index == previous_index:
            raise RuntimeError(f"duplicate log index {index} at block {block}")
        previous_index = index
        topic = log["topics"][0].lower()
        data = bytes.fromhex(log["data"][2:])
        if topic == SYNC and len(data) == 64:
            events.append([index, int.from_bytes(data[:32], "big"),
                           int.from_bytes(data[32:], "big"), None])
        elif topic == SWAP and len(data) == 128:
            if not events or events[-1][0] != index - 1:
                raise RuntimeError(f"Swap at block {block} log {index} lacks its preceding Sync")
            events[-1][3] = [int.from_bytes(data[i:i + 32], "big") for i in range(0, 128, 32)]
        else:
            raise RuntimeError(f"unexpected pair log at block {block} log {index}")
    return events


def sqd_rows(read, first, last):
    """Read every header with this pair's Sync and Swap events, in contiguous pages."""
    rows = []
    next_block = first
    while next_block <= last:
        page_end = min(next_block + 499, last)
        query = {
            "type": "evm", "fromBlock": next_block, "toBlock": page_end, "includeAllBlocks": True,
            "fields": {
                "block": {"number": True, "timestamp": True, "hash": True},
                "log": {"address": True, "logIndex": True, "topics": True, "data": True},
            },
            "logs": [{"address": [POOL], "topic0": [SYNC, SWAP]}],
        }
        lines = read(SQD, query).splitlines()
        if not lines:
            raise RuntimeError(f"no historical header at block {next_block}")
        for line in lines:
            entry = json.loads(line)
            block = entry["header"]["number"]
            if block != next_block or block > page_end:
                raise RuntimeError(f"expected block {next_block}, got {block}")
            block_hash = entry["header"]["hash"]
            if not re.fullmatch(r"0x[0-9a-fA-F]{64}", block_hash):
                raise RuntimeError(f"bad SQD hash at block {block}")
            logs = entry.get("logs", [])
            if any(log["address"].lower() != POOL for log in logs):
                raise RuntimeError(f"unexpected pool address from SQD at block {block}")
            rows.append(Block(block, entry["header"]["timestamp"], block_hash.lower(), pair_events(logs, block)))
            next_block += 1
    return rows


def rpc_log_page(read, rpc, first, last):
    query = {"fromBlock": hex(first), "toBlock": hex(last), "address": POOL,
             "topics": [[SYNC, SWAP]]}
    return rpc_result(read, rpc, "eth_getLogs", [query], first)


def check_log_page(rows, logs):
    first, last = rows[0].number, rows[-1].number
    if not isinstance(logs, list):
        raise RuntimeError(f"missing eth_getLogs result for blocks {first}..{last}")
    by_block = {}
    for log in logs:
        block = int(log["blockNumber"], 16)
        if not first <= block <= last or log["address"].lower() != POOL or log.get("removed"):
            raise RuntimeError(f"unexpected pool log in eth_getLogs for blocks {first}..{last}")
        if log["blockHash"].lower() != rows[block - first].hash:
            raise RuntimeError(f"SQD and eth_getLogs disagree on the block hash at block {block}")
        by_block.setdefault(block, []).append({**log, "logIndex": int(log["logIndex"], 16)})
    for row in rows:
        if pair_events(by_block.get(row.number, []), row.number) != row.events:
            raise RuntimeError(f"SQD and eth_getLogs disagree on pool events at block {row.number}")


def check_rpc_logs(read, rows, log_rpc):
    # Once the primary refuses a range, keep the fallback for the remaining pages.
    providers = iter((LOG_RPC, ARCHIVE_RPC) if log_rpc is None else (log_rpc,))
    rpc = next(providers)
    for offset in range(1, len(rows), 3000):
        page = rows[offset:offset + 3000]
        while True:
            try:
                logs = rpc_log_page(read, rpc, page[0].number, page[-1].number)
                break
            except (ProviderError, RpcError):
                rpc = next(providers, None)
                if rpc is None:
                    raise
        check_log_page(page, logs)


def price_page(read, first, last):
    """Get consecutive ETHUSDC one-second closes in micro-USDC per ETH (PF-19, PF-84)."""
    if last + 1 > time.time():
        raise ValueError(f"the Binance candle for second {last} is still open")
    url = (
        f"{BINANCE}?symbol=ETHUSDC&interval=1s&startTime={first * 1000}"
        f"&endTime={last * 1000 + 999}&limit=1000"
    )
    rows = json.loads(read(url))
    if len(rows) != last - first + 1:
        raise RuntimeError(f"incomplete Binance klines for seconds {first}..{last}")
    prices = []
    for second, row in enumerate(rows, first):
        if row[0] != second * 1000 or row[6] != second * 1000 + 999:
            raise RuntimeError(f"unexpected Binance kline interval for second {second}")
        whole, _, fraction = row[4].partition(".")
        prices.append(int(whole) * 10**6 + int((fraction + "000000")[:6]))
    return prices


def load_window(first_block=FIRST_BLOCK, last_block=LAST_BLOCK, *, offline=False,
                log_rpc=None, state_rpc=RPC):
    """Return opening reserves, block timestamps, ordered Syncs and one-second closes.

    Each Sync includes its block, log index, reserves and optional Swap flows.
    Price keys are candle open seconds, including the second before the parent.
    """
    if not 0 < first_block <= last_block:
        raise ValueError("expected a nonempty range of positive block numbers")
    if log_rpc is not None and urlsplit(log_rpc).hostname == urlsplit(SQD).hostname:
        raise ValueError("the log RPC and SQD must have different hosts")
    parent = first_block - 1
    read = Evidence(DATA, offline=offline).read
    rows = sqd_rows(read, parent, last_block)
    timestamps = {row.number: row.timestamp for row in rows}
    if any(timestamps[b] <= timestamps[b - 1] for b in range(first_block, last_block + 1)):
        raise RuntimeError("incomplete or out-of-order block timestamps")

    initial = pinned_reserves(read, state_rpc, rows[0])
    final = pinned_reserves(read, state_rpc, rows[-1])
    check_rpc_logs(read, rows, log_rpc)
    syncs = [
        (row.number, index, usdc, weth, flows)
        for row in rows[1:] for index, usdc, weth, flows in row.events
    ]
    replayed = syncs[-1][2:4] if syncs else tuple(initial)
    if replayed != tuple(final):
        raise RuntimeError(f"replayed reserves {replayed} differ from getReserves() {tuple(final)} "
                           f"at block {last_block}")

    prices = {}
    end = timestamps[last_block]
    for first in range(timestamps[parent] - 1, end + 1, 1000):
        last = min(first + 999, end)
        prices.update(enumerate(price_page(read, first, last), first))
    return tuple(initial), timestamps, syncs, prices
