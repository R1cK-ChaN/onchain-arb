"""Pinned, read-only inputs for lesson 12. All downloaded data stays in data/."""

import http.client
import json
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

FIRST_BLOCK, LAST_BLOCK = 26_490_414, 26_499_413
DATA = Path(__file__).resolve().parent / "data"

RPC = "https://rpc.mevblocker.io"
SQD = "https://portal.sqd.dev/datasets/ethereum-mainnet/stream"
BINANCE = "https://data-api.binance.vision/api/v3/klines"  # PF-19
POOL = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"  # PF-3
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"  # PF-5
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22


def read_url(url, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"}
    request = urllib.request.Request(url, data=body, headers=headers)
    for attempt in range(6):
        delay = 2 ** (attempt + 1)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or attempt == 5:
                raise RuntimeError(f"HTTP {error.code} reading {url}") from error
            retry_after = error.headers.get("Retry-After", "")
            if retry_after.isdigit():
                delay = max(delay, int(retry_after))
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException) as error:
            if attempt == 5:
                raise RuntimeError(f"could not read {url}: {error}") from error
        time.sleep(delay)


def cached(name, offline, fetch, *args):
    path = DATA / (name + ".json")
    if path.exists():
        return json.loads(path.read_bytes())
    if offline:
        raise RuntimeError(f"missing cached {path.name}; run once with network access")
    value = fetch(*args)
    DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=DATA, delete=False) as output:
        json.dump(value, output, separators=(",", ":"))
    Path(output.name).replace(path)
    return value


def opening_reserves(block):
    """Read token0(), token1(), and getReserves() in one pinned eth_call (PF-22)."""
    selectors = ["0dfe1681", "d21220a7", "0902f1ac"]

    def word(value):
        return f"{value:064x}"

    # Each (address, bool, bytes) occupies five ABI words for a 4-byte selector.
    offsets = "".join(word(32 * (len(selectors) + 5 * i)) for i in range(len(selectors)))
    calls = "".join(
        POOL[2:].zfill(64) + word(0) + word(96) + word(4) + selector.ljust(64, "0")
        for selector in selectors
    )
    calldata = "0x82ad56cb" + word(32) + word(len(selectors)) + offsets + calls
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
    if number(start - 32) != len(selectors):
        raise RuntimeError(f"incomplete Multicall3 result at block {block}")
    values = []
    for i, size in enumerate((32, 32, 96)):
        item = start + number(start + i * 32)
        payload = item + number(item + 32)
        value = data[payload + 32 : payload + 32 + size]
        if number(item) != 1 or number(payload) != size or len(value) != size:
            raise RuntimeError(f"bad pair read for {selectors[i]} at block {block}")
        values.append(value)
    if [v[-20:].hex() for v in values[:2]] != [USDC[2:], WETH[2:]]:
        raise RuntimeError(f"unexpected token order for {POOL} at block {block}")
    return [int.from_bytes(values[2][:32], "big"), int.from_bytes(values[2][32:64], "big")]


def chain_rows(first, last):
    """Read every header and only this pair's Sync events, in contiguous pages."""
    rows = []
    next_block = first
    while next_block <= last:
        query = {
            "type": "evm", "fromBlock": next_block, "toBlock": last, "includeAllBlocks": True,
            "fields": {
                "block": {"number": True, "timestamp": True},
                "log": {"logIndex": True, "data": True},
            },
            "logs": [{"address": [POOL], "topic0": [SYNC]}],
        }
        lines = read_url(SQD, query).splitlines()
        if not lines:
            raise RuntimeError(f"no historical header at block {next_block}")
        for line in lines:
            entry = json.loads(line)
            block = entry["header"]["number"]
            if block != next_block or block > last:
                raise RuntimeError(f"expected block {next_block}, got {block}")
            events = []
            for log in entry.get("logs", []):
                data = bytes.fromhex(log["data"][2:])
                if len(data) != 64:
                    raise RuntimeError(f"bad Sync data at block {block}")
                usdc = int.from_bytes(data[:32], "big")
                weth = int.from_bytes(data[32:], "big")
                events.append([log["logIndex"], usdc, weth])
            events.sort()
            if len({event[0] for event in events}) != len(events):
                raise RuntimeError(f"duplicate Sync log index at block {block}")
            rows.append([block, entry["header"]["timestamp"], events])
            next_block += 1
    return rows


def price_page(first, last):
    """Get consecutive ETHUSDC one-second closes in micro-USDC per ETH (PF-19)."""
    url = (
        f"{BINANCE}?symbol=ETHUSDC&interval=1s&startTime={first * 1000}"
        f"&endTime={last * 1000 + 999}&limit=1000"
    )
    rows = json.loads(read_url(url))
    if len(rows) != last - first + 1:
        raise RuntimeError(f"incomplete Binance klines for seconds {first}..{last}")
    prices = []
    for second, row in enumerate(rows, first):
        if row[0] != second * 1000:
            raise RuntimeError(f"missing Binance kline for second {second}")
        whole, _, fraction = row[4].partition(".")
        prices.append(int(whole) * 10**6 + int((fraction + "000000")[:6]))
    return prices


def load_window(first_block=FIRST_BLOCK, last_block=LAST_BLOCK, *, offline=False):
    """Return opening (USDC, WETH), block timestamps, ordered Syncs, and prices.

    A Sync is (block, log index, USDC, WETH). The parent timestamp and the
    closing price one second after the window support both timing comparisons.
    """
    if not 0 < first_block <= last_block:
        raise ValueError("expected a nonempty range of positive block numbers")
    parent = first_block - 1
    initial = cached(f"reserves-{parent}", offline, opening_reserves, parent)
    rows = cached(f"chain-{parent}-{last_block}", offline, chain_rows, parent, last_block)
    timestamps = {block: timestamp for block, timestamp, _ in rows}
    if list(timestamps) != list(range(parent, last_block + 1)):
        raise RuntimeError("incomplete historical block range")
    if any(timestamps[b] <= timestamps[b - 1] for b in range(first_block, last_block + 1)):
        raise RuntimeError("incomplete or out-of-order block timestamps")
    syncs = [
        (block, index, usdc, weth)
        for block, _, events in rows if block >= first_block
        for index, usdc, weth in events
    ]

    prices = {}
    end = timestamps[last_block] + 1
    for first in range(timestamps[parent], end + 1, 1000):
        last = min(first + 999, end)
        page = cached(f"ethusdc-1s-{first}-{last}", offline, price_page, first, last)
        prices.update(enumerate(page, first))
    return tuple(initial), timestamps, syncs, prices
