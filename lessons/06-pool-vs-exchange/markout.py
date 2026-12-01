#!/usr/bin/env python3
"""Lesson 6: what the pool's trades are worth at the exchange price.

Reads swaps from the Uniswap V2 WETH/USDC pair's Swap logs and post-change
reserves from its Sync logs. The markout values each swap's net token flows
at the Binance ETHUSDC reference price. Positive values favor the pool.

Read-only: `eth_getLogs` on Ethereum and public price history from Binance.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import os
import time
from fractions import Fraction
from math import isqrt
from pathlib import Path
from urllib.parse import urlsplit

from evidence import http_json, retry_on_resume

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_RPC_URL = "https://rpc.mevblocker.io/archive"
DEFAULT_CHECK_RPC_URL = "https://eth.drpc.org"
CHECK_PAGE_BLOCKS = 100
BINANCE_URL = "https://data-api.binance.vision/api/v3/klines"  # PF-19
SYMBOL = "ETHUSDC"

# PF-149: the Uniswap V2 USDC/WETH pair address and token order.
POOL = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"
# PF-5
SYNC_TOPIC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
# PF-125
SWAP_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"

USDC_UNIT = 10**6
WETH_UNIT = 10**18
FEE_NUM, FEE_DEN = 3, 1000  # PF-4: the pool keeps 0.3% of the input
TOP_POSITIONS = 3

# When the exchange price is read, in seconds relative to the block's timestamp.
OFFSETS = [
    (-12, "12 s before the block"),
    (0, "at the block's timestamp"),
    (12, "12 s after"),
    (60, "1 min after"),
    (300, "5 min after"),
]


class Rpc:
    def __init__(self, url, *, offline=False):
        self.url = url
        self.offline = offline
        self.next_id = 1

    def call(self, method, params):
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.next_id += 1
        reply = http_json(self.url, request, data_dir=DATA_DIR, offline=self.offline,
                          refresh=method == "eth_blockNumber")
        return reply["result"]

    def retry_page(self, method, params):
        if not self.offline:
            retry_on_resume(self.url, {"method": method, "params": params}, data_dir=DATA_DIR)


def header_timestamp(rpc, block, block_hash):
    """Only use a header for the exact block that produced the log."""
    params = [block_hash, False]
    header = rpc.call("eth_getBlockByHash", params)
    if ((header.get("hash") or "").lower() != block_hash
            or int(header["number"], 16) != block):
        rpc.retry_page("eth_getBlockByHash", params)
        raise RuntimeError(f"header does not match block {block} and hash {block_hash}")
    return int(header["timestamp"], 16)


def log_records(logs, low, high):
    """Order the requested logs by their on-chain positions for comparison."""
    records = []
    for log in logs:
        block = int(log["blockNumber"], 16)
        topics = tuple(topic.lower() for topic in log["topics"])
        if (log.get("removed") or log["address"].lower() != POOL or not low <= block <= high
                or not topics or topics[0] not in (SYNC_TOPIC, SWAP_TOPIC)):
            raise RuntimeError(f"log outside the requested filter at blocks {low}..{high}")
        records.append((block, int(log["logIndex"], 16), log["blockHash"].lower(),
                        int(log["transactionIndex"], 16), log["transactionHash"].lower(),
                        topics, log["data"].lower()))
    return sorted(records)


def log_params(low, high):
    return [{"address": POOL, "topics": [[SYNC_TOPIC, SWAP_TOPIC]],
             "fromBlock": hex(low), "toBlock": hex(high)}]


def checked_logs(rpc, check_rpc, low, high):
    params = log_params(low, high)
    logs = rpc.call("eth_getLogs", params)
    primary = log_records(logs, low, high)
    timestamps = {(int(log["blockNumber"], 16), int(log["logIndex"], 16)):
                  int(log["blockTimestamp"], 16) for log in logs if log.get("blockTimestamp") is not None}
    for start in range(low, high + 1, CHECK_PAGE_BLOCKS):
        end = min(start + CHECK_PAGE_BLOCKS - 1, high)
        check_params = log_params(start, end)
        checked = check_rpc.call("eth_getLogs", check_params)
        expected = [record for record in primary if start <= record[0] <= end]
        records = log_records(checked, start, end)
        timestamps_match = True
        for log in checked:
            position = (int(log["blockNumber"], 16), int(log["logIndex"], 16))
            if position in timestamps and log.get("blockTimestamp") is not None:
                if timestamps[position] != int(log["blockTimestamp"], 16):
                    timestamps_match = False
        if records != expected or not timestamps_match:
            rpc.retry_page("eth_getLogs", params)
            check_rpc.retry_page("eth_getLogs", check_params)
            raise RuntimeError(f"providers disagree on logs at blocks {start}..{end}")
    return logs


def fetch_events(rpc, first_block, last_block, chunk, *, check_rpc=None):
    """Return the in-window Sync snapshots and Swap flows, each in on-chain order."""
    if check_rpc is None:
        check_rpc = Rpc(os.environ.get("CHECK_RPC_URL", DEFAULT_CHECK_RPC_URL), offline=rpc.offline)
    if urlsplit(rpc.url).hostname == urlsplit(check_rpc.url).hostname:
        raise ValueError("Choose different providers for RPC_URL and CHECK_RPC_URL")
    syncs, swaps = [], []
    timestamps = {}
    positions = {}
    low = first_block
    while low <= last_block:
        high = min(low + chunk - 1, last_block)
        for log in checked_logs(rpc, check_rpc, low, high):
            block = int(log["blockNumber"], 16)
            index = int(log["logIndex"], 16)
            tx_index = int(log["transactionIndex"], 16)
            topic = log["topics"][0].lower()
            if (block, index) in positions:
                raise RuntimeError(f"duplicate log index {index} at block {block}")
            positions[block, index] = (topic, tx_index)
            block_hash = (log.get("blockHash") or "").lower()
            if log.get("blockTimestamp") is not None:
                timestamp = int(log["blockTimestamp"], 16)
            elif block_hash in timestamps:
                timestamp = timestamps[block_hash]
            else:
                if not block_hash:
                    raise RuntimeError(f"log at block {block} has neither a timestamp nor a hash")
                timestamp = header_timestamp(rpc, block, block_hash)
            if block_hash:
                timestamps[block_hash] = timestamp
            data = log["data"][2:]
            amounts = [int(data[i:i + 64], 16) for i in range(0, len(data), 64)]
            event = {
                "block": block,
                "timestamp": timestamp,
                "log_index": index,
                "tx_index": tx_index,
            }
            if topic == SYNC_TOPIC:
                event["usdc"], event["weth"] = amounts
                syncs.append(event)
            else:
                usdc_in, weth_in, usdc_out, weth_out = amounts
                event.update(usdc=usdc_in - usdc_out, weth=weth_in - weth_out,
                             usdc_in=usdc_in, weth_in=weth_in)
                swaps.append(event)
        low = high + 1
    # The pair emits Sync immediately before Swap (PF-150). RPC rows may arrive unordered.
    for swap in swaps:
        block, index = swap["block"], swap["log_index"]
        if positions.get((block, index - 1)) != (SYNC_TOPIC, swap["tx_index"]):
            raise RuntimeError(f"Swap at block {block} log {index} lacks its preceding Sync")
    for events in (syncs, swaps):
        events.sort(key=lambda e: (e["block"], e["log_index"]))
    return syncs, swaps


def fetch_prices(first_second, last_second, *, offline=False):
    """Index each close by its first usable whole second (PF-19, PF-84)."""
    prices = {}
    if last_second > time.time():
        raise ValueError("The last comparison time is still in the future. Choose an earlier block.")
    # Binance paginates by open time. The candle open at T-1 closes just before T.
    start_ms = (first_second - 1) * 1000
    end_ms = last_second * 1000 - 1
    while start_ms <= end_ms:
        url = (
            f"{BINANCE_URL}?symbol={SYMBOL}&interval=1s&startTime={start_ms}"
            f"&endTime={end_ms}&limit=1000"
        )
        rows = http_json(url, data_dir=DATA_DIR, offline=offline)
        if not rows:
            break
        for row in rows:
            opened, closed = row[0], row[6]
            if opened % 1000 or closed != opened + 999:
                raise ValueError(f"unexpected {SYMBOL} candle interval {opened}..{closed}")
            if opened < start_ms:
                raise ValueError(f"duplicate or out-of-order {SYMBOL} candle at {opened}")
            available_second = opened // 1000 + 1
            if first_second <= available_second <= last_second:
                prices[available_second] = to_micro(row[4])
            start_ms = opened + 1000
    return prices


def to_micro(price_text):
    """'1693.11000000' -> 1693110000, without going through a float."""
    whole, _, fraction = price_text.partition(".")
    return int(whole) * USDC_UNIT + int((fraction + "000000")[:6])


def price_at(prices, second):
    """The latest candle close within 60 seconds of the requested whole second."""
    # A close indexed at second - 60 is already 60.001 seconds old (PF-84).
    for back in range(60):
        if second - back in prices:
            return prices[second - back]
    raise KeyError(f"no exchange price within a minute before {second}")


def pool_result(swap, price):
    """What the pool gained on a swap, in micro-USDC, valuing WETH at `price`."""
    return swap["usdc"] + swap["weth"] * price // WETH_UNIT


def fee_paid(swap, price):
    """Value the fee on both gross inputs, rounded down to micro-USDC (PF-4, PF-125)."""
    inputs = swap["usdc_in"] * WETH_UNIT + swap["weth_in"] * price
    return inputs * FEE_NUM // (WETH_UNIT * FEE_DEN)


def chance_scale(swaps, prices, offset):
    """Root sum of squared changes in swap results, in micro-USDC."""
    total = 0
    for swap in swaps:
        second = swap["timestamp"]
        before = swap["weth"] * price_at(prices, second) // WETH_UNIT
        after = swap["weth"] * price_at(prices, second + offset) // WETH_UNIT
        total += (after - before) ** 2
    return isqrt(total)


def distance_bps(event, price):
    """Absolute distance from the Binance price, as an exact fraction of a basis point."""
    if not event["usdc"] or not event["weth"]:
        raise ValueError("Cannot compare pool prices with a zero reserve")
    return abs(Fraction(event["usdc"] * WETH_UNIT, event["weth"] * price) - 1) * 10_000


def percentile(sorted_values, percent):
    return sorted_values[min(len(sorted_values) * percent // 100, len(sorted_values) - 1)]


def usdc(amount, places=2):
    return f"{amount / USDC_UNIT:,.{places}f}"


def share(part, whole):
    if not whole:
        return "n/a"
    if 0 < part * 1000 < whole:
        return "<0.1%"
    return f"{part / whole:.1%}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=9000, help="window length (default: 9000)")
    parser.add_argument("--to-block", type=int, help="last block of the window (default: latest)")
    parser.add_argument(
        "--chunk", type=int, default=3000, help="blocks per eth_getLogs request (default: 3000)"
    )
    parser.add_argument("--offline", action="store_true", help="read only recorded HTTP replies")
    args = parser.parse_args()

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL), offline=args.offline)
    last_block = args.to_block
    if last_block is None:
        # Leave room for the 5-minute price after the last swap to exist.
        last_block = int(rpc.call("eth_blockNumber", []), 16) - 30
    first_block = last_block - args.blocks + 1

    if args.blocks < 1 or args.chunk < 1 or first_block < 0:
        parser.error("choose a positive block count and chunk size within chain history")
    events, swaps = fetch_events(rpc, first_block, last_block, args.chunk)
    if not swaps:
        raise SystemExit("No swaps in the window.")

    first_second = min(events[0]["timestamp"], swaps[0]["timestamp"] + OFFSETS[0][0]) - 60
    last_second = max(events[-1]["timestamp"], swaps[-1]["timestamp"] + OFFSETS[-1][0])
    prices = fetch_prices(first_second, last_second, offline=args.offline)
    deviations = sorted(distance_bps(e, price_at(prices, e["timestamp"])) for e in events)

    hours = (events[-1]["timestamp"] - events[0]["timestamp"]) / 3600
    volume = sum(abs(s["usdc"]) for s in swaps)
    print(f"Uniswap V2 WETH/USDC, blocks {first_block}..{last_block}")
    print(
        f"  {len(swaps):,} swaps, volume {usdc(volume, 6)} USDC,"
        f" {len(events):,} Sync logs ({len(events) - len(swaps)} without a swap)"
    )
    print(f"  first to last Sync: {events[0]['timestamp']}..{events[-1]['timestamp']} ({hours:.1f} hours)")
    print()

    print("pool price against the Binance price, right after each reserve change")
    print(
        f"  distance: median {float(percentile(deviations, 50)):.1f} bps"
        f"   90% {float(percentile(deviations, 90)):.1f} bps"
        f"   99% {float(percentile(deviations, 99)):.1f} bps"
    )
    print()

    print("pool result on those swaps, by when the Binance price is read")
    at_block = sum(pool_result(s, price_at(prices, s["timestamp"])) for s in swaps)
    for offset, label in OFFSETS:
        total = sum(pool_result(s, price_at(prices, s["timestamp"] + offset)) for s in swaps)
        line = f"  {label:<26} {usdc(total, 6):>14} USDC"
        if offset != 0:
            line += (
                f"   {usdc(total - at_block, 6):>12} from the block-time figure,"
                f" root sum of squared changes {usdc(chance_scale(swaps, prices, offset))}"
            )
        print(line)
    print()

    lost = {"count": 0, "volume": 0, "sum": 0, "top": 0}
    gained = {"count": 0, "volume": 0, "sum": 0, "top": 0}
    even = {"count": 0, "volume": 0, "sum": 0, "top": 0}
    fees = 0
    for swap in swaps:
        price = price_at(prices, swap["timestamp"])
        result = pool_result(swap, price)
        fees += fee_paid(swap, price)
        if result < 0:
            group = lost
        elif result > 0:
            group = gained
        else:
            group = even
        group["count"] += 1
        group["volume"] += abs(swap["usdc"])
        group["sum"] += result
        if swap["tx_index"] < TOP_POSITIONS:
            group["top"] += 1
    total = lost["sum"] + gained["sum"]

    print("split at the block's timestamp")
    for label, group in (
        ("swaps the pool lost on", lost),
        ("swaps the pool gained on", gained),
        ("break-even swaps", even),
    ):
        print(
            f"  {label:24} {group['count']:5,}  ({share(group['count'], len(swaps))} of swaps,"
            f" {share(group['volume'], volume)} of volume)   {usdc(group['sum'], 6):>14} USDC"
            f" on {usdc(group['volume'], 6)} USDC of volume"
            f"   {share(group['top'], group['count'])} in the first {TOP_POSITIONS} positions"
        )
    print()
    print("pool result before and after trading fees")
    print(f"  result before fees   {usdc(total - fees, 6):>14} USDC")
    print(f"  fees on swap inputs  {usdc(fees, 6):>14} USDC")
    print(f"  result with fees     {usdc(total, 6):>14} USDC")

    pool_value = 2 * events[-1]["usdc"]
    print()
    print(
        f"pool value about {usdc(pool_value, 0)} USDC;"
        f" the result is {total / pool_value * 10_000:+.4f} bps of it over {hours:.1f} hours"
    )


if __name__ == "__main__":
    main()
