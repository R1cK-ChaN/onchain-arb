#!/usr/bin/env python3
"""Lesson 11: cycles of two and three pools through WETH, sized and ranked.

Lesson 9 compared two pools of the same pair. This script takes every
SushiSwap pair, adds the Uniswap V2 pool of the same two tokens, and walks
every cycle WETH -> A -> WETH and WETH -> A -> B -> WETH those pools allow.
For each cycle, at one block, it works out

- the rate at zero size: what one unit returns before it moves any price,
- a starting size from the smooth curve (Wang et al., 2021),
- the best integer quote among nearby inputs and hop-output boundaries,
  and what remains after the gas allowance.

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
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing, contextmanager
from email.utils import parsedate_to_datetime
from fractions import Fraction
from pathlib import Path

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

# Screening allowances from local control receipts, including intrinsic gas.
# Two pools: lesson 28, block 26499325. Three pools: this lesson, block 26503367.
CYCLE_GAS = {2: 152_974, 3: 210_603}

CALLS_PER_REQUEST = 300
PAUSE = 0.25  # seconds between requests; the public endpoint limits the rate
DATA = Path(__file__).resolve().parent / "data"


def retry_delay(header, attempt):
    delay = 5 * (attempt + 1)
    if not header:
        return delay
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return delay
    return max(delay, seconds)


def is_rate_limit(error):
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return error.get("code") == 429 or any(
        hint in message for hint in ("rate limit", "too many requests", "http 429")
    )


class Rpc:
    def __init__(self, url):
        self.url = url
        self.db = None
        self.offline = False
        self.network_requests = 0

    @contextmanager
    def evidence(self, path, offline):
        """Record successful replies or require an exact match in a read-only replay."""
        if offline:
            location = path.resolve().as_uri() + "?mode=ro"
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            location = path
        with closing(sqlite3.connect(location, uri=offline)) as db:
            if not offline:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS replies ("
                    "method TEXT, params TEXT, request_id INTEGER, reply BLOB, PRIMARY KEY(method, params))"
                )
            self.db, self.offline = db, offline
            try:
                yield
            finally:
                self.db, self.offline = None, False

    @staticmethod
    def check_reply(method, request_id, reply):
        reply_id = reply.get("id") if isinstance(reply, dict) else None
        if type(reply_id) is not int or reply_id != request_id:
            raise RuntimeError(f"{method}: JSON-RPC response ID differs from request")

    def call(self, method, params, decode=None):
        key = json.dumps(params, separators=(",", ":"))
        # A fresh online header binds this run to the current hash at that height.
        saved = None
        if self.db is not None and (self.offline or method == "eth_call"):
            saved = self.db.execute(
                "SELECT request_id, reply FROM replies WHERE method=? AND params=?", (method, key)
            ).fetchone()
        if saved is None:
            if self.offline:
                raise RuntimeError(f"{method}: missing saved reply for requested block and parameters")
            request_id = self.network_requests + 1
            raw, reply = self.fetch(method, params, request_id)
        else:
            request_id, raw = saved
            reply = json.loads(raw)
            self.check_reply(method, request_id, reply)
            if "error" in reply:
                raise RuntimeError(f"{method} failed: {reply['error']}")
        result = decode(reply["result"]) if decode else reply["result"]
        if saved is None and self.db is not None:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO replies VALUES (?, ?, ?, ?)",
                                (method, key, request_id, raw))
            time.sleep(PAUSE)
        return result

    def fetch(self, method, params, request_id):
        body = json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        request = urllib.request.Request(
            self.url,
            data=body.encode(),
            headers={"Content-Type": "application/json", "User-Agent": "lesson-script"},
        )
        for attempt in range(6):
            retry_after = None
            self.network_requests += 1
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    raw = response.read()
                    reply = json.loads(raw)
            except (urllib.error.URLError, TimeoutError) as error:
                reason = str(error)
                if isinstance(error, urllib.error.HTTPError) and error.headers:
                    retry_after = error.headers.get("Retry-After")
            else:
                self.check_reply(method, request_id, reply)
                if "error" not in reply:
                    return raw, reply
                reason = reply["error"]
                if not is_rate_limit(reason):
                    raise RuntimeError(f"{method} failed: {reason}")
            if attempt == 5:
                raise RuntimeError(f"{method} failed: {reason}")
            time.sleep(retry_delay(retry_after, attempt))

    def eth_calls(self, calls, block_hash):
        """Read Multicall3 batches keyed by fork hash and calldata (PF-22)."""
        results = []
        for start in range(0, len(calls), CALLS_PER_REQUEST):
            chunk = calls[start : start + CALLS_PER_REQUEST]
            params = [{"to": MULTICALL3, "data": encode_aggregate3(chunk)}, {"blockHash": block_hash}]

            def decode(result):
                decoded = decode_aggregate3(result)
                if len(decoded) != len(chunk):
                    raise RuntimeError(f"asked for {len(chunk)} calls, got {len(decoded)} results")
                return decoded

            results.extend(self.call("eth_call", params, decode))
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

    def read(position, size):
        if position + size > len(data):
            raise ValueError("Truncated Multicall3 reply")
        return data[position : position + size]

    def number(position):
        return int.from_bytes(read(position, 32), "big")

    array = number(0)
    items = array + 32
    decoded = []
    for index in range(number(array)):
        item = items + number(items + 32 * index)
        payload = item + number(item + 32)
        size = number(payload)
        returned = read(payload + 32, size)
        if number(item) and size:
            decoded.append("0x" + returned.hex())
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


def least_input(hops, target):
    """Smallest starting input that reaches the target, or None if unreachable."""
    for reserve_in, reserve_out in reversed(hops):
        if target >= reserve_out:
            return None
        # Solve amount_out(input) >= target, rounding up at each hop (PF-4).
        divisor = FEE_NUM * (reserve_out - target)
        target = (FEE_DEN * reserve_in * target + divisor - 1) // divisor
    return target


def simulate(hops, amount):
    """What comes back from `amount` in, hop by hop, with the contract's
    integer rounding at every hop (PF-4)."""
    for reserve_in, reserve_out in hops:
        amount = amount_out(amount, reserve_in, reserve_out)
    return amount


def best_input(hops):
    """Choose the best tested integer input. Other sizes may gain more."""
    e0, e1 = fold(hops)
    depth = e0 / FEE
    if e1 <= depth:
        return 0

    # The smooth optimum is sqrt(depth * e1) - depth. A common denominator
    # lets isqrt give its integer floor without rounding either reserve.
    scale = math.lcm(depth.denominator, e1.denominator)
    scaled_depth = int(depth * scale)
    center = (math.isqrt(scaled_depth * int(e1 * scale)) - scaled_depth) // scale
    sizes = {0, max(0, center - 1), center, center + 1}
    output = center
    for end, (reserve_in, reserve_out) in enumerate(hops, start=1):
        output = amount_out(output, reserve_in, reserve_out)
        for target in range(max(1, output - 1), output + 2):
            start = least_input(hops[:end], target)
            if start is not None:
                sizes.add(start)
    # Prefer the smaller input for equal gains, including zero for no gain.
    return max(sizes, key=lambda size: (simulate(hops, size) - size, -size))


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
    """Rate, tested input, quoted profit and oldest reserve age, in wei and seconds."""
    hops = cycle["hops"]
    dx = best_input(hops)
    profit = simulate(hops, dx) - dx
    return {
        **cycle,
        "rate": zero_size_rate(hops),
        "input": dx,
        "profit": profit,
        "net": profit - gas_cost,
        # PF-20: take each elapsed time modulo 2^32 before comparing ages.
        "quiet": max((now - pool["ts"]) % 2**32 for pool in cycle["pools"]),
    }


def candidates(rows, block):
    """The three-pool quotes above the allowance, largest first, in the form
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


