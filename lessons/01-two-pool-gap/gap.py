#!/usr/bin/env python3
"""Lesson 1: the price gap between two constant-product pools.

Reads the WETH/USDC reserves of Uniswap V2 and SushiSwap at one block,
computes the best round trip (USDC -> WETH in the cheaper pool, WETH -> USDC
in the dearer pool) with the contracts' own integer arithmetic. A profitable
quote is compared with the cost of assumed gas units at that block's base fee.

Read-only: it makes `eth_call` requests and sends no transaction.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import math
import os
import tempfile
import time
import urllib.error
import urllib.request
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
DATA = Path(__file__).resolve().parent / "data"

# PF-1
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
USDC_DECIMALS = 6
WETH_DECIMALS = 18

# PF-2
FACTORIES = {
    "Uniswap V2": "0x5C69bEe701ef814a2B6a3EDD4B1652CB9cc5aA6f",
    "SushiSwap": "0xC0AEe478e3658e2610c5F7A4A2E1777cE9e4f2Ac",
}

SEL_GET_PAIR = "0xe6a43905"  # getPair(address,address)

# PF-3: pair reads
SEL_GET_RESERVES = "0x0902f1ac"  # getReserves()
SEL_TOKEN0 = "0x0dfe1681"  # token0()

# PF-22: Multicall3.aggregate3
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
AGGREGATE3 = "0x82ad56cb"

# PF-4: both pools keep 0.3% of the input.
FEE_NUM = 997
FEE_DEN = 1000


def retry_delay(header, attempt):
    delay = 2**attempt
    if header:
        try:
            seconds = int(header)
        except ValueError:
            try:
                seconds = parsedate_to_datetime(header).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                return delay
        return max(delay, seconds)
    return delay


def rate_limited(error):
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return error.get("code") == 429 or any(
        hint in message for hint in ("rate limit", "too many requests", "http 429")
    )


class Rpc:
    def __init__(self, url):
        self.url = url
        self.next_id = 1

    def call(self, method, params):
        request_id = self.next_id
        self.next_id += 1
        body = json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        ).encode()
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        for attempt in range(5):
            retry_after = None
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    reply = json.load(response)
            except urllib.error.HTTPError as error:
                if error.code != 429 or attempt == 4:
                    raise
                retry_after = error.headers.get("Retry-After") if error.headers else None
            else:
                reply_id = reply.get("id") if isinstance(reply, dict) else None
                if type(reply_id) is not int or reply_id != request_id:
                    raise RuntimeError(f"{method}: expected response ID {request_id}, got {reply_id!r}")
                if "error" not in reply:
                    return reply["result"]
                if attempt == 4 or not rate_limited(reply["error"]):
                    raise RuntimeError(f"{method} failed: {reply['error']}")
            time.sleep(retry_delay(retry_after, attempt))

    def eth_calls(self, calls, block_hash):
        """Require every call to succeed at this canonical block hash (PF-200)."""
        params = [
            {"to": MULTICALL3, "data": encode_aggregate3(calls)},
            {"blockHash": block_hash, "requireCanonical": True},
        ]
        return decode_aggregate3(self.call("eth_call", params), len(calls))


def word(value):
    """One 32-byte ABI word as hex, without 0x."""
    if isinstance(value, str):
        value = int(value, 16)
    return f"{value:064x}"


def encode_aggregate3(calls):
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        payload = data[2:]
        size = len(payload) // 2
        padded = payload.ljust((size + 31) // 32 * 64, "0")
        tail = word(target) + word(0) + word(96) + word(size) + padded
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    return AGGREGATE3 + word(32) + word(len(calls)) + "".join(heads + tails)


def decode_aggregate3(result, count):
    data = bytes.fromhex(result[2:])

    def number(position):
        chunk = data[position : position + 32]
        if len(chunk) != 32:
            raise ValueError("Truncated Multicall3 result")
        return int.from_bytes(chunk, "big")

    array = number(0)
    if number(array) != count:
        raise ValueError("Unexpected number of Multicall3 results")
    items = array + 32
    results = []
    for index in range(count):
        item = items + number(items + 32 * index)
        payload = item + number(item + 32)
        size = number(payload)
        body = data[payload + 32 : payload + 32 + size]
        if not number(item) or not size or len(body) != size:
            raise ValueError(f"Missing Multicall3 result for call {index}")
        results.append(body)
    return results


def read_pools(rpc, block_hash):
    lookup = SEL_GET_PAIR + word(USDC) + word(WETH)
    replies = rpc.eth_calls([(factory, lookup) for factory in FACTORIES.values()], block_hash)
    pairs = []
    for name, reply in zip(FACTORIES, replies):
        if len(reply) != 32 or not any(reply):
            raise ValueError(f"{name}: factory returned no USDC/WETH pair")
        pairs.append("0x" + reply[-20:].hex())

    calls = [(pair, selector) for pair in pairs for selector in (SEL_TOKEN0, SEL_GET_RESERVES)]
    replies = rpc.eth_calls(calls, block_hash)
    pools = []
    for name, pair, token0, reserves in zip(FACTORIES, pairs, replies[::2], replies[1::2]):
        if len(token0) != 32 or len(reserves) != 96:
            raise ValueError(f"{name}: invalid token0 or reserves")
        usdc = int.from_bytes(reserves[:32], "big")
        weth = int.from_bytes(reserves[32:64], "big")
        token = "0x" + token0[-20:].hex()
        if token == WETH.lower():
            usdc, weth = weth, usdc
        elif token != USDC.lower():
            raise ValueError(f"{name}: unexpected token0 {token}")
        pools.append((name, pair, usdc, weth))
    return pools


def read_snapshot(rpc, block=None, data_dir=DATA):
    """Return the block number, hash, base fee in wei per gas and both oriented pools."""
    header = None
    if block is None:
        header = rpc.call("eth_getBlockByNumber", ["latest", False])
        block = int(header["number"], 16)
    path = data_dir / f"block-{block}.json"
    if path.exists():
        cached = json.loads(path.read_text())
        if header is None or cached["hash"] == header["hash"]:
            pools = [tuple(pool) for pool in cached["pools"]]
            return block, cached["hash"], cached["base_fee_per_gas"], pools

    if header is None:
        header = rpc.call("eth_getBlockByNumber", [hex(block), False])
    if not header or int(header["number"], 16) != block:
        raise ValueError(f"Missing header for block {block}")
    base_fee = int(header["baseFeePerGas"], 16)
    pools = read_pools(rpc, header["hash"])
    snapshot = {"block": block, "hash": header["hash"], "base_fee_per_gas": base_fee, "pools": pools}
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data_dir) as temp:
        staged = Path(temp) / path.name
        staged.write_text(json.dumps(snapshot, indent=2) + "\n")
        staged.replace(path)
    return block, header["hash"], base_fee, pools


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4: UniswapV2Library.getAmountOut, including its rounding down."""
    amount_in_with_fee = amount_in * FEE_NUM
    return (amount_in_with_fee * reserve_out) // (reserve_in * FEE_DEN + amount_in_with_fee)


