#!/usr/bin/env python3
"""Lesson 11: cycles of two and three pools through WETH, sized and ranked.

Lesson 9 compared two pools of the same pair. This script takes every
SushiSwap pair, adds the Uniswap V2 pool of the same two tokens, and walks
every cycle WETH -> A -> WETH and WETH -> A -> B -> WETH those pools allow.
For each cycle, at one block, it works out

- the rate at zero size: what one unit returns before it moves any price,
- the input with the largest profit, from a closed form (Wang et al., 2021),
- that profit by the integer swap formula, and what is left after gas.

It then ranks the cycles twice, by rate and by profit, to show that the two
orders have little to do with each other.

Read-only: `eth_call` and `eth_getBlockByNumber`, all at one block number,
carried a few hundred at a time by Multicall3 (PF-22). Protocol facts are
cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import math
import os
import time
import urllib.error
import urllib.request
from fractions import Fraction

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"

# PF-2
UNISWAP_FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"
SUSHISWAP_FACTORY = "0xc0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac"
# PF-1
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH_DECIMALS = 18
USDC_DECIMALS = 6

# PF-4: a swap keeps 0.3% of its input.
FEE_NUM = 997
FEE_DEN = 1000
FEE = Fraction(FEE_NUM, FEE_DEN)

# Function selectors: the first four bytes of keccak256 of each signature.
ALL_PAIRS_LENGTH = "0x574f2ba3"  # allPairsLength()
ALL_PAIRS = "0x1e3dd18b"  # allPairs(uint256)
TOKEN0 = "0x0dfe1681"  # token0()
TOKEN1 = "0xd21220a7"  # token1()
GET_PAIR = "0xe6a43905"  # getPair(address,address)
GET_RESERVES = "0x0902f1ac"  # getReserves()
SYMBOL = "0x95d89b41"  # symbol()

# PF-22: many calls carried by one eth_call.
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"
AGGREGATE3 = "0x82ad56cb"  # aggregate3((address,bool,bytes)[])

ZERO_ADDRESS = "0x" + "0" * 40

# Gas of one cycle, by number of pools, including the 21,000 every transaction
# pays. Two pools: lesson 3. Three pools: measured by this lesson's fork test.
CYCLE_GAS = {2: 177_185, 3: 235_121}

CALLS_PER_REQUEST = 300
PAUSE = 0.25  # seconds between requests; the public endpoint limits the rate


class Rpc:
    def __init__(self, url):
        self.url = url

    def call(self, method, params):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        request = urllib.request.Request(
            self.url,
            data=body.encode(),
            headers={"Content-Type": "application/json", "User-Agent": "lesson-script"},
        )
        # The public endpoint refuses requests when they come too fast (HTTP
        # 429) and some at random; waiting and asking again works.
        for attempt in range(6):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    reply = json.load(response)
                break
            except (urllib.error.URLError, TimeoutError) as error:
                if attempt == 5:
                    raise RuntimeError(f"{method} failed: {error}") from None
                time.sleep(5 * (attempt + 1))
        if "error" in reply:
            raise RuntimeError(f"{method} failed: {reply['error']}")
        return reply["result"]

    def eth_calls(self, calls, block):
        """Many read calls at one block, carried by Multicall3 (PF-22). Returns
        one hex result per call, or None where the call failed."""
        results = []
        for start in range(0, len(calls), CALLS_PER_REQUEST):
            chunk = calls[start : start + CALLS_PER_REQUEST]
            reply = self.call(
                "eth_call", [{"to": MULTICALL3, "data": encode_aggregate3(chunk)}, hex(block)]
            )
            results.extend(decode_aggregate3(reply))
            time.sleep(PAUSE)
        if len(results) != len(calls):
            raise RuntimeError(f"asked for {len(calls)} calls, got {len(results)} results")
        return results


def encode_aggregate3(calls):
    """Calldata of Multicall3.aggregate3 for (target, calldata) pairs, each
    allowed to fail. PF-22."""
    heads, tails = [], []
    offset = 32 * len(calls)
    for target, data in calls:
        payload = data[2:]
        size = len(payload) // 2
        padded = payload.ljust(-(-size // 32) * 64, "0")
        tail = word(target) + word(1) + word(96) + word(size) + padded
        heads.append(word(offset))
        tails.append(tail)
        offset += len(tail) // 2
    return AGGREGATE3 + word(32) + word(len(calls)) + "".join(heads) + "".join(tails)


def decode_aggregate3(result):
    """The (success, returnData) array of aggregate3 as hex strings, with None
    for a call that failed or returned nothing."""
    data = bytes.fromhex(result[2:])

    def number(position):
        return int.from_bytes(data[position : position + 32], "big")

    array = number(0)
    items = array + 32
    decoded = []
    for index in range(number(array)):
        item = items + number(items + 32 * index)
        payload = item + number(item + 32)
        size = number(payload)
        if number(item) and size:
            decoded.append("0x" + data[payload + 32 : payload + 32 + size].hex())
        else:
            decoded.append(None)
    return decoded


def word(value):
    """A number or an address as one 32-byte ABI word, without 0x."""
    if isinstance(value, str):
        return value[2:].rjust(64, "0")
    return f"{value:064x}"


def decode_address(result):
    return "0x" + result[-40:].lower()


def decode_reserves(result):
    """PF-3, PF-20: (reserve0, reserve1, time of the last change), or None."""
    if not result or len(result) < 2 + 3 * 64:
        return None
    data = result[2:]
    return int(data[0:64], 16), int(data[64:128], 16), int(data[128:192], 16)


def decode_symbol(result):
    """A token symbol for display. Tokens return a string or a bytes32; some
    return neither."""
    if not result or len(result) < 2 + 64:
        return "?"
    data = bytes.fromhex(result[2:])
    if len(data) >= 96 and int.from_bytes(data[0:32], "big") == 32:
        length = int.from_bytes(data[32:64], "big")
        raw = data[64 : 64 + min(length, 32)]
    else:
        raw = data[0:32].rstrip(b"\x00")
    if not raw:
        return "?"
    return "".join(chr(byte) if 33 <= byte <= 126 else "?" for byte in raw)[:12]


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4: UniswapV2Library.getAmountOut, including its rounding down."""
    amount_in_with_fee = amount_in * FEE_NUM
    return (amount_in_with_fee * reserve_out) // (reserve_in * FEE_DEN + amount_in_with_fee)