def read_pools(rpc, block_hash):
    """Every SushiSwap pair, the Uniswap V2 pair of the same two tokens, and
    a Uniswap V2 pair against WETH for every token met, with reserves at
    `block_hash`. Pairs are listed from the factory (PF-21) and looked up with
    `getPair` (PF-2). In a pair, token0 is the lower address (PF-24)."""
    getters = {
        ALL_PAIRS_LENGTH: "SushiSwap allPairsLength",
        ALL_PAIRS: "SushiSwap allPairs",
        TOKEN0: "SushiSwap token0",
        TOKEN1: "SushiSwap token1",
        GET_PAIR: "Uniswap V2 getPair",
    }

    def discover(calls):
        results = rpc.eth_calls(calls, block_hash)
        for index, ((target, data), result) in enumerate(zip(calls, results)):
            selector = data[:10]
            if result and len(result) == 66:
                if selector == ALL_PAIRS_LENGTH:
                    continue
                # An ABI address has twelve leading zero bytes. Only getPair
                # may return the zero address to indicate that no pair exists.
                if result[2:26] == "0" * 24 and (selector == GET_PAIR or decode_address(result) != ZERO_ADDRESS):
                    continue
            raise RuntimeError(
                f"Incomplete pool discovery: {getters[selector]} at {target} failed or returned an invalid word "
                f"(read {index + 1} of {len(calls)} at {block_hash})."
            )
        return results

    count = int(discover([(SUSHISWAP_FACTORY, ALL_PAIRS_LENGTH)])[0], 16)
    sushi = [
        decode_address(result)
        for result in discover([(SUSHISWAP_FACTORY, ALL_PAIRS + word(index)) for index in range(count)])
    ]
    sides = discover([(pair, selector) for pair in sushi for selector in (TOKEN0, TOKEN1)])
    pools = {}
    for index, pair in enumerate(sushi):
        token0, token1 = sides[2 * index], sides[2 * index + 1]
        if token0 == token1:
            raise RuntimeError(f"Incomplete pool discovery: SushiSwap pair {pair} returned identical token0 and token1")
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
    found = discover([(UNISWAP_FACTORY, GET_PAIR + word(token0) + word(token1)) for token0, token1 in wanted])
    for (token0, token1), result in zip(wanted, found):
        pair = decode_address(result)
        if pair != ZERO_ADDRESS:
            pools[pair] = {"address": pair, "venue": "Uniswap V2", "token0": token0, "token1": token1}

    listed = list(pools.values())
    reserves = rpc.eth_calls([(pool["address"], GET_RESERVES) for pool in listed], block_hash)
    for pool, result in zip(listed, reserves):
        pool["r0"], pool["r1"], pool["ts"] = decode_reserves(result) or (None, None, None)
    return count, listed


