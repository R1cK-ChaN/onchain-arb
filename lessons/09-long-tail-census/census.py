#!/usr/bin/env python3
"""Lesson 9: a census of the gaps between the long-tail pools, at one block.

Lessons 1 and 2 watched one pair, WETH/USDC. This script takes every pair
that SushiSwap has against WETH, looks up the same pair on Uniswap V2, and
at one block works out for each of them

- the gap between the two pool prices,
- the quoted gain at the tested WETH inputs,
- what is left after a fixed gas estimate, and
- the time since the most recent reserve write in either pool.

Read the header by number and select its block hash for every contract read (PF-200).
The calls are carried a few hundred at a time by Multicall3 (PF-22).
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import math
import os
import time
from fractions import Fraction
from pathlib import Path

from rpc_evidence import RpcEvidence

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"

# PF-2
UNISWAP_FACTORY = "0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f"
SUSHISWAP_FACTORY = "0xc0aee478e3658e2610c5f7a4a2e1777ce9e4f2ac"
# PF-1
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
WETH_DECIMALS = 18
USDC_DECIMALS = 6

# PF-4
FEE_NUM = 997
FEE_DEN = 1000
FEE_BAND_BPS = (Fraction(FEE_DEN**2, FEE_NUM**2) - 1) * 10_000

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

# Lesson 3's WETH/USDC fork control used 156,185 gas inside the test.
# Add 21,000 for this screen. Calldata gas and per-route gas usage are unmeasured.
ROUND_TRIP_GAS = 177_185

AGE_BUCKETS = [
    (1, "in this block"),
    (60, "1 s to <1 min"),
    (3_600, "1 min to <1 h"),
    (86_400, "1 h to <1 day"),
    (30 * 86_400, "1 day to <30 days"),
    (None, "30 days or more"),
]

CALLS_PER_REQUEST = 300
PAUSE = 1.5  # seconds between live batches on the shared endpoint


class Rpc(RpcEvidence):
    def __init__(self, url, evidence_dir=Path(__file__).with_name("data") / "rpc", *, offline=False):
        super().__init__(url, evidence_dir, offline=offline)
        self.batch_sizes = []
        self.successful_reads = 0

    def eth_calls(self, calls, block_hash):
        """Many read calls at one block, carried by Multicall3 (PF-22). Returns
        one hex result per call, or None where the call failed."""
        results = []
        for start in range(0, len(calls), CALLS_PER_REQUEST):
            chunk = calls[start : start + CALLS_PER_REQUEST]
            sent = self.network_requests
            reply = self.call(
                "eth_call", [{"to": MULTICALL3, "data": encode_aggregate3(chunk)}, {"blockHash": block_hash}]
            )
            decoded = decode_aggregate3(reply)
            if len(decoded) != len(chunk):
                raise RuntimeError(f"asked for {len(chunk)} calls, got {len(decoded)} results")
            self.batch_sizes.append(len(chunk))
            self.successful_reads += sum(value is not None for value in decoded)
            results.extend(decoded)
            if self.network_requests > sent:
                time.sleep(PAUSE)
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


def decode_address(result, *, allow_zero=False):
    if len(result) != 66 or not result.startswith("0x" + "0" * 24):
        raise RuntimeError("Incomplete census: invalid ABI address word")
    address = "0x" + result[-40:].lower()
    if address == ZERO_ADDRESS and not allow_zero:
        raise RuntimeError("Incomplete census: unexpected zero address")
    return address


def decode_reserves(result):
    """PF-3, PF-20: (reserve0, reserve1, time of the last reserve write), or None."""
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


def oriented(reserves, token0, token1):
    """(WETH reserve, token reserve) from reserves in token0, token1 order."""
    return (reserves[0], reserves[1]) if token0 == WETH else (reserves[1], reserves[0])


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4: UniswapV2Library.getAmountOut, including its rounding down."""
    amount_in_with_fee = amount_in * FEE_NUM
    return (amount_in_with_fee * reserve_out) // (reserve_in * FEE_DEN + amount_in_with_fee)


def least_input(target, reserve_in, reserve_out):
    """First integer input whose PF-4 quote reaches a positive target."""
    if not 0 < target < reserve_out:
        return None
    numerator = FEE_DEN * reserve_in * target
    denominator = FEE_NUM * (reserve_out - target)
    return (numerator + denominator - 1) // denominator


def smooth_input(buy, sell):
    """Smooth optimum rounded down in wei, or None inside the fee band."""
    a = FEE_NUM * FEE_NUM * sell[0] * buy[1]
    b = FEE_DEN * FEE_DEN * buy[0] * sell[1]
    c = FEE_NUM * (FEE_DEN * sell[1] + FEE_NUM * buy[1])
    return (math.isqrt(a * b) - b) // c if a > b else None