def fold(hops):
    """A path of constant-product pools as one virtual pool (E0, E1).

    `hops` lists (reserve in, reserve out) along the path. Sending `d` in
    returns FEE * E1 * d / (E0 + FEE * d), which has the form of a single swap
    (PF-4, without its rounding). Adding a pool (x, y) to a path (E0, E1) gives
    E0 * x / (x + FEE * E1) and FEE * E1 * y / (x + FEE * E1). This is the
    recursion of Wang et al., "Cyclic Arbitrage in Decentralized Exchanges"
    (arXiv:2105.02784), written per hop. Exact: the values are fractions.
    """
    e0, e1 = Fraction(hops[0][0]), Fraction(hops[0][1])
    for x, y in hops[1:]:
        through = x + FEE * e1
        e0, e1 = e0 * x / through, FEE * e1 * y / through
    return e0, e1


def zero_size_rate(hops):
    """What one unit returns before it moves any price: the product of the
    pool prices along the path, each after its fee. A cycle can gain only if
    this is above 1. Its negative logarithm is the weight that negative-cycle
    search adds up."""
    e0, e1 = fold(hops)
    return FEE * e1 / e0


def best_input(hops):
    """The input with the largest profit around a cycle, or 0 if there is none.

    The folded pool returns FEE * E1 * d / (E0 + FEE * d). Its profit is
    largest where the marginal return is 1: d = (sqrt(FEE * E0 * E1) - E0) / FEE.
    """
    e0, e1 = fold(hops)
    if FEE * e1 <= e0:
        return 0
    product = FEE * e0 * e1
    root = Fraction(math.isqrt(product.numerator * product.denominator), product.denominator)
    return max(int((root - e0) / FEE), 0)


