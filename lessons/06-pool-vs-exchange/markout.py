#!/usr/bin/env python3
"""Lesson 6: what the pool's trades are worth at the exchange price.

Rebuilds every swap of the Uniswap V2 WETH/USDC pool over a recent window
from its Sync logs, reads the Binance ETHUSDC price at the time of each
swap's block, and values what the pool received and gave at that price.

A positive result on a swap means the pool traded at a better price than the
exchange showed. A negative one means the trader did. Summed over all swaps
this is what the pool's liquidity providers made or lost against simply
trading at the exchange price, fees included.

Read-only: `eth_getLogs` on Ethereum and public price history from Binance.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
BINANCE_URL = "https://data-api.binance.vision/api/v3/klines"  # PF-19
SYMBOL = "ETHUSDC"

# PF-2, PF-3: the Uniswap V2 USDC/WETH pair. token0 is USDC.
POOL = "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc"
# PF-5
SYNC_TOPIC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"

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


def http_json(url, body=None):
    headers = {"User-Agent": "onchain-arb-lesson"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=headers)
    # The public endpoints refuse some requests at random; a retry usually works.
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read()[:300].decode(errors="replace")
            if attempt == 3:
                raise RuntimeError(f"HTTP {error.code} from {url[:60]}: {detail}") from None
            time.sleep(1 + attempt)


class Rpc:
    def __init__(self, url):
        self.url = url
        self.next_id = 1

    def call(self, method, params):
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        ).encode()
        self.next_id += 1
        reply = http_json(self.url, body)
        if "error" in reply:
            raise RuntimeError(f"{method} failed: {reply['error']}")
        return reply["result"]


def fetch_syncs(rpc, first_block, last_block, chunk):
    """Sync events of the pool in on-chain order, each with its block's timestamp."""
    events = []
    timestamps = {}
    low = first_block
    while low <= last_block:
        high = min(low + chunk - 1, last_block)
        logs = rpc.call(
            "eth_getLogs",
            [{"address": POOL, "topics": [SYNC_TOPIC], "fromBlock": hex(low), "toBlock": hex(high)}],
        )
        for log in logs:
            block = int(log["blockNumber"], 16)
            if block not in timestamps:
                if "blockTimestamp" in log:
                    timestamps[block] = int(log["blockTimestamp"], 16)
                else:
                    header = rpc.call("eth_getBlockByNumber", [hex(block), False])
                    timestamps[block] = int(header["timestamp"], 16)
            data = log["data"][2:]
            events.append(
                {
                    "block": block,
                    "timestamp": timestamps[block],
                    "log_index": int(log["logIndex"], 16),
                    "tx_index": int(log["transactionIndex"], 16),
                    "usdc": int(data[0:64], 16),
                    "weth": int(data[64:128], 16),
                }
            )
        low = high + 1
    events.sort(key=lambda e: (e["block"], e["log_index"]))
    return events


def swaps_from_syncs(events):
    """Turn consecutive reserve snapshots into swaps.

    A swap moves the two reserves in opposite directions. A change that moves
    both the same way is liquidity being added or removed and is counted
    separately. `usdc` and `weth` in a swap are what the pool gained (positive)
    or gave up (negative).
    """
    swaps, other = [], 0
    for before, after in zip(events, events[1:]):
        usdc = after["usdc"] - before["usdc"]
        weth = after["weth"] - before["weth"]
        if (usdc > 0 and weth < 0) or (usdc < 0 and weth > 0):
            swaps.append(
                {
                    "timestamp": after["timestamp"],
                    "tx_index": after["tx_index"],
                    "usdc": usdc,
                    "weth": weth,
                }
            )
        else:
            other += 1
    return swaps, other