def quote_round_trip(buy, sell):
    """Highest profit among the inputs tested, returned as (input, profit).

    Both pools use (WETH reserve, token reserve). Start at the smooth optimum
    from lesson 1, rounded down. Check its neighbors and nearby output steps
    at both hops. Other inputs can still gain more.
    """
    seed = smooth_input(buy, sell)
    if seed is None:
        return 0, 0
    inputs = {max(0, seed - 1), seed, seed + 1}
    tokens = amount_out(seed, *buy)
    weth = amount_out(tokens, sell[1], sell[0])

    token_targets = {tokens - 1, tokens, tokens + 1}
    for target in (weth - 1, weth, weth + 1):
        needed = least_input(target, sell[1], sell[0])
        if needed is not None:
            token_targets.add(needed)
    for target in token_targets:
        needed = least_input(target, *buy)
        if needed is not None:
            inputs.add(needed)

    chosen, gain = 0, 0
    for dx in sorted(inputs):
        tokens = amount_out(dx, *buy)
        profit = amount_out(tokens, sell[1], sell[0]) - dx
        if profit > gain:
            chosen, gain = dx, profit
    return chosen, gain


def measure_pair(sushi, uni, now, gas_cost):
    """One pair at one block. `sushi` and `uni` are (WETH reserve, token
    reserve, time of the last reserve write). WETH amounts are in wei.
    Returns None if either pool is empty."""
    if 0 in sushi[:2] or 0 in uni[:2]:
        return None
    # The token is cheaper where one WETH buys more of it.
    sushi_cheaper = sushi[0] * uni[1] < uni[0] * sushi[1]
    buy, sell = (sushi, uni) if sushi_cheaper else (uni, sushi)
    dx, profit = quote_round_trip(buy[:2], sell[:2])
    return {
        "buy_on": "SushiSwap" if sushi_cheaper else "Uniswap V2",
        "gap_bps": (Fraction(sell[0] * buy[1], sell[1] * buy[0]) - 1) * 10_000,
        "input": dx,
        "profit": profit,
        "net": profit - gas_cost,
        # PF-20: compare elapsed times because the stored timestamps wrap.
        "age": min((now - pool[2]) % 2**32 for pool in (sushi, uni)),
        "sushi_weth": sushi[0],
        "uni_weth": uni[0],
    }


def age_bucket(age):
    for limit, label in AGE_BUCKETS:
        if limit is None or age < limit:
            return label


def percentile(values, percent):
    """Nearest-rank percentile: always one of the observed values."""
    ordered = sorted(values)
    rank = (percent * len(ordered) + 99) // 100
    return ordered[max(rank, 1) - 1]


def census(rpc, block_hash):
    """Every SushiSwap pair against WETH that also exists on Uniswap V2, with
    the reserves of both pools at `block_hash`. Returns (counts, pairs). The pairs
    are listed from the factory (PF-21) and looked up with `getPair` (PF-2)."""

    def required_reads(calls, words=1):
        results = rpc.eth_calls(calls, block_hash)
        for (target, data), result in zip(calls, results):
            if result is None or len(result) != 2 + 64 * words:
                raise RuntimeError(
                    f"Incomplete census: read {data[:10]} on {target} failed at block {block_hash}"
                )
        return results

    count = int(required_reads([(SUSHISWAP_FACTORY, ALL_PAIRS_LENGTH)])[0], 16)
    sushi_pairs = [
        decode_address(result)
        for result in required_reads(
            [(SUSHISWAP_FACTORY, ALL_PAIRS + word(index)) for index in range(count)]
        )
    ]
    tokens = required_reads(
        [(pair, selector) for pair in sushi_pairs for selector in (TOKEN0, TOKEN1)]
    )
    against_weth = []
    for index, pair in enumerate(sushi_pairs):
        token0, token1 = tokens[2 * index], tokens[2 * index + 1]
        token0, token1 = decode_address(token0), decode_address(token1)
        if token0 == token1:
            raise RuntimeError(f"Incomplete census: SushiSwap pair {pair} returned identical token0 and token1")
        if WETH in (token0, token1):
            against_weth.append({"sushi": pair, "token0": token0, "token1": token1})

    uni_pairs = required_reads(
        [(UNISWAP_FACTORY, GET_PAIR + word(p["token0"]) + word(p["token1"])) for p in against_weth]
    )
    on_both = []
    for pair, result in zip(against_weth, uni_pairs):
        uni = decode_address(result, allow_zero=True)
        if uni != ZERO_ADDRESS:
            pair["uni"] = uni
            on_both.append(pair)

    reserves = required_reads(
        [(pair[venue], GET_RESERVES) for pair in on_both for venue in ("sushi", "uni")], words=3
    )
    for index, pair in enumerate(on_both):
        for offset, venue in enumerate(("sushi", "uni")):
            decoded = decode_reserves(reserves[2 * index + offset])
            # PF-24: the token order is the same on both venues.
            pair[venue + "_reserves"] = (
                *oriented(decoded, pair["token0"], pair["token1"]),
                decoded[2],
            )
        pair["token"] = pair["token1"] if pair["token0"] == WETH else pair["token0"]
    counts = {"sushi": count, "against_weth": len(against_weth), "on_both": len(on_both)}
    return counts, on_both