def simulate(hops, amount):
    """What comes back from `amount` in, hop by hop, with the contract's
    integer rounding at every hop (PF-4)."""
    for reserve_in, reserve_out in hops:
        amount = amount_out(amount, reserve_in, reserve_out)
    return amount


def enumerate_cycles(pools):
    """Every cycle WETH -> A -> WETH and WETH -> A -> B -> WETH over `pools`.

    Yields {"pools", "tokens", "hops"}: the pools in the order they are used,
    the token that goes into each, and (reserve in, reserve out) for each.
    Pools without reserves are left out. A three-pool cycle is walked both
    ways round.
    """
    with_weth, without_weth = {}, {}
    for pool in pools:
        if not pool["r0"] or not pool["r1"]:
            continue
        pair = (pool["token0"], pool["token1"])
        if WETH in pair:
            token = pair[1] if pair[0] == WETH else pair[0]
            with_weth.setdefault(token, []).append(pool)
        else:
            without_weth.setdefault(pair, []).append(pool)

    def cycle(route, tokens):
        hops = []
        for pool, token_in in zip(route, tokens):
            forward = pool["token0"] == token_in
            hops.append((pool["r0"], pool["r1"]) if forward else (pool["r1"], pool["r0"]))
        return {"pools": list(route), "tokens": list(tokens), "hops": hops}

    for token, choices in with_weth.items():
        for first in choices:
            for second in choices:
                if first is not second:
                    yield cycle((first, second), (WETH, token))
    for (a, b), middles in without_weth.items():
        for middle in middles:
            for pool_a in with_weth.get(a, ()):
                for pool_b in with_weth.get(b, ()):
                    yield cycle((pool_a, middle, pool_b), (WETH, a, b))
                    yield cycle((pool_b, middle, pool_a), (WETH, b, a))


def measure_cycle(cycle, now, gas_cost):
    """Rate, best input and profit of one cycle, and how long its quietest
    pool has stood still. Amounts are in wei."""
    hops = cycle["hops"]
    dx = best_input(hops)
    profit = simulate(hops, dx) - dx if dx else 0
    return {
        **cycle,
        "rate": zero_size_rate(hops),
        "input": dx,
        "profit": max(profit, 0),
        "net": max(profit, 0) - gas_cost,
        # How long the quietest pool of the cycle has gone without a change
        # (PF-20). Taking the cycle would change every pool in it, so nobody
        # has taken a cycle through that pool for at least this long.
        "quiet": now - min(pool["ts"] for pool in cycle["pools"]),
    }


def candidates(rows, block):
    """The three-pool cycles that gain after gas, largest first, in the form
    the fork test reads. Amounts are decimal strings."""
    chosen = sorted(
        (row for row in rows if len(row["pools"]) == 3 and row["net"] > 0), key=lambda row: -row["net"]
    )
    return {
        "block": block,
        "first": [row["pools"][0]["address"] for row in chosen],
        "second": [row["pools"][1]["address"] for row in chosen],
        "third": [row["pools"][2]["address"] for row in chosen],
        "tokenA": [row["tokens"][1] for row in chosen],
        "tokenB": [row["tokens"][2] for row in chosen],
        "inputs": [str(row["input"]) for row in chosen],
        "predicted": [str(row["profit"]) for row in chosen],
    }