def best_input(buy_usdc, buy_weth, sell_usdc, sell_weth):
    """Return a USDC input with maximum positive integer profit, or zero.

    Without the two floors, the return is a*dx / (b + c*dx). Its profit
    peaks at (sqrt(a*b) - b) / c and bounds the integer profit from above.
    """
    a = FEE_NUM * FEE_NUM * sell_usdc * buy_weth
    b = FEE_DEN * FEE_DEN * buy_usdc * sell_weth
    c = FEE_NUM * (FEE_DEN * sell_weth + FEE_NUM * buy_weth)
    if a <= b:
        return 0
    peak = (math.isqrt(a * b) - b) // c

    def first_input_for(weth):
        # Solve the first swap for the least input that buys at least this much.
        numerator = FEE_DEN * buy_usdc * weth
        denominator = FEE_NUM * (buy_weth - weth)
        return (numerator + denominator - 1) // denominator

    best_dx = best_profit = 0
    for dx, step in ((peak, -1), (peak + 1, 1)):
        # The upper bound falls away from the peak on either side.
        while dx > 0 and a * dx // (b + c * dx) - dx > best_profit:
            weth = amount_out(dx, buy_usdc, buy_weth)
            # All inputs that buy this same amount earn most at the cheapest one.
            first = first_input_for(weth)
            profit = amount_out(weth, sell_weth, sell_usdc) - first
            if profit > best_profit:
                best_dx, best_profit = first, profit
            if step < 0:
                dx = first - 1
            elif weth + 1 < buy_weth:
                dx = first_input_for(weth + 1)
            else:
                break
    return best_dx


