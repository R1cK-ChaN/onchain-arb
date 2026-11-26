#!/usr/bin/env python3
"""Lesson 1: the price gap between two constant-product pools.

Reads the WETH/USDC reserves of Uniswap V2 and SushiSwap at one block,
computes the best round trip (USDC -> WETH in the cheaper pool, WETH -> USDC
in the dearer pool) with the contracts' own integer arithmetic, and compares
the result with the gas it would cost.

Read-only: it makes `eth_call` requests and sends no transaction.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import math
import os
import urllib.request

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"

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

# PF-3: function selectors
SEL_GET_PAIR = "0xe6a43905"  # getPair(address,address)
SEL_GET_RESERVES = "0x0902f1ac"  # getReserves()
SEL_TOKEN0 = "0x0dfe1681"  # token0()

# PF-4: both pools keep 0.3% of the input.
FEE_NUM = 997
FEE_DEN = 1000


class Rpc:
    def __init__(self, url):
        self.url = url
        self.next_id = 1

    def call(self, method, params):
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        ).encode()
        self.next_id += 1
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            reply = json.load(response)
        if "error" in reply:
            raise RuntimeError(f"{method} failed: {reply['error']}")
        return reply["result"]

    def eth_call(self, to, data, block_hex):
        return self.call("eth_call", [{"to": to, "data": data}, block_hex])


def pad_address(address):
    return address[2:].lower().rjust(64, "0")


def word(hex_data, index):
    """The index-th 32-byte word of an ABI-encoded reply, as an integer."""
    start = 2 + 64 * index
    return int(hex_data[start : start + 64], 16)


def read_pool(rpc, name, factory, block_hex):
    """Return (pair address, USDC reserve, WETH reserve) at the block."""
    reply = rpc.eth_call(factory, SEL_GET_PAIR + pad_address(USDC) + pad_address(WETH), block_hex)
    pair = "0x" + reply[-40:]
    if int(pair, 16) == 0:
        raise RuntimeError(f"{name}: factory has no USDC/WETH pair")

    token0 = "0x" + rpc.eth_call(pair, SEL_TOKEN0, block_hex)[-40:]
    reserves = rpc.eth_call(pair, SEL_GET_RESERVES, block_hex)
    reserve0, reserve1 = word(reserves, 0), word(reserves, 1)
    if token0.lower() == USDC.lower():
        return pair, reserve0, reserve1
    return pair, reserve1, reserve0


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4: UniswapV2Library.getAmountOut, including its rounding down."""
    amount_in_with_fee = amount_in * FEE_NUM
    return (amount_in_with_fee * reserve_out) // (reserve_in * FEE_DEN + amount_in_with_fee)


def best_input(buy_usdc, buy_weth, sell_usdc, sell_weth):
    """USDC input that maximises the round-trip profit, or 0 if none exists.

    The round trip returns a*dx / (b + c*dx) for an input dx, with the
    constants below (each scaled by FEE_DEN**2). Setting the derivative of
    profit to zero gives dx = (sqrt(a*b) - b) / c, which is positive only
    when a > b, that is, when the gap is wider than the two fees.
    """
    a = FEE_NUM * FEE_NUM * sell_usdc * buy_weth
    b = FEE_DEN * FEE_DEN * buy_usdc * sell_weth
    c = FEE_NUM * (FEE_DEN * sell_weth + FEE_NUM * buy_weth)
    if a <= b:
        return 0
    return (math.isqrt(a * b) - b) // c


def fmt(amount, decimals, places):
    return f"{amount / 10**decimals:,.{places}f}"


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

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    block = args.block if args.block is not None else int(rpc.call("eth_blockNumber", []), 16)
    block_hex = hex(block)

    pools = []
    for name, factory in FACTORIES.items():
        pair, usdc, weth = read_pool(rpc, name, factory, block_hex)
        pools.append((name, pair, usdc, weth))

    print(f"block {block}")
    print()
    for name, pair, usdc, weth in pools:
        price = usdc * 10**WETH_DECIMALS / (weth * 10**USDC_DECIMALS)
        print(f"{name:<11} {pair}")
        print(
            f"            reserves {fmt(usdc, USDC_DECIMALS, 0):>14} USDC"
            f" / {fmt(weth, WETH_DECIMALS, 2):>10} WETH   price {price:,.2f} USDC per WETH"
        )
    print()

    # Buy WETH where it is cheaper (fewer USDC per WETH), sell where it is dearer.
    first, second = pools
    if first[2] * second[3] <= second[2] * first[3]:
        buy, sell = first, second
    else:
        buy, sell = second, first
    buy_price = buy[2] / buy[3]
    sell_price = sell[2] / sell[3]
    gap_bps = (sell_price / buy_price - 1) * 10_000
    fee_bps = (FEE_DEN * FEE_DEN / (FEE_NUM * FEE_NUM) - 1) * 10_000

    print(f"cheaper in {buy[0]}, dearer in {sell[0]}")
    print(f"gap between the two prices   {gap_bps:8.2f} bps")
    print(f"gap the two fees consume     {fee_bps:8.2f} bps")
    print()

    dx = best_input(buy[2], buy[3], sell[2], sell[3])
    if dx == 0:
        print("The gap is inside the fee band: every round trip loses money.")
        probe = 1_000 * 10**USDC_DECIMALS
        back = amount_out(amount_out(probe, buy[2], buy[3]), sell[3], sell[2])
        print(
            f"Example: {fmt(probe, USDC_DECIMALS, 2)} USDC in"
            f" -> {fmt(back, USDC_DECIMALS, 2)} USDC back"
            f" ({fmt(back - probe, USDC_DECIMALS, 2)} USDC)."
        )
        return

    weth_bought = amount_out(dx, buy[2], buy[3])
    usdc_back = amount_out(weth_bought, sell[3], sell[2])
    gross = usdc_back - dx

    gas_price = int(rpc.call("eth_gasPrice", []), 16)
    gas_wei = gas_price * args.gas_units
    gas_usdc = gas_wei * buy[2] // buy[3]  # ETH priced at the buy pool's reserve ratio

    print(f"best input          {fmt(dx, USDC_DECIMALS, 2):>14} USDC")
    print(f"WETH bought         {fmt(weth_bought, WETH_DECIMALS, 6):>14} WETH")
    print(f"USDC returned       {fmt(usdc_back, USDC_DECIMALS, 2):>14} USDC")
    print(f"gross profit        {fmt(gross, USDC_DECIMALS, 2):>14} USDC")
    print(
        f"gas cost            {fmt(gas_usdc, USDC_DECIMALS, 2):>14} USDC"
        f"   ({args.gas_units:,} gas at {gas_price / 1e9:.2f} gwei, current price)"
    )
    print(f"net of gas          {fmt(gross - gas_usdc, USDC_DECIMALS, 2):>14} USDC")


if __name__ == "__main__":
    main()