def read_pools(rpc, block):
    """Every SushiSwap pair, the Uniswap V2 pair of the same two tokens, and
    a Uniswap V2 pair against WETH for every token met, with reserves at
    `block`. Pairs are listed from the factory (PF-21) and looked up with
    `getPair` (PF-2). In a pair, token0 is the lower address (PF-24)."""
    count = int(rpc.eth_calls([(SUSHISWAP_FACTORY, ALL_PAIRS_LENGTH)], block)[0], 16)
    sushi = [
        decode_address(result)
        for result in rpc.eth_calls(
            [(SUSHISWAP_FACTORY, ALL_PAIRS + word(index)) for index in range(count)], block
        )
    ]
    sides = rpc.eth_calls([(pair, selector) for pair in sushi for selector in (TOKEN0, TOKEN1)], block)
    pools = {}
    for index, pair in enumerate(sushi):
        token0, token1 = sides[2 * index], sides[2 * index + 1]
        if token0 and token1 and token0 != token1:
            pools[pair] = {
                "address": pair,
                "venue": "SushiSwap",
                "token0": decode_address(token0),
                "token1": decode_address(token1),
            }

    wanted = {(pool["token0"], pool["token1"]) for pool in pools.values()}
    for pool in list(pools.values()):
        for token in (pool["token0"], pool["token1"]):
            if token != WETH:
                wanted.add(tuple(sorted((token, WETH), key=lambda address: int(address, 16))))
    wanted = sorted(wanted)
    found = rpc.eth_calls(
        [(UNISWAP_FACTORY, GET_PAIR + word(token0) + word(token1)) for token0, token1 in wanted], block
    )
    for (token0, token1), result in zip(wanted, found):
        if result and decode_address(result) != ZERO_ADDRESS:
            pair = decode_address(result)
            pools[pair] = {"address": pair, "venue": "Uniswap V2", "token0": token0, "token1": token1}

    listed = list(pools.values())
    reserves = rpc.eth_calls([(pool["address"], GET_RESERVES) for pool in listed], block)
    for pool, result in zip(listed, reserves):
        pool["r0"], pool["r1"], pool["ts"] = decode_reserves(result) or (0, 0, 0)
    return count, listed


