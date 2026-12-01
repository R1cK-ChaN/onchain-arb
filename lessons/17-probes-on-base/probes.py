#!/usr/bin/env python3
"""Compare silent calls, swaps that close a cycle, and reverts in Base receipts."""

import argparse
import csv
import os
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from chain import Reader
from swaps import cycle_route, is_verified_swap, swap_emitters, swap_logs, verified_pools


DATA = Path(__file__).resolve().parent / "data"
END_BLOCK = 64_238_567
DEFAULT_RPC = "https://mainnet.base.org"
DEPOSIT = 0x7E


def fee_parts(receipt):
    """Return execution, L1 data and operator charges in wei (PF-64)."""
    if int(receipt["type"], 16) == DEPOSIT:
        return 0, 0, 0
    gas = int(receipt["gasUsed"], 16)
    execution = gas * int(receipt["effectiveGasPrice"], 16)
    l1 = int(receipt["l1Fee"], 16)
    if ("operatorFeeScalar" in receipt) != ("operatorFeeConstant" in receipt):
        raise ValueError("incomplete operator fee parameters")
    scalar = int(receipt.get("operatorFeeScalar", "0x0"), 16)
    constant = int(receipt.get("operatorFeeConstant", "0x0"), 16)
    if "daFootprintGasScalar" in receipt:
        operator = gas * scalar * 100 + constant
    else:
        operator = gas * scalar // 1_000_000 + constant
    return execution, l1, operator


@dataclass
class Transaction:
    block: int
    position: int
    tx_hash: str
    target: str | None
    tx_type: int
    status: int
    gas: int
    fees: tuple
    logs: list = field(repr=False)
    contract: bool | None = None
    route: tuple = ()
    has_swap: bool = False

    @classmethod
    def from_receipt(cls, receipt):
        status = int(receipt["status"], 16)
        if status not in (0, 1) or not isinstance(receipt["logs"], list):
            raise ValueError("expected a receipt status and log array")
        target = receipt["to"]
        return cls(
            int(receipt["blockNumber"], 16), int(receipt["transactionIndex"], 16),
            receipt["transactionHash"], target.lower() if target else None,
            int(receipt["type"], 16), status, int(receipt["gasUsed"], 16),
            fee_parts(receipt), receipt["logs"],
        )

    @property
    def ordinary_call(self):
        return self.tx_type != DEPOSIT and self.target is not None

    @property
    def silent(self):
        return self.ordinary_call and self.status == 1 and not self.logs


def classify(reader, blocks, minimum):
    """Check code at each call's block. Check pool membership at the window end."""
    rows = [Transaction.from_receipt(r) for _, receipts in blocks for r in receipts]
    counts = Counter(tx.target for tx in rows if tx.silent)
    possible = {address for address, count in counts.items() if count >= minimum}

    by_block = defaultdict(list)
    for tx in rows:
        if tx.silent or (tx.ordinary_call and tx.target in possible):
            by_block[tx.block].append(tx)
    for header, _ in blocks:
        calls = by_block[int(header["number"], 16)]
        codes = reader.contracts({tx.target for tx in calls}, header)
        for tx in calls:
            tx.contract = codes[tx.target]

    counts = Counter(tx.target for tx in rows if tx.silent and tx.contract)
    frequent = {address for address, count in counts.items() if count >= minimum}
    groups = defaultdict(list)
    emitters = set()
    for tx in rows:
        if tx.contract and tx.target in frequent:
            groups[tx.target].append(tx)
            if tx.status == 1:
                emitters.update(swap_emitters(tx.logs))
    pools = verified_pools(emitters, lambda calls: reader.multicall(calls, blocks[-1][0]))
    for group in groups.values():
        for tx in group:
            if tx.status == 1 and tx.logs:
                tx.has_swap = any(is_verified_swap(log, pools) for log in swap_logs(tx.logs))
                tx.route = cycle_route(tx.logs, pools, tx.target)
    return rows, groups, pools


def percent(numerator, denominator):
    return f"{100 * numerator / denominator:.3f}%" if denominator else "n/a"


def utc(header):
    if header.get("timestampMs") is None:
        return datetime.fromtimestamp(int(header["timestamp"], 16), timezone.utc).isoformat()
    millis = int(header["timestampMs"], 16)
    instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=millis)
    return instant.isoformat(timespec="milliseconds")


