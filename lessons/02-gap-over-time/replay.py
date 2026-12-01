#!/usr/bin/env python3
"""Lesson 2: replay the gap between two pools from their Sync logs.

Reads `Sync` logs for the Uniswap V2 and SushiSwap WETH/USDC pools from two
providers, rebuilds both reserve series in on-chain order, and reports

- how far apart the two prices sit at the end of each block, and
- every excursion: a stretch during which a round trip between the two pools
  was profitable before gas, with any observed opening and closing transactions.

Read-only: `eth_call`, `eth_getLogs`, `eth_getTransactionReceipt`, `eth_getBlockByNumber`.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import hashlib
import json
import math
import os
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from fractions import Fraction
from itertools import chain, count
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
DEFAULT_STATE_RPC_URL = "https://eth.drpc.org"

# PF-103 gives both pair addresses. PF-3 identifies USDC as token0 in each.
POOLS = {
    "Uniswap V2": "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc",
    "SushiSwap": "0x397ff1542f962076d0bfe58ea045ffa2d347aca0",
}
UNI, SUSHI = "Uniswap V2", "SushiSwap"

# PF-5: topic of Sync(uint112 reserve0, uint112 reserve1)
SYNC_TOPIC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"

# PF-4
FEE_NUM = 997
FEE_DEN = 1000

# PF-133: signed SushiSwap price difference relative to Uniswap V2.
LOWER_BPS = 10_000 * (Fraction(FEE_NUM**2, FEE_DEN**2) - 1)
UPPER_BPS = 10_000 * (Fraction(FEE_DEN**2, FEE_NUM**2) - 1)

USDC_DECIMALS = 6


def retry_delay(header, backoff):
    if not header:
        return backoff
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return backoff
    return max(backoff, seconds)


def is_rate_limit(error):
    if not isinstance(error, dict):
        return False
    message = str(error.get("message", "")).lower()
    return error.get("code") == 429 or any(
        hint in message for hint in ("too many requests", "rate limit", "http 429")
    )


class Rpc:
    def __init__(self, url, cache_dir=Path(__file__).resolve().with_name("data") / "rpc"):
        self.url = url
        self.cache_dir = cache_dir
        self.request_ids = count(1)

    def call(self, method, params):
        # The collector only asks for numeric blocks and transaction hashes,
        # apart from the head lookup. A moving head always needs a fresh read.
        pinned = method in {"eth_getLogs", "eth_call", "eth_getTransactionReceipt"} or (
            method == "eth_getBlockByNumber" and params[0].startswith("0x")
        )
        if pinned:
            key = json.dumps([self.url, method, params], sort_keys=True).encode()
            path = self.cache_dir / f"{method}-{hashlib.sha256(key).hexdigest()}.json"
            if path.is_file():
                return json.loads(path.read_bytes())

        request_id = next(self.request_ids)
        body = json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        ).encode()
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        for attempt in range(4):
            retry_after = None
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    reply = json.load(response)
                reply_id = reply.get("id") if isinstance(reply, dict) else None
                if type(reply_id) is not int or reply_id != request_id:
                    raise RuntimeError(f"{method}: expected reply id {request_id}, got {reply_id!r}")
                if "error" not in reply:
                    break
                reason = str(reply["error"])
                if not is_rate_limit(reply["error"]):
                    raise RuntimeError(f"{method} failed: {reason}")
            except urllib.error.HTTPError as error:
                detail = error.read()[:300].decode(errors="replace")
                reason = f"HTTP {error.code} {detail}"
                if error.code != 429 and error.code < 500:
                    raise RuntimeError(f"{method} failed: {reason}") from None
                retry_after = error.headers.get("Retry-After")
            if attempt == 3:
                raise RuntimeError(f"{method} failed: {reason}")
            time.sleep(retry_delay(retry_after, 5 * 2**attempt))
        result = reply["result"]
        if pinned and result is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=self.cache_dir, mode="w", delete=False) as tmp:
                json.dump(result, tmp)
            Path(tmp.name).replace(path)
        return result


def amount_out(amount_in, reserve_in, reserve_out):
    """PF-4: UniswapV2Library.getAmountOut, including its rounding down."""
    amount_in_with_fee = amount_in * FEE_NUM
    return (amount_in_with_fee * reserve_out) // (reserve_in * FEE_DEN + amount_in_with_fee)


def best_round_trip(buy, sell):
    """(USDC input, USDC profit) of the best round trip, or (0, 0) if none.

    `buy` and `sell` are (USDC reserve, WETH reserve). Dropping both swap
    floors bounds the proceeds from above by a*x/(b+c*x) at input x.
    """
    a = FEE_NUM * FEE_NUM * sell[0] * buy[1]
    b = FEE_DEN * FEE_DEN * buy[0] * sell[1]
    c = FEE_NUM * (FEE_DEN * sell[1] + FEE_NUM * buy[1])
    if a <= b:
        return 0, 0

    def first_input(weth):
        # Smallest input whose first swap returns at least this much WETH.
        numerator = FEE_DEN * buy[0] * weth
        denominator = FEE_NUM * (buy[1] - weth)
        return (numerator + denominator - 1) // denominator

    # The profit bound decreases on either side of its continuous maximum.
    # Walk out from the two nearest integers until no better gain is possible.
    peak = (math.isqrt(a * b) - b) // c
    best_size, best_profit = 0, 0
    for start, step in ((peak, -1), (peak + 1, 1)):
        size = start
        while size > 0 and a * size // (b + c * size) - size > best_profit:
            weth = amount_out(size, *buy)
            # Every input yielding the same WETH has the same final output.
            cheapest = first_input(weth)
            profit = amount_out(weth, sell[1], sell[0]) - cheapest
            if profit > best_profit:
                best_size, best_profit = cheapest, profit
            if step < 0:
                size = cheapest - 1
            elif weth + 1 < buy[1]:
                size = first_input(weth + 1)
            else:
                break
    return best_size, best_profit


def gap_bps(state):
    """SushiSwap price relative to Uniswap V2 price, in basis points."""
    uni, sushi = state[UNI], state[SUSHI]
    if 0 in uni or 0 in sushi:
        raise ValueError("Cannot compare pool prices with a zero reserve")
    return (Fraction(sushi[0] * uni[1], sushi[1] * uni[0]) - 1) * 10_000


def opportunity(state):
    """Best round trip in whichever direction the gap points."""
    uni, sushi = state[UNI], state[SUSHI]
    if sushi[0] * uni[1] < uni[0] * sushi[1]:  # SushiSwap cheaper
        return best_round_trip(sushi, uni)
    return best_round_trip(uni, sushi)


def parent_reserves(rpc, block):
    """Read both pairs' getReserves() at one parent block (PF-3, PF-22)."""

    def word(n):
        return f"{n:064x}"

    # Each aggregate3 item holds a target, allowFailure=false, a bytes offset,
    # and the length and padded bytes of the four-byte getReserves selector.
    calls = []
    offsets = []
    offset = 32 * len(POOLS)
    for address in POOLS.values():
        call = word(int(address, 16)) + word(0) + word(96) + word(4) + "0902f1ac".ljust(64, "0")
        offsets.append(word(offset))
        calls.append(call)
        offset += len(call) // 2
    calldata = "0x82ad56cb" + word(32) + word(len(calls)) + "".join(offsets + calls)
    request = {"to": "0xcA11bde05977b3631167028862bE2a173976CA11", "data": calldata}
    result = rpc.call("eth_call", [request, hex(block)])
    data = bytes.fromhex(result[2:])

    def number(at):
        if at + 32 > len(data):
            raise ValueError("truncated parent reserve result")
        return int.from_bytes(data[at : at + 32], "big")

    array = number(0)
    if number(array) != len(POOLS):
        raise ValueError("missing parent reserves")
    start = array + 32
    reserves = {}
    for index, pool in enumerate(POOLS):
        item = start + number(start + index * 32)
        payload = item + number(item + 32)
        if number(item) != 1 or number(payload) != 96 or payload + 128 > len(data):
            raise ValueError(f"missing parent reserves for {pool}")
        reserves[pool] = number(payload + 32), number(payload + 64)
    return reserves