def quantile(values, q):
    """Nearest-rank quantile: always one of the observed values."""
    ordered = sorted(values)
    rank = -(-q * len(ordered) // 1)  # ceiling
    return ordered[max(int(rank), 1) - 1]


def eth(amount, places=4):
    return f"{amount / 10**WETH_DECIMALS:,.{places}f}"


def bps(value):
    return f"{value:,.0f}" if value < 10**7 else f"{value:.0e}"


def duration(seconds):
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 2 * 3_600:
        return f"{seconds // 60} min"
    if seconds < 2 * 86_400:
        return f"{seconds // 3_600} h"
    return f"{seconds // 86_400} d"


def rate_text(rate):
    """A zero-size rate as a multiple, for display."""
    value = rate.numerator / rate.denominator if rate.denominator else float("inf")
    return f"{value:,.4f}x" if value < 1000 else f"{value:.1e}x"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--block", type=int, help="block to read (default: latest)")
    parser.add_argument("--top", type=int, default=10, help="rows in each ranking (default: 10)")
    parser.add_argument(
        "--save", metavar="FILE", help="write the three-pool cycles that gain after gas to FILE"
    )
    args = parser.parse_args()

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    block = args.block
    if block is None:
        block = int(rpc.call("eth_blockNumber", []), 16)
    header = rpc.call("eth_getBlockByNumber", [hex(block), False])
    now = int(header["timestamp"], 16)
    base_fee = int(header["baseFeePerGas"], 16)

    sushi_count, pools = read_pools(rpc, block)
    usdc_pool = next(
        (p for p in pools if p["venue"] == "Uniswap V2" and {p["token0"], p["token1"]} == {WETH, USDC}), None
    )

    def usd(wei):
        if usdc_pool is None:
            return "?"
        usdc, weth = usdc_pool["r0"], usdc_pool["r1"]
        if usdc_pool["token0"] != USDC:
            usdc, weth = weth, usdc
        return f"{wei * usdc // weth / 10**USDC_DECIMALS:,.2f}"

    rows = [
        measure_cycle(cycle, now, CYCLE_GAS[len(cycle["pools"])] * base_fee)
        for cycle in enumerate_cycles(pools)
    ]
    if args.save:
        os.makedirs(os.path.dirname(os.path.abspath(args.save)), exist_ok=True)
        with open(args.save, "w") as file:
            json.dump(candidates(rows, block), file, indent=1)

    live = sum(1 for pool in pools if pool["r0"] and pool["r1"])
    print(
        f"block {block}, base fee {base_fee / 1e9:.4f} gwei,"
        f" 1 WETH = {usd(10**WETH_DECIMALS)} USDC on Uniswap V2"
    )
    print(f"  SushiSwap pairs                        {sushi_count:7,d}")
    print(f"  pools read, both exchanges             {len(pools):7,d}")
    print(f"  with reserves                          {live:7,d}")
    print()

    print(f"{'':<34} {'two pools':>12} {'three pools':>12}")
    for label, keep in (
        ("cycles through WETH", lambda row: True),
        ("rate above 1 at zero size", lambda row: row["rate"] > 1),
        ("a gain before gas", lambda row: row["profit"] > 0),
        ("a gain after gas", lambda row: row["net"] > 0),
    ):
        counts = [sum(1 for row in rows if len(row["pools"]) == size and keep(row)) for size in (2, 3)]
        print(f"  {label:<32} {counts[0]:>12,d} {counts[1]:>12,d}")
    for size in (2, 3):
        gas = CYCLE_GAS[size] * base_fee
        print(
            f"  gas of a {size}-pool cycle: {CYCLE_GAS[size]:,} gas ="
            f" {eth(gas, 6)} WETH ({usd(gas)} USDC)"
        )
    print()

    three = [row for row in rows if len(row["pools"]) == 3 and row["rate"] > 1]
    if not three:
        raise SystemExit("No three-pool cycle has a rate above 1.")
    by_rate = sorted(three, key=lambda row: row["rate"], reverse=True)
    by_profit = sorted(three, key=lambda row: row["profit"], reverse=True)
    rate_rank = {id(row): rank for rank, row in enumerate(by_rate, start=1)}
    profit_rank = {id(row): rank for rank, row in enumerate(by_profit, start=1)}

    def table(title, ordered):
        chosen = ordered[: args.top]
        symbols = rpc.eth_calls([(row["tokens"][i], SYMBOL) for row in chosen for i in (1, 2)], block)
        print(title)
        print(
            f"  {'route':<26} {'rate at zero size':>18} {'rank':>6} {'best input':>12}"
            f" {'profit USDC':>12} {'rank':>6} {'quiet for':>9}"
        )
        for index, row in enumerate(chosen):
            names = [decode_symbol(symbols[2 * index]), decode_symbol(symbols[2 * index + 1])]
            route = f"WETH>{names[0][:8]}>{names[1][:8]}>WETH"
            print(
                f"  {route:<26} {rate_text(row['rate']):>18} {rate_rank[id(row)]:>6,d}"
                f" {eth(row['input'], 6):>12} {usd(row['profit']):>12} {profit_rank[id(row)]:>6,d}"
                f" {duration(row['quiet']):>9}"
            )
        print()

    table(f"three-pool cycles with the highest rate ({len(three):,} have a rate above 1)", by_rate)
    table("three-pool cycles with the largest profit by the formula", by_profit)

    head = by_rate[: max(len(three) // 100, 1)]
    print(f"the {len(head):,} cycles with the highest rate (top 1%)")
    print(f"  gain after gas                         {sum(1 for row in head if row['net'] > 0):7,d}")
    print(f"  median profit before gas               {usd(quantile([r['profit'] for r in head], 0.5)):>7} USDC")
    winners = [row for row in three if row["net"] > 0]
    if winners:
        ranks = [rate_rank[id(row)] for row in winners]
        print(f"the {len(winners):,} three-pool cycles that gain after gas")
        print(f"  median rank by rate                    {quantile(ranks, 0.5):7,d} of {len(three):,}")
        print(f"  profit after gas, each taken alone     {usd(sum(r['net'] for r in winners)):>7} USDC")
        day = 86_400
        fresh = sum(1 for r in winners if r["quiet"] < day)
        stale = sum(1 for r in winners if r["quiet"] >= 30 * day)
        print(f"  quietest pool changed within a day     {fresh:7,d}")
        print(f"  quietest pool still for 30 days or more {stale:6,d}")


if __name__ == "__main__":
    main()
