"""Pinned, read-only inputs for lesson 12. All downloaded data stays in data/."""

import http.client
import json
import tempfile
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from functools import partial
from pathlib import Path

FIRST_BLOCK, LAST_BLOCK = 26_519_000, 26_527_999
DATA = Path(__file__).resolve().parent / "data"

RPC = "https://rpc.mevblocker.io"
LOG_RPC = "https://ethereum-rpc.publicnode.com"
SQD = "https://portal.sqd.dev/datasets/ethereum-mainnet/stream"
BINANCE = "https://data-api.binance.vision/api/v3/klines"  # PF-19
FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"  # PF-2
POOL = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"  # PF-149
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"  # PF-5
SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"  # PF-125
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                return delay
        delay = max(delay, seconds)
    return delay


def read_url(url, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"}
    request = urllib.request.Request(url, data=body, headers=headers)
    for attempt in range(6):
        retry_after = None
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or attempt == 5:
                raise RuntimeError(f"HTTP {error.code} reading {url}") from error
            retry_after = error.headers.get("Retry-After")
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as error:
            if attempt == 5:
                raise RuntimeError(f"could not read {url}: {error}") from error
        time.sleep(retry_delay(retry_after, attempt))


def cached(name, offline, fetch, *args, validate=None):
    path = DATA / (name + ".json")
    hit = path.is_file()
    if hit:
        value = json.loads(path.read_bytes())
    elif offline:
        raise RuntimeError(f"missing cached {path.name}; run once with network access")
    else:
        value = fetch(*args)
    if validate is not None:
        validate(value)
    if not hit:
        DATA.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=DATA, delete=False) as output:
            json.dump(value, output, separators=(",", ":"))
        Path(output.name).replace(path)
    return value


def opening_reserves(block):
    """Check the factory pair and token order, and read reserves at one block (PF-22)."""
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
    request = {
        "jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [query, hex(block)]
    }
    response = json.loads(read_url(RPC, request))
    if "error" in response:
        raise RuntimeError(f"opening eth_call at block {block}: {response['error']}")
    data = bytes.fromhex(response["result"][2:])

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


def sqd_rows(first, last):
    """Read every header with this pair's Sync and Swap events, in contiguous pages."""
    rows = []
    next_block = first
    while next_block <= last:
        page_end = min(next_block + 499, last)
        query = {
            "type": "evm", "fromBlock": next_block, "toBlock": page_end, "includeAllBlocks": True,
            "fields": {
                "block": {"number": True, "timestamp": True},
                "log": {"logIndex": True, "topics": True, "data": True},
            },
            "logs": [{"address": [POOL], "topic0": [SYNC, SWAP]}],
        }
        lines = read_url(SQD, query).splitlines()
        if not lines:
            raise RuntimeError(f"no historical header at block {next_block}")
        for line in lines:
            entry = json.loads(line)
            block = entry["header"]["number"]
            if block != next_block or block > page_end:
                raise RuntimeError(f"expected block {next_block}, got {block}")
            events = pair_events(entry.get("logs", []), block)
            rows.append([block, entry["header"]["timestamp"], events])
            next_block += 1
    return rows


def rpc_log_page(first, last):
    query = {"fromBlock": hex(first), "toBlock": hex(last), "address": POOL,
             "topics": [[SYNC, SWAP]]}
    request = {"jsonrpc": "2.0", "id": first, "method": "eth_getLogs", "params": [query]}
    reply = json.loads(read_url(LOG_RPC, request))
    if not isinstance(reply, dict) or type(reply.get("id")) is not int or reply["id"] != first:
        raise RuntimeError(f"unexpected eth_getLogs response id for blocks {first}..{last}")
    return reply


def check_log_page(rows, reply):
    first, last = rows[0][0], rows[-1][0]
    if not isinstance(reply, dict) or "error" in reply or not isinstance(reply.get("result"), list):
        raise RuntimeError(f"missing eth_getLogs result for blocks {first}..{last}")
    by_block = {}
    for log in reply["result"]:
        block = int(log["blockNumber"], 16)
        if not first <= block <= last or log["address"].lower() != POOL or log.get("removed"):
            raise RuntimeError(f"unexpected pool log in eth_getLogs for blocks {first}..{last}")
        by_block.setdefault(block, []).append({**log, "logIndex": int(log["logIndex"], 16)})
    for block, _, events in rows:
        if pair_events(by_block.get(block, []), block) != events:
            raise RuntimeError(f"SQD and eth_getLogs disagree on pool events at block {block}")


def chain_rows(parent, last, *, offline=False):
    """Check every in-window write. The opening reserves already include the parent's logs."""
    def check(rows):
        if [block for block, _, _ in rows] != list(range(parent, last + 1)):
            raise RuntimeError("incomplete historical block range")
        for offset in range(1, len(rows), 3000):
            page = rows[offset:offset + 3000]
            low, high = page[0][0], page[-1][0]
            cached(f"usdc-weth-sync-swap-{hex(low)}-{hex(high)}", offline, rpc_log_page,
                   low, high, validate=partial(check_log_page, page))

    return cached(f"sync-swaps-{parent}-{last}", offline, sqd_rows, parent, last, validate=check)


def price_page(first, last):
    """Get consecutive ETHUSDC one-second closes in micro-USDC per ETH (PF-19, PF-84)."""
    if last + 1 > time.time():
        raise ValueError(f"the Binance candle for second {last} is still open")
    url = (
        f"{BINANCE}?symbol=ETHUSDC&interval=1s&startTime={first * 1000}"
        f"&endTime={last * 1000 + 999}&limit=1000"
    )
    rows = json.loads(read_url(url))
    if len(rows) != last - first + 1:
        raise RuntimeError(f"incomplete Binance klines for seconds {first}..{last}")
    prices = []
    for second, row in enumerate(rows, first):
        if row[0] != second * 1000 or row[6] != second * 1000 + 999:
            raise RuntimeError(f"unexpected Binance kline interval for second {second}")
        whole, _, fraction = row[4].partition(".")
        prices.append(int(whole) * 10**6 + int((fraction + "000000")[:6]))
    return prices


def load_window(first_block=FIRST_BLOCK, last_block=LAST_BLOCK, *, offline=False):
    """Return opening (USDC, WETH), block timestamps, ordered Syncs, and prices.

    Each Sync includes its block, log index, reserves and optional Swap flows.
    Price keys are candle open seconds, including the second before the parent.
    """
    if not 0 < first_block <= last_block:
        raise ValueError("expected a nonempty range of positive block numbers")
    parent = first_block - 1
    initial = cached(f"factory-reserves-{parent}", offline, opening_reserves, parent)
    rows = chain_rows(parent, last_block, offline=offline)
    timestamps = {block: timestamp for block, timestamp, _ in rows}
    if any(timestamps[b] <= timestamps[b - 1] for b in range(first_block, last_block + 1)):
        raise RuntimeError("incomplete or out-of-order block timestamps")
    syncs = [
        (block, index, usdc, weth, flows)
        for block, _, events in rows if block >= first_block
        for index, usdc, weth, flows in events
    ]

    prices = {}
    end = timestamps[last_block]
    for first in range(timestamps[parent] - 1, end + 1, 1000):
        last = min(first + 999, end)
        # Older cache files could contain an interim price for the last second.
        page = cached(f"ethusdc-1s-closed-{first}-{last}", offline, price_page, first, last)
        prices.update(enumerate(page, first))
    return tuple(initial), timestamps, syncs, prices