def quantile(values, q):
    """Nearest-rank quantile: always one of the observed values."""
    ordered = sorted(values)
    rank = math.ceil(Fraction(str(q)) * len(ordered))
    return ordered[max(rank, 1) - 1]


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
    parser.add_argument("--offline", action="store_true", help="replay the saved header and Multicall replies")
    parser.add_argument("--top", type=int, default=10, help="rows in each ranking (default: 10)")
    parser.add_argument(
        "--save", metavar="FILE", help="write the three-pool quotes above the gas allowance to FILE"
    )
    args = parser.parse_args()

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    block = args.block
    if block is None:
        if args.offline:
            parser.error("--offline needs --block to choose the saved evidence")
        block = int(rpc.call("eth_blockNumber", []), 16)
    with rpc.evidence(DATA / f"search-{block}.sqlite3", args.offline):
        report(rpc, block, args)
    print(f"Search HTTP requests: {rpc.network_requests}", file=sys.stderr)


def report(rpc, block, args):
    header = rpc.call("eth_getBlockByNumber", [hex(block), False])
    if not header or int(header["number"], 16) != block:
        raise ValueError(f"wrong header for block {block}")
    now = int(header["timestamp"], 16)
    base_fee = int(header["baseFeePerGas"], 16)

    block_hash = header["hash"]
    sushi_count, pools = read_pools(rpc, block_hash)
    usdc_pool = next(
        (
            p for p in pools
            if p["venue"] == "Uniswap V2" and {p["token0"], p["token1"]} == {WETH, USDC}
            and p["r0"] and p["r1"]
        ),
        None,
    )
    unit = "USDC" if usdc_pool else "WETH"

    def value(wei):
        if usdc_pool is None:
            return eth(wei, 6)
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
    failed = sum(1 for pool in pools if pool["r0"] is None)
    price = (
        f"1 WETH = {value(10**WETH_DECIMALS)} USDC on Uniswap V2"
        if usdc_pool else "USDC/WETH price unavailable"
    )
    print(f"block {block}, base fee {base_fee / 1e9:.4f} gwei, {price}")
    print(f"  SushiSwap pairs                        {sushi_count:7,d}")
    print(f"  pools identified, both exchanges       {len(pools):7,d}")
    print(f"  failed reserve reads                   {failed:7,d}")
    print(f"  with an empty reserve                  {len(pools) - live - failed:7,d}")
    print(f"  with positive reserves                 {live:7,d}")
    print()

    print(f"{'':<40} {'two pools':>12} {'three pools':>12}")
    for label, keep in (
        ("cycles through WETH", lambda row: True),
        ("rate above 1 at zero size", lambda row: row["rate"] > 1),
        ("positive gross quote at a tested size", lambda row: row["profit"] > 0),
        ("quote above the gas allowance", lambda row: row["net"] > 0),
    ):
        counts = [sum(1 for row in rows if len(row["pools"]) == size and keep(row)) for size in (2, 3)]
        print(f"  {label:<38} {counts[0]:>12,d} {counts[1]:>12,d}")
    for size in (2, 3):
        gas = CYCLE_GAS[size] * base_fee
        in_usdc = f" ({value(gas)} USDC)" if usdc_pool else ""
        print(
            f"  {size}-pool screening allowance: {CYCLE_GAS[size]:,} gas ="
            f" {eth(gas, 6)} WETH{in_usdc}"
        )
    print()

    three = [row for row in rows if len(row["pools"]) == 3 and row["rate"] > 1]
    if not three:
        print("No measured three-pool cycle has a rate above 1.")
        return
    by_rate = sorted(three, key=lambda row: row["rate"], reverse=True)
    by_profit = sorted(three, key=lambda row: row["profit"], reverse=True)
    rate_rank = {id(row): rank for rank, row in enumerate(by_rate, start=1)}
    profit_rank = {id(row): rank for rank, row in enumerate(by_profit, start=1)}

    def table(title, ordered):
        chosen = ordered[: args.top]
        symbols = rpc.eth_calls([(row["tokens"][i], SYMBOL) for row in chosen for i in (1, 2)], block_hash)
        print(title)
        print(
            f"  {'route':<26} {'rate at zero size':>18} {'rank':>6} {'tested input':>12}"
            f" {'profit ' + unit:>12} {'rank':>6} {'quiet for':>9}"
        )
        for index, row in enumerate(chosen):
            names = [decode_symbol(symbols[2 * index]), decode_symbol(symbols[2 * index + 1])]
            route = f"WETH>{names[0][:8]}>{names[1][:8]}>WETH"
            print(
                f"  {route:<26} {rate_text(row['rate']):>18} {rate_rank[id(row)]:>6,d}"
                f" {eth(row['input'], 6):>12} {value(row['profit']):>12} {profit_rank[id(row)]:>6,d}"
                f" {duration(row['quiet']):>9}"
            )
        print()

    table(f"three-pool cycles with the highest rate ({len(three):,} have a rate above 1)", by_rate)
    table("three-pool cycles with the largest tested gross quote", by_profit)

    head = by_rate[: max(len(three) // 100, 1)]
    print(f"the {len(head):,} cycles with the highest rate (top 1%)")
    print(f"  above the gas allowance                {sum(1 for row in head if row['net'] > 0):7,d}")
    print(f"  lower median gross quote               {value(quantile([r['profit'] for r in head], 0.5)):>7} {unit}")
    winners = [row for row in three if row["net"] > 0]
    if winners:
        ranks = [rate_rank[id(row)] for row in winners]
        print(f"the {len(winners):,} three-pool quotes above the gas allowance")
        print(f"  lower median rank by rate              {quantile(ranks, 0.5):7,d} of {len(three):,}")
        print(f"  sum after allowances, each taken alone {value(sum(r['net'] for r in winners)):>7} {unit}")
        day = 86_400
        fresh = sum(1 for r in winners if r["quiet"] < day)
        stale = sum(1 for r in winners if r["quiet"] >= 30 * day)
        print(f"  every pool written within a day        {fresh:7,d}")
        print(f"  oldest reserve write at least 30 days  {stale:7,d}")


if __name__ == "__main__":
    main()