def fmt(amount, decimals, places):
    value = Decimal(f"{amount}e-{decimals}")
    return f"{value:,.{places}f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--block", type=int, help="block number (default: latest)")
    parser.add_argument(
        "--gas-units",
        type=int,
        default=200_000,
        help="assumed gas used by one two-swap transaction (default: 200000)",
    )
    args = parser.parse_args()
    if args.gas_units < 0:
        parser.error("--gas-units must be nonnegative")

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    block, block_hash, base_fee, pools = read_snapshot(rpc, args.block)

    print(f"block {block} ({block_hash})")
    print()
    for name, pair, usdc, weth in pools:
        price = usdc * 10**WETH_DECIMALS / (weth * 10**USDC_DECIMALS)
        print(f"{name:<11} {pair}")
        print(
            f"            reserves {fmt(usdc, USDC_DECIMALS, 6)} USDC"
            f" / {fmt(weth, WETH_DECIMALS, 18)} WETH   price {price:,.6f} USDC per WETH"
        )
    print()

    # Buy WETH where it is cheaper (fewer USDC per WETH), sell where it is dearer.
    first, second = pools
    if first[2] * second[3] <= second[2] * first[3]:
        buy, sell = first, second
    else:
        buy, sell = second, first
    cheaper = buy[2] * sell[3]
    dearer = sell[2] * buy[3]
    gap_bps = (dearer - cheaper) * 10_000 / cheaper
    fee_bps = (FEE_DEN**2 - FEE_NUM**2) * 10_000 / FEE_NUM**2

    print(f"cheaper in {buy[0]}, dearer in {sell[0]}")
    print(f"gap between the two prices   {gap_bps:8.2f} bps")
    print(f"two-fee threshold            {fee_bps:8.2f} bps")
    print()

    dx = best_input(buy[2], buy[3], sell[2], sell[3])
    if dx == 0:
        print("No integer input earns a positive profit before gas.")
        probe = 1_000 * 10**USDC_DECIMALS
        weth = amount_out(probe, buy[2], buy[3])
        back = amount_out(weth, sell[3], sell[2])
        print(
            f"Example: {fmt(probe, USDC_DECIMALS, 2)} USDC in"
            f" -> {fmt(weth, WETH_DECIMALS, 18)} WETH"
            f" -> {fmt(back, USDC_DECIMALS, 6)} USDC back"
            f" ({fmt(back - probe, USDC_DECIMALS, 6)} USDC)."
        )
        return

    weth_bought = amount_out(dx, buy[2], buy[3])
    usdc_back = amount_out(weth_bought, sell[3], sell[2])
    gross = usdc_back - dx

    gas_wei = base_fee * args.gas_units  # PF-6, assuming zero priority fee
    gas_usdc = gas_wei * buy[2] // buy[3]  # ETH priced at the buy pool's reserve ratio

    print(f"best input          {fmt(dx, USDC_DECIMALS, 6):>14} USDC")
    print(f"WETH bought         {fmt(weth_bought, WETH_DECIMALS, 18):>22} WETH")
    print(f"USDC returned       {fmt(usdc_back, USDC_DECIMALS, 6):>14} USDC")
    print(f"gross profit        {fmt(gross, USDC_DECIMALS, 6):>14} USDC")
    print(
        f"base-fee cost       {fmt(gas_usdc, USDC_DECIMALS, 6):>14} USDC"
        f"   ({args.gas_units:,} gas at {base_fee:,} wei/gas, zero priority fee)"
    )
    print(f"after base fee      {fmt(gross - gas_usdc, USDC_DECIMALS, 6):>14} USDC")


if __name__ == "__main__":
    main()