def read_events(rpc, first_block, last_block, chunk):
    """Read one provider's Sync events for both pools in on-chain order."""
    events = []
    names = {address: name for name, address in POOLS.items()}
    for low in range(first_block, last_block + 1, chunk):
        high = min(low + chunk - 1, last_block)
        logs = rpc.call(
            "eth_getLogs",
            [{
                "address": list(names),
                "topics": [SYNC_TOPIC],
                "fromBlock": hex(low),
                "toBlock": hex(high),
            }],
        )
        for log in logs:
            data = log["data"][2:]
            if (log.get("removed") or [topic.lower() for topic in log["topics"]] != [SYNC_TOPIC]
                    or len(data) != 128):
                raise ValueError("Expected an included Sync log with two reserve words")
            events.append(
                {
                    "block": int(log["blockNumber"], 16),
                    "block_hash": log["blockHash"].lower(),
                    "log_index": int(log["logIndex"], 16),
                    "tx_index": int(log["transactionIndex"], 16),
                    "tx": log["transactionHash"].lower(),
                    "pool": names[log["address"].lower()],
                    "usdc": int(data[0:64], 16),
                    "weth": int(data[64:128], 16),
                }
            )
    events.sort(key=lambda e: (e["block"], e["log_index"]))
    return events


def fetch_events(rpc, check_rpc, first_block, last_block, chunk):
    """Require both providers to agree on every ordered Sync before replay."""
    if urlsplit(rpc.url).hostname == urlsplit(check_rpc.url).hostname:
        raise ValueError("RPC_URL and CHECK_RPC_URL must use different log providers")
    events = read_events(rpc, first_block, last_block, chunk)
    checked = read_events(check_rpc, first_block, last_block, min(chunk, 100))
    if events != checked:
        raise RuntimeError(f"Providers disagree on Sync logs for blocks {first_block}..{last_block}")
    return events