def print_report(blocks, rows, groups, pools):
    first, last = blocks[0][0], blocks[-1][0]
    print(f"Base {int(first['number'], 16)} .. {int(last['number'], 16)} "
          f"({len(blocks)} blocks), {utc(first)} .. {utc(last)}")
    print(f"First hash {first['hash']}\nLast hash  {last['hash']}")
    base_fees = [int(h["baseFeePerGas"], 16) for h, _ in blocks]
    print(f"L2 base fee range {min(base_fees)} .. {max(base_fees)} wei/gas")
    gas = sum(int(h["gasUsed"], 16) for h, _ in blocks)
    print(f"{len(rows)} receipts, {gas} block gas used")
    cohort = {address for address, group in groups.items() if any(tx.route for tx in group)}
    in_cohort = [tx for address in cohort for tx in groups[address]]
    candidates = [tx for tx in rows if tx.silent and tx.contract]
    print(f"{len(groups)} frequent contract targets, {len(pools)} factory-verified pool addresses, "
          f"{len(cohort)} frequent targets with a cycle")
    print("category | transactions | gas used | share of block gas | fee paid (wei)")
    for label, subset in (
        ("deposits", [tx for tx in rows if tx.tx_type == DEPOSIT]),
        ("all candidate silent calls", candidates),
        ("all reverted transactions", [tx for tx in rows if tx.status == 0]),
        ("all calls to cycle targets", in_cohort),
        ("silent at cycle targets", [tx for tx in in_cohort if tx.silent]),
        ("reverts at cycle targets", [tx for tx in in_cohort if tx.status == 0]),
        ("fills at cycle targets", [tx for tx in in_cohort if tx.route]),
    ):
        used = sum(tx.gas for tx in subset)
        fee = sum(sum(tx.fees) for tx in subset)
        print(f"{label} | {len(subset)} | {used} | {percent(used, gas)} | {fee}")
    print("target | attempts | silent | fills | fill rate | reverts | other logged | with swap | "
          "silent gas | silent fee (wei)")
    for address, group in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        silent = [tx for tx in group if tx.silent]
        fills = sum(bool(tx.route) for tx in group)
        reverts = sum(tx.status == 0 for tx in group)
        other = len(group) - len(silent) - fills - reverts
        print(f"{address} | {len(group)} | {len(silent)} | {fills} | "
              f"{percent(fills, len(group))} | {reverts} | {other} | "
              f"{sum(tx.has_swap for tx in group)} | "
              f"{sum(tx.gas for tx in silent)} | {sum(sum(tx.fees) for tx in silent)}")
    fills = sum(bool(tx.route) for tx in in_cohort)
    print(f"Fill rate at cycle targets {fills}/{len(in_cohort)} = {percent(fills, len(in_cohort))}")
    reverted = sum(tx.status == 0 for tx in rows)
    reverted_at_targets = sum(tx.status == 0 for tx in in_cohort)
    print(f"Reverted transaction share: all {reverted}/{len(rows)} = {percent(reverted, len(rows))}, "
          f"at cycle targets {reverted_at_targets}/{len(in_cohort)} = "
          f"{percent(reverted_at_targets, len(in_cohort))}")


def save_csv(path, rows, groups):
    path.parent.mkdir(parents=True, exist_ok=True)
    cohort = {addr for addr, group in groups.items() if any(tx.route for tx in group)}
    with tempfile.NamedTemporaryFile("w", dir=path.parent, newline="", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            writer = csv.writer(handle)
            writer.writerow((
                "block", "position", "tx_hash", "target", "type", "status", "gas_used", "log_count",
                "execution_wei", "l1_fee_wei", "operator_fee_wei", "fee_paid_wei",
                "silent_contract_call", "frequent_contract_call", "cycle_target_call",
                "screened_swap", "token_route",
            ))
            for tx in rows:
                screened = bool(tx.contract) and tx.target in groups
                writer.writerow((
                    tx.block, tx.position, tx.tx_hash, tx.target, hex(tx.tx_type), tx.status,
                    tx.gas, len(tx.logs), *tx.fees, sum(tx.fees), int(tx.silent and bool(tx.contract)),
                    int(screened), int(bool(tx.contract) and tx.target in cohort),
                    int(tx.has_swap) if screened else None, " ".join(tx.route),
                ))
            handle.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    end = parser.add_mutually_exclusive_group()
    end.add_argument("--end", type=int, default=END_BLOCK, help="last block, inclusive")
    end.add_argument("--finalized", action="store_true", help="choose the finalized head once")
    end.add_argument("--finalized-only", action="store_true", help="observe just the finalized header")
    parser.add_argument("--data-dir", type=Path, default=DATA, help="directory holding RPC evidence")
    parser.add_argument("--csv-dir", type=Path, help="CSV output directory (defaults to --data-dir)")
    parser.add_argument("--blocks", type=int, default=300, help="number of consecutive blocks")
    parser.add_argument("--min-silent", type=int, default=5, help="minimum silent calls per target")
    parser.add_argument("--offline", action="store_true", help="require all inputs in the local cache")
    args = parser.parse_args()
    if args.blocks < 1 or args.min_silent < 1:
        parser.error("--blocks and --min-silent must be positive")
    reader = Reader(os.environ.get("BASE_RPC_URL", DEFAULT_RPC), args.data_dir, args.offline)
    if args.finalized_only:
        header = reader.finalized_header()
        print(f"Base finalized {int(header['number'], 16)} | {header['hash']} | {utc(header)}")
        return
    last = int(reader.finalized_header()["number"], 16) if args.finalized else args.end
    start = last - args.blocks + 1
    if start < 0:
        parser.error("block range starts before genesis")
    blocks = list(reader.blocks(start, last))
    rows, groups, pools = classify(reader, blocks, args.min_silent)
    reader.check_end_hash(blocks[-1][0])
    csv_path = (args.csv_dir or args.data_dir) / f"transactions-{start}-{last}-min{args.min_silent}.csv"
    save_csv(csv_path, rows, groups)
    print_report(blocks, rows, groups, pools)
    print(f"Transactions CSV {csv_path.name}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"Could not complete the window: {error}")