def fetch_prices(first_second, last_second):
    """Binance ETHUSDC 1-second closes as {unix second: micro-USDC per ETH} (PF-19)."""
    prices = {}
    start = first_second
    while start <= last_second:
        url = f"{BINANCE_URL}?symbol={SYMBOL}&interval=1s&startTime={start * 1000}&limit=1000"
        rows = http_json(url)
        if not rows:
            break
        for row in rows:
            prices[row[0] // 1000] = to_micro(row[4])
        start = rows[-1][0] // 1000 + 1
    return prices


def to_micro(price_text):
    """'1693.11000000' -> 1693110000, without going through a float."""
    whole, _, fraction = price_text.partition(".")
    return int(whole) * USDC_UNIT + int((fraction + "000000")[:6])


def price_at(prices, second):
    """The latest price at or before `second`. Looks back at most a minute."""
    for back in range(61):
        if second - back in prices:
            return prices[second - back]
    raise KeyError(f"no exchange price within a minute before {second}")


def pool_result(swap, price):
    """What the pool gained on a swap, in micro-USDC, valuing WETH at `price`."""
    return swap["usdc"] + swap["weth"] * price // WETH_UNIT


def fee_paid(swap, price):
    """The 0.3% the pool kept from the swap's input, in micro-USDC (PF-4)."""
    if swap["usdc"] > 0:
        return swap["usdc"] * FEE_NUM // FEE_DEN
    return swap["weth"] * FEE_NUM // FEE_DEN * price // WETH_UNIT


def chance_scale(swaps, prices, offset):
    """How far the total would typically move between two reading times by chance.

    Each swap's result changes by its WETH amount times the price move between
    the two times. If those changes were unrelated to one another, their sum
    would typically be about the square root of the sum of their squares.
    """
    total = 0
    for swap in swaps:
        move = price_at(prices, swap["timestamp"] + offset) - price_at(prices, swap["timestamp"])
        total += (swap["weth"] * move // WETH_UNIT) ** 2
    return int(total**0.5)


def quantile(sorted_values, q):
    return sorted_values[min(int(len(sorted_values) * q), len(sorted_values) - 1)]


def usdc(amount, places=2):
    return f"{amount / USDC_UNIT:,.{places}f}"


def share(part, whole):
    return f"{part / whole:.1%}" if whole else "n/a"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=9000, help="window length (default: 9000)")
    parser.add_argument("--to-block", type=int, help="last block of the window (default: latest)")
    parser.add_argument(
        "--chunk", type=int, default=3000, help="blocks per eth_getLogs request (default: 3000)"
    )
    args = parser.parse_args()

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    last_block = args.to_block
    if last_block is None:
        # Leave room for the 5-minute price after the last swap to exist.
        last_block = int(rpc.call("eth_blockNumber", []), 16) - 30
    first_block = last_block - args.blocks + 1

    events = fetch_syncs(rpc, first_block, last_block, args.chunk)
    swaps, other = swaps_from_syncs(events)
    if not swaps:
        raise SystemExit("No swaps in the window.")

    first_second = min(s["timestamp"] for s in swaps) + OFFSETS[0][0] - 60
    last_second = max(s["timestamp"] for s in swaps) + OFFSETS[-1][0]
    prices = fetch_prices(first_second, last_second)

    hours = (events[-1]["timestamp"] - events[0]["timestamp"]) / 3600
    volume = sum(abs(s["usdc"]) for s in swaps)
    print(f"Uniswap V2 WETH/USDC, blocks {first_block}..{last_block}")
    print(
        f"  {len(swaps):,} swaps over {hours:.1f} hours, volume {usdc(volume)} USDC,"
        f" {other} other reserve changes left out"
    )
    print()

    deviations = sorted(
        abs(e["usdc"] * WETH_UNIT / (e["weth"] * price_at(prices, e["timestamp"])) - 1) * 10_000
        for e in events[1:]
    )
    print("pool price against the Binance price, right after each reserve change")
    print(
        f"  distance: median {quantile(deviations, 0.5):.1f} bps"
        f"   90% {quantile(deviations, 0.9):.1f} bps   99% {quantile(deviations, 0.99):.1f} bps"
    )
    print()

    print("liquidity providers' result on those swaps, by when the Binance price is read")
    at_block = sum(pool_result(s, price_at(prices, s["timestamp"])) for s in swaps)
    for offset, label in OFFSETS:
        total = sum(pool_result(s, price_at(prices, s["timestamp"] + offset)) for s in swaps)
        line = f"  {label:<26} {usdc(total):>12} USDC"
        if offset != 0:
            line += (
                f"   {usdc(total - at_block):>10} from the block-time figure,"
                f" chance alone about {usdc(chance_scale(swaps, prices, offset))}"
            )
        print(line)
    print()

    lost = {"count": 0, "volume": 0, "sum": 0, "top": 0}
    gained = {"count": 0, "volume": 0, "sum": 0, "top": 0}
    fees = 0
    for swap in swaps:
        price = price_at(prices, swap["timestamp"])
        result = pool_result(swap, price)
        fees += fee_paid(swap, price)
        group = lost if result < 0 else gained
        group["count"] += 1
        group["volume"] += abs(swap["usdc"])
        group["sum"] += result
        if swap["tx_index"] < TOP_POSITIONS:
            group["top"] += 1
    total = lost["sum"] + gained["sum"]

    print("split at the block's timestamp")
    for label, group in (("swaps the pool lost on  ", lost), ("swaps the pool gained on", gained)):
        print(
            f"  {label} {group['count']:5,}  ({share(group['count'], len(swaps))} of swaps,"
            f" {share(group['volume'], volume)} of volume)   {usdc(group['sum']):>12} USDC"
            f"   {share(group['top'], group['count'])} in the first {TOP_POSITIONS} positions"
        )
    print()
    print("the same result as fees minus what was given away")
    print(f"  fees the pool kept (0.3% of input)       {usdc(fees):>12} USDC")
    print(f"  given away to better prices, before fees {usdc(fees - total):>12} USDC")
    print(f"  result                                   {usdc(total):>12} USDC")

    pool_value = 2 * events[-1]["usdc"]
    print()
    print(
        f"pool value about {usdc(pool_value, 0)} USDC;"
        f" the result is {total / pool_value * 10_000:+.2f} bps of it over {hours:.1f} hours"
    )


if __name__ == "__main__":
    main()