def replay(events, parent_state, first_block):
    """Start with the state entering the first block, then apply each Sync."""
    state = parent_state.copy()
    block_gaps = {}
    excursions = []
    current = None

    block = first_block
    # An excursion already present at entry has no observed opening event.
    for event in chain((None,), events):
        if event is not None:
            block = event["block"]
            state[event["pool"]] = (event["usdc"], event["weth"])
        gap = gap_bps(state)
        block_gaps[block] = gap

        best_input, profit = opportunity(state)
        if profit > 0:
            if current is None:
                current = {
                    "open": event,
                    "uni_at_open": state[UNI] if event is not None else None,
                    "close": None,
                    "peak_gap": gap,
                    "profit": 0,
                }
                excursions.append(current)
            if abs(gap) > abs(current["peak_gap"]):
                current["peak_gap"] = gap
            if profit > current["profit"]:
                current.update(input=best_input, profit=profit,
                               peak_block=block, peak_event=event,
                               gap_at_peak=gap, uni_at_peak=state[UNI])
        elif current is not None:
            current["close"] = event
            current["uni_at_close"] = state[UNI]
            current = None

    return list(block_gaps.items()), excursions


def time_weighted_quantiles(block_gaps, last_block):
    """Quantiles of |gap| where each block counts once, carrying gaps forward."""
    weighted = []
    outside = 0
    for index, (block, gap) in enumerate(block_gaps):
        until = block_gaps[index + 1][0] if index + 1 < len(block_gaps) else last_block + 1
        weight = until - block
        weighted.append((abs(gap), weight))
        if gap < LOWER_BPS or gap > UPPER_BPS:
            outside += weight
    weighted.sort()
    total = sum(weight for _, weight in weighted)

    def percentile(p):
        seen = 0
        for value, weight in weighted:
            seen += weight
            if seen * 100 >= p * total:
                return value
        return weighted[-1][0]

    return total, [percentile(p) for p in (50, 90, 99)], weighted[-1][0], outside


def fee_usdc(fee_wei, uni_reserves):
    """Convert the gas fee in wei to micro-USDC at this event's reserves."""
    return fee_wei * uni_reserves[0] // uni_reserves[1]