def candidates(rows, block):
    """Quotes above the gas estimate, largest first, in the form lesson 10
    reads. Amounts are decimal strings to preserve integer precision."""
    chosen = sorted((row for row in rows if row["net"] > 0), key=lambda row: -row["net"])
    return {
        "block": block,
        "tokens": [row["token"] for row in chosen],
        "inputs": [str(row["input"]) for row in chosen],
        "predicted": [str(row["profit"]) for row in chosen],
    }


def eth(amount, places=4):
    return f"{amount / 10**WETH_DECIMALS:,.{places}f}"


def reserve_weth(amount):
    if 0 < amount < 10 ** (WETH_DECIMALS - 6):
        return "<0.000001"
    return eth(amount, 6)


def bps(value):
    value = float(value)
    return f"{value:,.0f}" if value < 10**7 else f"{value:.0e}"


def duration(seconds):
    if seconds < 120:
        return f"{seconds} s"
    if seconds < 2 * 3_600:
        return f"{seconds // 60} min"
    if seconds < 2 * 86_400:
        return f"{seconds // 3_600} h"
    return f"{seconds // 86_400} d"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--block", type=int, help="block to read (default: latest)")
    parser.add_argument("--top", type=int, default=15, help="rows in the final table (default: 15)")
    parser.add_argument(
        "--gas-units",
        type=int,
        default=ROUND_TRIP_GAS,
        help=f"assumed gas units per round trip (default: {ROUND_TRIP_GAS}, from lesson 3's control)",
    )
    parser.add_argument(
        "--save", metavar="FILE", help="write quotes above the gas estimate to FILE for lesson 10"
    )
    parser.add_argument("--offline", action="store_true", help="replay only the saved HTTP exchanges")
    parser.add_argument("--evidence-dir", type=Path, default=Path(__file__).resolve().with_name("data") / "rpc",
                        help="directory for raw RPC evidence (default: data/rpc next to the script)")
    parser.add_argument("--audit", type=Path, metavar="FILE", help="compare the published values at a lesson block")
    args = parser.parse_args()
    if args.audit and args.block not in (26_527_857, 26_499_575):
        parser.error("--audit requires --block 26527857 or --block 26499575")
    if args.top < 0 or (args.block is not None and args.block < 0):
        parser.error("--top and --block must be nonnegative")
    if args.gas_units < 0:
        parser.error("--gas-units must be nonnegative")

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL), args.evidence_dir, offline=args.offline)
    block = args.block
    if block is None:
        block = int(rpc.call("eth_blockNumber", []), 16)
    header = rpc.call("eth_getBlockByNumber", [hex(block), False])
    if header is None or int(header["number"], 16) != block:
        raise RuntimeError(f"Header does not match requested block {block}")
    block_hash = header["hash"]
    if not isinstance(block_hash, str) or len(block_hash) != 66 or not block_hash.startswith("0x") or any(
        c not in "0123456789abcdefABCDEF" for c in block_hash[2:]
    ):
        raise RuntimeError(f"Invalid header hash at block {block}")
    now = int(header["timestamp"], 16)
    base_fee = int(header["baseFeePerGas"], 16)
    gas_cost = args.gas_units * base_fee

    counts, pairs = census(rpc, block_hash)
    rows = []
    usdc_per_weth = None
    for pair in pairs:
        if pair["token"] == USDC and all(pair["uni_reserves"][:2]):
            weth_reserve, usdc_reserve, _ = pair["uni_reserves"]
            usdc_per_weth = (usdc_reserve, weth_reserve)
        row = measure_pair(pair["sushi_reserves"], pair["uni_reserves"], now, gas_cost)
        if row is not None:
            row["token"] = pair["token"]
            rows.append(row)

    def usd(wei, places=2):
        if usdc_per_weth is None:
            return "?"
        return f"{wei * usdc_per_weth[0] // usdc_per_weth[1] / 10**USDC_DECIMALS:,.{places}f}"

    print(
        f"block {block}, base fee {base_fee / 1e9:.4f} gwei,"
        f" 1 WETH = {usd(10**WETH_DECIMALS)} USDC on Uniswap V2"
    )
    print(f"  SushiSwap pairs                          {counts['sushi']:6,d}")
    print(f"  against WETH                             {counts['against_weth']:6,d}")
    print(f"  with the same pair on Uniswap V2         {counts['on_both']:6,d}")
    print(f"  with reserves in both pools              {len(rows):6,d}")
    print()
    if args.save:
        selected = candidates(rows, block)
        os.makedirs(os.path.dirname(os.path.abspath(args.save)), exist_ok=True)
        with open(args.save, "w") as file:
            json.dump(selected, file, indent=1)
        if not selected["tokens"]:
            print(f"No candidates at block {block}. Skip the lesson 10 fork test.")
    if not rows:
        if args.audit:
            raise RuntimeError(f"Cannot check the published census: no pairs at block {block}")
        print("No pair to measure.")
        return

    smaller = [min(row["sushi_weth"], row["uni_weth"]) for row in rows]
    print("WETH in the smaller of the two pools")
    print(
        f"  median {eth(percentile(smaller, 50), 9)}   90% {eth(percentile(smaller, 90))}"
        f"   99% {eth(percentile(smaller, 99))}   max {eth(max(smaller), 1)}"
    )
    print()

    gaps = [row["gap_bps"] for row in rows]
    outside = [row for row in rows if row["gap_bps"] > FEE_BAND_BPS]
    print("gap between the two pool prices")
    print(
        f"  median {bps(percentile(gaps, 50))} bps   90% {round(percentile(gaps, 90)):,} bps"
        f"   99% {bps(percentile(gaps, 99))} bps"
    )
    print(f"  outside the {float(FEE_BAND_BPS):.1f} bps fee band      {len(outside):6,d} of {len(rows):,}")
    print()

    gross = [row for row in rows if row["profit"] > 0]
    net = [row for row in rows if row["net"] > 0]
    print("round-trip quotes at the tested inputs")
    print(
        f"  a gain before gas                     {len(gross):6,d} pairs,"
        f" {eth(sum(row['profit'] for row in gross), 6)} WETH in all"
        f" ({usd(sum(row['profit'] for row in gross))} USDC)"
    )
    print(
        f"  estimated cost per round trip         {args.gas_units:,} gas ="
        f" {gas_cost:,} wei ({usd(gas_cost, 6)} USDC)"
    )
    print(
        f"  above the gas estimate                {len(net):6,d} pairs,"
        f" {eth(sum(row['net'] for row in net), 6)} WETH in all"
        f" ({usd(sum(row['net'] for row in net))} USDC)"
    )
    print()

    print("time since the most recent reserve write in either pool")
    print(f"  {'':<24} {'all measured':>14} {'gain before gas':>16} {'above estimate':>16}")
    for _, label in AGE_BUCKETS:
        print(
            f"  {label:<24} {sum(1 for r in rows if age_bucket(r['age']) == label):>14,d}"
            f" {sum(1 for r in gross if age_bucket(r['age']) == label):>16,d}"
            f" {sum(1 for r in net if age_bucket(r['age']) == label):>16,d}"
        )
    print()

    top = sorted(rows, key=lambda row: row["net"], reverse=True)[: args.top]
    symbols = rpc.eth_calls([(row["token"], SYMBOL) for row in top], block_hash)
    print(f"largest quoted gains after estimated gas (top {len(top)})")
    print(
        f"  {'token':<42} {'symbol':<12} {'WETH sushi':>13} {'WETH uni':>13}"
        f" {'gap bps':>9} {'input':>9} {'net USDC':>10} {'last write':>10}"
    )
    for row, symbol in zip(top, symbols):
        print(
            f"  {row['token']:<42} {decode_symbol(symbol):<12}"
            f" {reserve_weth(row['sushi_weth']):>13} {reserve_weth(row['uni_weth']):>13}"
            f" {bps(row['gap_bps']):>9} {eth(row['input'], 4):>9}"
            f" {usd(row['net']):>10} {duration(row['age']):>9}"
        )

    if args.audit:
        from audit import publication_comparison

        comparison = publication_comparison(
            block, header, counts, pairs, rows, gas_cost, usdc_per_weth,
            rpc.batch_sizes, rpc.successful_reads, len(symbols),
        )
        args.audit.write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
