#!/usr/bin/env python3
"""Measure exchange-to-pool footprints over a pinned range of Ethereum blocks."""

import argparse
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone

from public_data import (
    POOLS, PRICE_UNIT, QUOTES, V2_SWAP, V3_SWAP, WETH, Pool, Unavailable, Window,
    latest_window, pool_balances, write_json,
)


WEI = 10**18
MICRO = 10**6
MARK_UNIT = WEI * PRICE_UNIT
HORIZONS = (0, 1, 2, 5, 10)
LESSON6_LOOKBACK = 60
PUBLISHED_LAST = 26527999
PUBLISHED_HASH = "0xfc67c4ddc3d0a744183a1572b7bf0cda5337011381e5134cf50145fee16cd268"
BY_ADDRESS = {pool.address: pool for pool in POOLS}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
APPROVAL = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"
DEPOSIT = "0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c"
WITHDRAWAL = "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65"
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
V4_SWAP = "0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f"


@dataclass(frozen=True)
class Swap:
    pool: Pool
    block: int
    block_hash: str
    tx: str
    tx_index: int
    log_index: int
    weth: int
    quote: int

    @property
    def buys_weth(self) -> bool | None:
        if self.weth * self.quote >= 0:
            return None
        return self.weth > 0


@dataclass(frozen=True)
class Candidate:
    swap: Swap
    sender: str
    gas: int
    tip_per_gas: int

    @property
    def tip(self):
        return self.gas * self.tip_per_gas


def decode_swap(log):
    """PF-80. Both signed amounts are from the swap taker's point of view."""
    pool = BY_ADDRESS[log["address"].lower()]
    if log["topics"][0] != pool.topic:
        raise ValueError(f"unexpected swap topic for {pool.name}")
    data = bytes.fromhex(log["data"][2:])
    if pool.topic == V2_SWAP:
        if len(data) != 128:
            raise ValueError("expected four V2 swap words")
        amounts = [int.from_bytes(data[pos : pos + 32], "big") for pos in range(0, 128, 32)]
        token0, token1 = amounts[2] - amounts[0], amounts[3] - amounts[1]
        if not any(amounts[2:]) or min(token0, token1) >= 0:
            raise ValueError(f"expected an output and a net input in V2 swap {log['transactionHash']}")
    else:
        if len(data) != 160:
            raise ValueError("expected five V3 swap words")
        token0 = -int.from_bytes(data[:32], "big", signed=True)
        token1 = -int.from_bytes(data[32:64], "big", signed=True)
        if token0 * token1 > 0 or token0 == token1 == 0:
            raise ValueError(f"ambiguous swap direction in {log['transactionHash']}")
    weth, quote = (token0, token1) if WETH < QUOTES[pool.quote] else (token1, token0)
    return Swap(pool, int(log["blockNumber"], 16), log["blockHash"], log["transactionHash"],
                int(log["transactionIndex"], 16), int(log["logIndex"], 16), weth, quote)


def first_swaps(swaps):
    seen, positions, first = set(), set(), []
    for swap in sorted(swaps, key=lambda row: (row.block, row.log_index)):
        position = (swap.block, swap.log_index)
        if position in positions:
            raise ValueError(f"duplicate swap log at {position}")
        positions.add(position)
        buys_weth = swap.buys_weth
        if buys_weth is None:
            continue
        key = (swap.block, swap.pool, buys_weth)
        if key not in seen:
            first.append(swap)
            seen.add(key)
    return first


def active_receipt_logs(logs):
    for log in logs:
        if log.get("removed"):
            raise ValueError("removed log in transaction receipt")
        yield log


def swap_log_key(log):
    return (int(log["blockNumber"], 16), log["blockHash"], log["transactionHash"],
            int(log["transactionIndex"], 16), int(log["logIndex"], 16), log["address"].lower(),
            tuple(topic.lower() for topic in log["topics"]), log["data"].lower())