def check_event_block(event, block_hash):
    if not block_hash or block_hash.lower() != event["block_hash"]:
        raise RuntimeError(f"block hash does not match Sync log at block {event['block']}")


def describe_transaction(rpc, event, uni_reserves):
    """Who sent the transaction and what it paid. PF-6 for the fee split."""
    receipt = rpc.call("eth_getTransactionReceipt", [event["tx"]])
    receipt_hash = receipt.get("transactionHash") if isinstance(receipt, dict) else None
    if not isinstance(receipt_hash, str) or receipt_hash.lower() != event["tx"].lower():
        raise RuntimeError(f"receipt transaction hash does not match {event['tx']}")
    check_event_block(event, receipt["blockHash"])
    block = rpc.call("eth_getBlockByNumber", [hex(event["block"]), False])
    check_event_block(event, block["hash"])
    gas_used = int(receipt["gasUsed"], 16)
    price = int(receipt["effectiveGasPrice"], 16)
    base_fee = int(block["baseFeePerGas"], 16)
    fee_wei = gas_used * price
    if receipt.get("type") == "0x3" or receipt.get("blobGasUsed") is not None:
        fee_wei += int(receipt["blobGasUsed"], 16) * int(receipt["blobGasPrice"], 16)

    return {
        "from": receipt["from"],
        "to": receipt["to"],
        "gas_used": gas_used,
        "logs": len(receipt["logs"]),
        "fee": fee_usdc(fee_wei, uni_reserves),
        "base_fee_gwei": base_fee / 1e9,
        "priority_gwei": (price - base_fee) / 1e9,
    }


def print_transaction(label, event, info):
    print(
        f"    {label}  block {event['block']} tx #{event['tx_index']:<4}"
        f" {event['pool']:<11} {event['tx']}"
    )
    if info is None:
        return
    print(
        f"            from {info['from']} to {info['to']}\n"
        f"            {info['gas_used']:,} execution gas, {info['logs']} logs,"
        f" fee {usdc(info['fee'], 6)} USDC,"
        f" base fee {info['base_fee_gwei']:.4f} gwei,"
        f" priority fee {info['priority_gwei']:.9f} gwei"
    )


def usdc(amount, places=2):
    return f"{amount / 10**USDC_DECIMALS:,.{places}f}"