def verified_receipts(window, headers, logs):
    """Check each header's full receipt set, including blocks with no scan results."""
    reported = defaultdict(Counter)
    for log in logs:
        block = int(log["blockNumber"], 16)
        if headers[block]["hash"] != log["blockHash"]:
            raise ValueError("a swap log and its numbered block header disagree")
        reported[block][swap_log_key(log)] += 1
    receipts = {}
    total = in_swap_blocks = 0
    for block, header in headers.items():
        found = Counter()
        block_receipts = window.block_receipts(header)
        total += len(block_receipts)
        if block in reported:
            in_swap_blocks += len(block_receipts)
        for tx, receipt in block_receipts.items():
            for log in active_receipt_logs(receipt["logs"]):
                if (log["address"].lower() not in BY_ADDRESS or not log["topics"]
                        or log["topics"][0] not in (V2_SWAP, V3_SWAP)):
                    continue
                if log["transactionHash"] != tx or log["transactionIndex"] != receipt["transactionIndex"]:
                    raise ValueError(f"swap log does not match its receipt for {tx}")
                found[swap_log_key(log)] += 1
                receipts[tx] = receipt
        if found != reported.get(block, {}):
            raise ValueError(f"pool log scan and receipts disagree at block {block}")
    print(f"Receipt audit: {total} receipts in {len(headers)} blocks;"
          f" {in_swap_blocks} in {len(reported)} blocks with watched swaps,"
          f" {total - in_swap_blocks} in {len(headers) - len(reported)} blocks with none.")
    return receipts


def single_swap(swap, logs):
    """Count swap events across the receipt, allowing transfers of the two tokens."""
    count, matched, unknown = 0, False, False
    for log in active_receipt_logs(logs):
        address = log["address"].lower()
        topic = log["topics"][0] if log["topics"] else None
        if topic in (V2_SWAP, V3_SWAP, V4_SWAP):
            count += 1
            if address == swap.pool.address and int(log["logIndex"], 16) == swap.log_index:
                matched = decode_swap(log) == swap
        elif topic in (TRANSFER, APPROVAL) and address in (WETH, QUOTES[swap.pool.quote]):
            continue
        elif topic in (DEPOSIT, WITHDRAWAL) and address == WETH:
            continue
        elif topic == SYNC and address == swap.pool.address and swap.pool.topic == V2_SWAP:
            continue
        else:
            unknown = True
    if not matched:
        raise ValueError(f"receipt lacks the requested swap {swap.tx} log {swap.log_index}")
    if count > 1:
        return "multiple swaps"
    return "unclassified receipt" if unknown else "single swap"


def select(first, headers, receipts, listed_quotes):
    rejected, candidates = Counter(), []
    for swap in first:
        header, receipt = headers[swap.block], receipts[swap.tx]
        if (header["hash"] != swap.block_hash or receipt["blockHash"] != swap.block_hash
                or receipt["transactionHash"] != swap.tx
                or int(receipt["transactionIndex"], 16) != swap.tx_index
                or int(receipt["status"], 16) != 1):
            raise ValueError(f"receipt/header mismatch for {swap.tx}")
        reason = single_swap(swap, receipt["logs"])
        if reason != "single swap":
            rejected[reason] += 1
            continue
        rate = int(receipt["effectiveGasPrice"], 16) - int(header["baseFeePerGas"], 16)
        gas = int(receipt["gasUsed"], 16)
        if rate < 0 or gas <= 0:
            raise ValueError(f"invalid gas charge for {swap.tx}")
        if rate == 0:
            rejected["zero priority fee"] += 1
            continue
        if swap.pool.quote not in listed_quotes:
            rejected["unconfirmed Binance market"] += 1
            continue
        candidates.append(Candidate(swap, receipt["from"].lower(), gas, rate))
    return candidates, rejected