def transaction_order(opened, closed):
    """PF-134: count included transactions between the two event positions."""
    if closed["block"] != opened["block"]:
        return "different blocks"
    if closed["tx"] == opened["tx"]:
        return "same transaction"
    between = closed["tx_index"] - opened["tx_index"] - 1
    if between == 0:
        return "adjacent transactions"
    return f"{between} intervening transaction{'s' if between != 1 else ''}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=9000, help="window length (default: 9000)")
    parser.add_argument("--to-block", type=int, help="last block of the window (default: finalized)")
    parser.add_argument(
        "--chunk", type=int, default=3000, help="blocks per primary eth_getLogs request (default: 3000)"
    )
    parser.add_argument(
        "--gas-units",
        type=int,
        default=200_000,
        help="assumed gas of a separate two-swap transaction (default: 200000)",
    )
    args = parser.parse_args()
    if args.blocks <= 0 or args.chunk <= 0 or args.gas_units < 0:
        parser.error("window and chunk sizes must be positive and gas units nonnegative")

    rpc_url = os.environ.get("RPC_URL")
    rpc = Rpc(rpc_url or DEFAULT_RPC_URL)
    state_rpc = Rpc(os.environ.get("STATE_RPC_URL") or rpc_url or DEFAULT_STATE_RPC_URL)
    check_rpc = Rpc(os.environ.get("CHECK_RPC_URL") or DEFAULT_STATE_RPC_URL)
    last_block = args.to_block
    if last_block is None:
        last_block = int(rpc.call("eth_getBlockByNumber", ["finalized", False])["number"], 16)
    first_block = last_block - args.blocks + 1
    if first_block < 1:
        parser.error("the window needs a parent block")

    initial = parent_reserves(state_rpc, first_block - 1)
    events = fetch_events(rpc, check_rpc, first_block, last_block, args.chunk)
    block_gaps, excursions = replay(events, initial, first_block)

    previous = initial.copy()
    changes = dict.fromkeys(POOLS, 0)
    pools_by_tx = {}
    for event in events:
        pool = event["pool"]
        reserves = event["usdc"], event["weth"]
        if reserves != previous[pool]:
            previous[pool] = reserves
            changes[pool] += 1
            pools_by_tx.setdefault(event["tx"], set()).add(pool)
    both = {tx for tx, pools in pools_by_tx.items() if len(pools) == 2}

    def timestamp(block):
        return int(rpc.call("eth_getBlockByNumber", [hex(block), False])["timestamp"], 16)

    hours = (timestamp(last_block) - timestamp(first_block)) / 3600
    print(f"blocks {first_block}..{last_block} ({args.blocks:,} blocks, {hours:.1f} hours)")
    for name, count in changes.items():
        print(f"  {name:<11} {count:5d} reserve changes")
    print(f"  {len(pools_by_tx):,} transactions, {len(both)} of them change both pools")
    print()

    total, (p50, p90, p99), largest, outside = time_weighted_quantiles(
        block_gaps, last_block
    )
    print("absolute gap between the two prices at the end of each block")
    print(f"  median {float(p50):.1f} bps   90% {float(p90):.1f} bps"
          f"   99% {float(p99):.1f} bps   max {float(largest):.1f} bps")
    print(
        f"  signed gap outside the {float(LOWER_BPS):.2f} to {float(UPPER_BPS):+.4f} bps"
        f" fee band in {outside} of {total:,} blocks"
        f" ({outside / total:.2%})"
    )
    print()

    print(f"excursions (a round trip was profitable before gas): {len(excursions)}")
    total_profit = sum(excursion["profit"] for excursion in excursions)
    print(f"  sum of peak gross profits: {usdc(total_profit, 6)} USDC")
    for number, excursion in enumerate(excursions, start=1):
        opened, closed = excursion["open"], excursion["close"]
        print()
        print(
            f"#{number}  widest gap {float(excursion['peak_gap']):+.1f} bps"
            f"   peak gross profit {usdc(excursion['profit'], 6)} USDC"
            f" at an input of {usdc(excursion['input'], 6)} USDC"
        )

        def describe(label, event, reserves):
            try:
                info = describe_transaction(rpc, event, reserves)
            except (RuntimeError, KeyError, TypeError) as error:
                print(f"    transaction details unavailable: {error}")
                info = None
            print_transaction(label, event, info)
            return info

        peak_block = excursion["peak_block"]
        peak_event = excursion["peak_event"]
        if peak_event is None:
            position = f"entry to block {peak_block}"
        else:
            position = f"block {peak_block} tx #{peak_event['tx_index']} log #{peak_event['log_index']}"
        print(f"    profit peak at {position}, gap {float(excursion['gap_at_peak']):+.1f} bps")
        try:
            header = rpc.call("eth_getBlockByNumber", [hex(peak_block), False])
            if peak_event is not None:
                check_event_block(peak_event, header["hash"])
            base_fee = int(header["baseFeePerGas"], 16)
            standalone = fee_usdc(args.gas_units * base_fee, excursion["uni_at_peak"])
            print(f"    {args.gas_units:,} gas at the profit peak in block {peak_block}"
                  f" would cost {usdc(standalone, 6)} USDC at the base fee")
        except (RuntimeError, KeyError, TypeError) as error:
            print(f"    peak base fee unavailable for block {peak_block}: {error}")

        opener = None
        if opened is None:
            print("    already open at the start of the window")
        else:
            opener = describe("opened", opened, excursion["uni_at_open"])
        if closed is None:
            print("    still open at the end of the window")
            continue
        closer = describe("closed", closed, excursion["uni_at_close"])

        kind = "changes both pools" if closed["tx"] in both else "changes one pool only"
        notes = [f"closing transaction {kind}"]
        if opened is not None:
            notes.append(transaction_order(opened, closed))
        if opener and closer and opened["tx"] != closed["tx"] and opener["from"] == closer["from"]:
            notes.append("same sender opened and closed it")
        print("    " + ", ".join(notes))


if __name__ == "__main__":
    main()