def markout(swap, price):
    """Value the two pool swap legs from the taker's side, in 1 / MARK_UNIT quote tokens."""
    return swap.quote * (MARK_UNIT // MICRO) + swap.weth * price


def exact(value, unit):
    sign = "-" if value < 0 else ""
    whole, remainder = divmod(abs(value), unit)
    fraction = str(remainder).zfill(len(str(unit)) - 1).rstrip("0")
    return f"{sign}{whole}" + (f".{fraction}" if fraction else "")


def at_horizons(swap, timestamp, prices):
    market = prices[swap.pool.quote]
    return {offset: markout(swap, market[timestamp + offset])
            if timestamp + offset in market else None for offset in HORIZONS}


def combined_curve(priced, marks, prices, headers):
    """Convert each mark at its own ETH/quote rate, rounding down to one wei."""
    totals = {}
    for offset in HORIZONS:
        total = 0
        for swap in priced:
            second = timestamp(headers[swap.block]) + offset
            total += marks[swap][offset] // prices[swap.pool.quote][second]
        totals[offset] = total
    return totals


def percent(part, whole):
    if not whole:
        return "n/a"
    if 0 < part * 1000 < whole:
        return "<0.1%"
    return f"{part / whole:.1%}"


def label(header):
    raw = bytes.fromhex(header["extraData"][2:])
    try:
        text = raw.rstrip(b"\0").decode()
    except UnicodeDecodeError:
        return header["extraData"]
    return text if text and text.isprintable() else header["extraData"]


def timestamp(header):
    return int(header["timestamp"], 16)


def utc(second):
    return datetime.fromtimestamp(second, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def report_pools(swaps, candidates, balances, marks, listed, prices, headers):
    print("\npool | WETH held at end | swaps: passing/all | WETH: passing/all | share | priority ETH")
    for pool in POOLS:
        trades = [swap for swap in swaps if swap.pool == pool]
        passed = [trade for trade in candidates if trade.swap.pool == pool]
        volume = sum(abs(swap.weth) for swap in trades)
        passing = sum(abs(trade.swap.weth) for trade in passed)
        tips = sum(trade.tip for trade in passed)
        share = percent(passing, volume) if pool.quote in listed else "listing unconfirmed"
        print(f"{pool.name} | {balances[pool] / WEI:,.2f} | {len(passed)}/{len(trades)}"
              f" | {passing / WEI:,.4f}/{volume / WEI:,.4f} | {share}"
              f" | {exact(tips, WEI)}")
    all_volume = sum(abs(swap.weth) for swap in swaps)
    pass_volume = sum(abs(trade.swap.weth) for trade in candidates)
    share = (percent(pass_volume, all_volume) if all(swap.pool.quote in listed for swap in swaps)
             else "incomplete listing evidence")
    print(f"All pools | {pass_volume / WEI:,.4f} / {all_volume / WEI:,.4f} WETH"
          f" | passing share: {share}")
    print("\ngross markout of the two swap legs for the taker, in quote tokens (volume-weighted bps)")
    print("pool | priced/passing | " + " | ".join(f"+{offset}s" for offset in HORIZONS))
    for pool in POOLS:
        passed = [trade.swap for trade in candidates if trade.swap.pool == pool]
        priced = [swap for swap in passed if None not in marks[swap].values()]
        volume = sum(abs(swap.quote) for swap in priced) * (MARK_UNIT // MICRO)
        cells = []
        for offset in HORIZONS:
            total = sum(marks[swap][offset] for swap in priced)
            places = 6 if 0 < abs(total) < MARK_UNIT // 100 else 2
            cells.append(f"{total / MARK_UNIT:+,.{places}f} ({total * 10_000 / volume:+.2f})"
                         if volume else "n/a")
        print(f"{pool.name} | {len(priced)}/{len(passed)} | " + " | ".join(cells))
    priced = [swap for swap in marks if None not in marks[swap].values()]
    volume = sum(abs(swap.weth) for swap in priced)
    if volume:
        totals = combined_curve(priced, marks, prices, headers)
        cells = [f"{total / WEI:+.5f} ({total * 10_000 / volume:+.2f})" for total in totals.values()]
        print(f"All pools (WETH) | {len(priced)}/{len(candidates)} | " + " | ".join(cells))


def lesson6_pool_result(swap, market, second):
    """Pool-side micro-USDC at the latest close within lesson 6's lookback."""
    # The close indexed at second - 60 is already 60.001 seconds old (PF-84).
    for back in range(LESSON6_LOOKBACK):
        if second - back in market:
            price_micro = market[second - back] // (PRICE_UNIT // MICRO)
            return -swap.quote + (-swap.weth * price_micro) // WEI
    return None


def report_positions(swaps, first, candidates, headers, prices):
    passed = {trade.swap for trade in candidates}
    v2 = [swap for swap in swaps if swap.pool.topic == V2_SWAP]
    market = prices["USDC"]
    results = {swap: lesson6_pool_result(swap, market, timestamp(headers[swap.block])) for swap in v2}
    losses = [swap for swap, result in results.items() if result is not None and result < 0]
    first_set = set(first)
    print("\npopulation | swaps | first of pool/direction | top three transactions | both")
    for name, rows in (("all", swaps), ("passing", passed), ("V2 pool losses (lesson 6 clock)", losses)):
        early = [swap for swap in rows if swap.tx_index < 3]
        print(f"{name} | {len(rows)} | {sum(swap in first_set for swap in rows)}"
              f" | {len(early)} | {sum(swap in first_set for swap in early)}")
    priced = sum(value is not None for value in results.values())
    print(f"V2 priced for lesson 6 comparison: {priced}/{len(v2)}")
    if passed:
        late = max(passed, key=lambda swap: (swap.tx_index, swap.block, swap.log_index))
        direction = "bought" if late.buys_weth else "sold"
        print(f"Latest position among passing swaps: block {late.block}, {late.pool.name},"
              f" {direction} WETH, transaction index {late.tx_index}, {late.tx}")


def report_addresses(candidates, headers):
    counts, volumes = Counter(), Counter()
    producer_blocks, tags = defaultdict(set), defaultdict(set)
    producer_counts, producer_tips = Counter(), Counter()
    for trade in candidates:
        counts[trade.sender] += 1
        volumes[trade.sender] += abs(trade.swap.weth)
        header = headers[trade.swap.block]
        address = header["miner"].lower()
        producer_blocks[address].add(trade.swap.block)
        tags[address].add(label(header))
        producer_counts[address] += 1
        producer_tips[address] += trade.tip
    print(f"\n{len(counts)} senders | swaps | WETH, ranked by passing volume")
    for address, volume in volumes.most_common():
        print(f"{address} | {counts[address]} | {volume / WEI:,.4f}")
    for number in (1, 3, 11):
        top_volume = sum(value for _, value in volumes.most_common(number))
        top_count = sum(value for _, value in counts.most_common(number))
        print(f"Top {number} by WETH: {percent(top_volume, volumes.total())}"
              f" | top {number} by count: {percent(top_count, counts.total())}")
    print("\nfee recipient | block extraData | passing blocks | swaps | priority ETH")
    for address, count in producer_counts.most_common():
        print(f"{address} | {', '.join(sorted(tags[address]))} | {len(producer_blocks[address])}"
              f" | {count} | {exact(producer_tips[address], WEI)}")


def save_candidates(window, candidates, headers, marks, proposers, prices):
    rows = []
    for trade in candidates:
        swap = trade.swap
        header = headers[swap.block]
        market = prices[swap.pool.quote]
        start = timestamp(header)
        rows.append({
            "pool": swap.pool.address, "quote_token": swap.pool.quote, "block": swap.block,
            "block_hash": swap.block_hash, "timestamp": timestamp(header), "tx": swap.tx,
            "tx_index": swap.tx_index, "log_index": swap.log_index, "sender": trade.sender,
            "proposer_index": proposers.get(swap.block), "block_extra_data": header["extraData"],
            "fee_recipient": header["miner"].lower(), "gas_used": trade.gas,
            "priority_wei_per_gas": trade.tip_per_gas, "priority_wei": trade.tip,
            "taker_weth_wei": swap.weth, "taker_quote_micro": swap.quote,
            "binance_quote_per_eth": {
                offset: exact(market[start + offset], PRICE_UNIT) if start + offset in market else None
                for offset in HORIZONS
            },
            "markout_quote": {offset: exact(value, MARK_UNIT) if value is not None else None
                              for offset, value in marks[swap].items()},
        })
    write_json(window.directory / "candidates.json", rows)


def run(window, end_hash=None):
    headers = window.headers()
    end = headers[window.last]
    if end_hash is not None and end["hash"] != end_hash:
        raise ValueError(f"block {window.last} does not match the finalized end hash {end_hash}")
    if window.last == PUBLISHED_LAST and end["hash"] != PUBLISHED_HASH:
        raise ValueError(f"block {window.last} does not match the published end hash {PUBLISHED_HASH}")
    window.check_finalized(end)
    low, high = timestamp(headers[window.first]), timestamp(headers[window.last])
    print(f"Blocks {window.first}..{window.last}, {utc(low)} to {utc(high)}", flush=True)
    print(f"End hash {headers[window.last]['hash']}", flush=True)
    balances = pool_balances(window, headers[window.last]["hash"])
    logs = window.logs()
    receipts = verified_receipts(window, headers, logs)
    swaps = [decode_swap(log) for log in logs]
    first = first_swaps(swaps)
    prices, listed = {}, set()
    for quote in QUOTES:
        prices[quote], trades = window.prices("ETH" + quote, low, high, max(HORIZONS))
        if trades:
            listed.add(quote)
        print(f"ETH{quote}: {len(prices[quote])}/{high + max(HORIZONS) - low + 1} second closes,"
              f" {trades} trades in available candles opening within the block window")
    # Only the lesson 6 comparison can use a close before the first block.
    first_v2 = min((timestamp(headers[swap.block]) for swap in swaps if swap.pool.topic == V2_SWAP),
                   default=None)
    if (first_v2 is not None and first_v2 - low < LESSON6_LOOKBACK
            and not any(second <= first_v2 for second in prices["USDC"])):
        earlier, _ = window.prices("ETHUSDC", first_v2 - LESSON6_LOOKBACK, low - 1, 0)
        prices["USDC"].update(earlier)
    candidates, rejected = select(first, headers, receipts, listed)
    candidate_headers = {trade.swap.block: headers[trade.swap.block] for trade in candidates}
    proposers = window.proposers(candidate_headers)
    marks = {trade.swap: at_horizons(trade.swap, timestamp(headers[trade.swap.block]), prices)
             for trade in candidates}
    print(f"\n{len(swaps)} pool swaps, {len(first)} first in direction,"
          f" {len({swap.tx for swap in first})} transactions with a first swap")
    for reason in ("multiple swaps", "unclassified receipt", "zero priority fee", "unconfirmed Binance market"):
        print(f"{reason}: {rejected[reason]}")
    strict = [trade for trade in candidates if trade.tip_per_gas >= 10**9 and trade.gas <= 400_000]
    tips = sum(trade.tip for trade in candidates)
    print(f"Passing: {len(candidates)} | priority fees: {exact(tips, WEI)} ETH")
    print(f"Also tip >= 1 gwei/gas and gas <= 400,000: {len(strict)}"
          f" | {sum(abs(trade.swap.weth) for trade in strict) / WEI:,.4f} WETH")
    report_pools(swaps, candidates, balances, marks, listed, prices, headers)
    report_positions(swaps, first, candidates, headers, prices)
    report_addresses(candidates, headers)
    print(f"Beacon proposers: {len(set(proposers.values()))} validator indices,"
          f" verified for {len(proposers)}/{len(candidate_headers)} passing blocks")
    save_candidates(window, candidates, headers, marks, proposers, prices)
    print(f"\nPer-transaction amounts and marks: {window.directory / 'candidates.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blocks", type=int, default=300, help="number of consecutive blocks (default 300)")
    parser.add_argument("--to-block", type=int, help="inclusive end block (default: finalized)")
    parser.add_argument("--offline", action="store_true", help="use only the cache for this window")
    args = parser.parse_args()
    if args.offline and args.to_block is None:
        parser.error("--offline requires --to-block")
    if args.blocks < 1:
        parser.error("--blocks must be positive")
    if args.to_block is None:
        window, end_hash = latest_window(args.blocks)
    else:
        if args.to_block < args.blocks - 1:
            parser.error("window begins before block zero")
        window = Window(args.to_block - args.blocks + 1, args.to_block, args.offline)
        end_hash = window.selected_end_hash()
    try:
        run(window, end_hash)
    finally:
        print(f"HTTP attempts this invocation: {window.evidence.network_requests}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (Unavailable, ValueError) as error:
        raise SystemExit(str(error)) from None
