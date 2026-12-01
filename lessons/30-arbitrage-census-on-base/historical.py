#!/usr/bin/env python3
"""Recheck the archived Ethereum rows used for the lesson 30 comparison."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
from statistics import median
import subprocess
from types import ModuleType

import census
import chain
import evidence
import pools


FIRST, LAST = 26_527_425, 26_527_474
FIRST_HASH = "0xf272e7c8a7257f822ff1af4a1fbbd5ad5afc99a32bde7ef1f3a773cf56d24c07"
LAST_HASH = "0x5a6abff96178e39c3cd1ca759b1a7788df1a864eb7e98aef18690857152e2e02"
REVISION = "272b8b7f225ab57963e237c9da44d30bfd1b3662"
ARCHIVE_FILES = {
    "detect.py": "cf4df49c48942b512316f5d944183e228e7e3d2e88bc54d499636e12a805e090",
    "README.md": "d91462f0ceac847cc7a023dd05cfe777d30fe8aa9eba9388d099b6dd0923627e",
    "transactions.md": "f46ab92da2a35e7a82c58647b03c655dd79b070eabe11fe5de9600624929ed3f",
}
RECEIPT_URL = "https://ethereum-rpc.publicnode.com"
STATE_URL = "https://rpc.mevblocker.io/archive"
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"  # PF-1
USDT = "0xdac17f958d2ee523a2206206994597c13d831ec7"  # PF-76
TOKENS = {"WETH": (WETH, 18), "USDT": (USDT, 6)}


def archive_file(name, data, offline):
    path = data / "archived" / REVISION[:7] / (name + ".source")
    saved = path.exists()
    if saved or offline:
        raw = path.read_bytes()
    else:
        source = f"{REVISION}:lessons/21-atomic-arbitrage-census/{name}"
        raw = subprocess.check_output(
            ["git", "--no-optional-locks", "-c", "protocol.allow=never", "show", source],
            cwd=Path(__file__).resolve().parent,
        )
    if hashlib.sha256(raw).hexdigest() != ARCHIVE_FILES[name]:
        raise ValueError(f"archived file differs from revision {REVISION}: {name}")
    if not saved:
        path.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_atomic(path, raw)
    return raw.decode("utf-8")


def archived_rows(table):
    rows = []
    for line in table.splitlines():
        if not re.match(r"^\| \d", line):
            continue
        height, place, transaction, count, gross, fee, sender, target = (
            cell.strip() for cell in line[1:-1].split("|")
        )
        amount, symbol = gross.split()
        token, places = TOKENS[symbol]
        units = Fraction(amount) * 10**places
        if units.denominator != 1:
            raise ValueError("archived token gain is not a whole number of base units")
        index, size = map(int, place.split("/"))
        rows.append({
            "block": int(height), "hash": re.search(r"/tx/(0x[0-9a-f]{64})\)", transaction)[1],
            "position": index, "transactions_in_block": size, "pools": int(count),
            "gross_raw": int(units), "start_token": token, "total_fee_wei": int(fee.replace(",", "")),
            "sender": re.search(r"/address/(0x[0-9a-f]{40})\)", sender)[1],
            "target": re.search(r"/address/(0x[0-9a-f]{40})\)", target)[1],
        })
    if not rows or len({row["hash"] for row in rows}) != len(rows):
        raise ValueError("missing or duplicate archived transaction")
    return rows


def small_batches(rpc, calls):
    return [reply for start in range(0, len(calls), 4)
            for reply in rpc.batch(calls[start:start + 4])]


def headers_in_window(rpc):
    heights = range(FIRST - 1, LAST + 1)
    headers = small_batches(rpc, [("eth_getBlockByNumber", [hex(n), False]) for n in heights])
    previous = None
    for n, header in zip(heights, headers, strict=True):
        chain.header_identity(header, n)
        if previous and (header["parentHash"] != previous["hash"]
                         or int(header["timestamp"], 16) <= int(previous["timestamp"], 16)):
            raise ValueError(f"Ethereum header {n} does not extend the preceding header")
        previous = header
    if headers[1]["hash"] != FIRST_HASH or headers[-1]["hash"] != LAST_HASH:
        raise ValueError("Ethereum endpoints differ from the published block hashes")
    return dict(zip(heights, headers, strict=True))


def check_receipt(tx_hash, receipt, header):
    if not receipt or receipt["transactionHash"] != tx_hash:
        raise ValueError(f"wrong individual receipt for {tx_hash}")
    i = int(receipt["transactionIndex"], 16)
    hashes = header["transactions"]
    if (receipt["blockHash"] != header["hash"] or receipt["blockNumber"] != header["number"]
            or not 0 <= i < len(hashes) or hashes[i] != tx_hash):
        raise ValueError(f"receipt does not match its block's transaction list: {tx_hash}")
    chain.checked_receipt_bloom(receipt, int(header["number"], 16), i)
    previous = None
    for log in receipt["logs"]:
        if (any(log[key] != receipt[key] for key in
                ("blockHash", "blockNumber", "transactionHash", "transactionIndex"))
                or log.get("removed", False)):
            raise ValueError(f"wrong log identity in {tx_hash}")
        index = int(log["logIndex"], 16)
        if previous is not None and previous + 1 != index:
            raise ValueError(f"wrong log order in {tx_hash}")
        previous = index


def token_pairs_for_emitters(addresses, block_hash, state_rpc):
    emitters = sorted(addresses)
    calls = [(emitter, selector) for emitter in emitters for selector in (pools.TOKEN0, pools.TOKEN1)]
    if not calls:
        return {}
    tx = {"to": pools.MULTICALL3, "data": pools.encode_aggregate3(calls)}
    block = {"blockHash": block_hash, "requireCanonical": True}
    result, = state_rpc.batch([("eth_call", [tx, block])])
    tokens = list(map(pools.abi_address, pools.decode_aggregate3(result, len(calls))))
    return {address: (a, b) if a and b and a != b else None
            for address, a, b in zip(emitters, tokens[::2], tokens[1::2], strict=True)}


def transaction_row(receipt, header, cycle):
    return {
        "block": int(receipt["blockNumber"], 16), "hash": receipt["transactionHash"],
        "position": int(receipt["transactionIndex"], 16) + 1,
        "transactions_in_block": len(header["transactions"]),
        "pools": len(cycle.legs),
        "gross_raw": cycle.profit, "start_token": cycle.start_token,
        "total_fee_wei": int(receipt["gasUsed"], 16) * int(receipt["effectiveGasPrice"], 16),
        "sender": receipt["from"].lower(), "target": receipt["to"].lower() if receipt["to"] else None,
        "legs": [asdict(leg) for leg in cycle.legs],
    }


def stamp(header):
    utc = datetime.fromtimestamp(int(header["timestamp"], 16), timezone.utc)
    return {"number": int(header["number"], 16), "hash": header["hash"],
            "utc": utc.isoformat(timespec="milliseconds")}


def recheck_archived_rows(archive, headers, receipt_rpc, state_rpc, detector):
    calls = [("eth_getTransactionReceipt", [r["hash"]]) for r in archive]
    receipts = small_batches(receipt_rpc, calls)
    emitters = defaultdict(set)
    for row, receipt in zip(archive, receipts, strict=True):
        if not receipt:
            raise ValueError(f"missing archived receipt {row['hash']}")
        header = headers[int(receipt["blockNumber"], 16)]
        check_receipt(row["hash"], receipt, header)
        emitters[header["hash"]].update(detector.candidate_pools(receipt))
    pairs = {key: token_pairs_for_emitters(addresses, key, state_rpc) for key, addresses in emitters.items()}
    transactions = []
    for receipt in receipts:
        reason, cycle = detector.receipt_cycle(receipt, pairs[receipt["blockHash"]])
        if reason == "arbitrage":
            transactions.append(transaction_row(receipt, headers[int(receipt["blockNumber"], 16)], cycle))
    return transactions


def summary(rows, blocks, elapsed_ms):
    weth = [r for r in rows if r["start_token"] == WETH]
    gains = [r["gross_raw"] for r in weth]
    fees = [r["total_fee_wei"] for r in weth]
    shares = [Fraction(100 * fee, gain) for fee, gain in zip(fees, gains, strict=True)]
    return {
        "arbitrages": len(rows),
        "arbitrages_per_minute": census.decimal_text(Fraction(60_000 * len(rows), elapsed_ms), 6),
        "arbitrages_per_block": census.decimal_text(Fraction(len(rows), blocks), 6),
        "gains_by_start_token": {token: {"count": count} for token, count in
                                 Counter(r["start_token"] for r in rows).items()},
        "median_fee_wei": census.median_text([r["total_fee_wei"] for r in rows]),
        "weth_routes": {
            "count": len(weth), "median_gross_wei": census.median_text(gains),
            "fees_as_pct_of_total_gain": census.decimal_text(Fraction(100 * sum(fees), sum(gains)), 4)
            if weth else None,
            "median_fee_as_pct_of_own_gain": census.decimal_text(median(shares), 4) if weth else None,
        },
    }


def compare_all(archive, measured):
    archived = {row["hash"]: row for row in archive}
    actual = {row["hash"]: row for row in measured}
    differences = []
    for tx in sorted(archived.keys() | actual.keys()):
        if tx not in actual or tx not in archived:
            differences.append({"hash": tx, "field": "matched", "published": tx in archived,
                                "rechecked": tx in actual})
            continue
        for field, old in archived[tx].items():
            if old != actual[tx][field]:
                differences.append({"hash": tx, "field": field, "published": old,
                                    "rechecked": actual[tx][field]})
    return differences


def full_census(headers, receipt_rpc, state_rpc, detector):
    transactions = []
    outcomes = Counter()
    losing = 0
    heights = list(range(FIRST, LAST + 1))
    for start in range(0, len(heights), 4):
        group = {n: headers[n] for n in heights[start:start + 4]}
        tails = chain.last_logging_receipts(group, receipt_rpc.batch)
        for height, header in group.items():
            bulk, = receipt_rpc.batch([("eth_getBlockReceipts", [hex(height)])])
            block = chain.checked_block(height, header, bulk, tails.get(height), base=False)
            receipts = block["receipts"]
            emitters = {pool for r in receipts for pool in detector.candidate_pools(r)}
            pairs = token_pairs_for_emitters(emitters, block["hash"], state_rpc)
            results = detector.classify_block(receipts, pairs)
            for receipt, (reason, cycle) in zip(receipts, results, strict=True):
                outcomes[reason] += 1
                # The published screen removes losing cycles from its return value.
                if reason == "no_gain":
                    _, opening = detector.receipt_cycle(receipt, pairs)
                    losing += opening is not None and opening.profit < 0
                if cycle is not None:
                    transactions.append(transaction_row(receipt, header, cycle))
    return transactions, {
        "receipts": sum(outcomes.values()), "receipts_by_result": dict(sorted(outcomes.items())),
        "losing_openings": losing,
    }


def run(data, receipt_url, state_url, offline, full_window=False):
    archive = archive_file("README.md", data, offline)
    if "No amount-matched loop broke even or lost" not in " ".join(archive.split()):
        raise ValueError("missing archived statement about losing openings")
    rows = archived_rows(archive_file("transactions.md", data, offline))
    receipt_rpc = evidence.Rpc(data, receipt_url, offline)
    state_rpc = receipt_rpc if receipt_url == state_url else evidence.Rpc(data, state_url, offline)
    for rpc in dict.fromkeys((receipt_rpc, state_rpc)):
        if rpc.batch([("eth_chainId", [])]) != ["0x1"]:
            raise ValueError("expected Ethereum mainnet")
    headers = headers_in_window(receipt_rpc)
    # Only execute source bytes that passed the pinned digest in archive_file.
    source = archive_file("detect.py", data, offline)
    detector = ModuleType("archived_ethereum_detector")
    exec(compile(source, f"{REVISION}/detect.py", "exec"), detector.__dict__)
    if full_window:
        transactions, details = full_census(headers, receipt_rpc, state_rpc, detector)
        scope = "All transactions in the archived range were scanned with its original detector."
    else:
        transactions = recheck_archived_rows(rows, headers, receipt_rpc, state_rpc, detector)
        details = {}
        scope = "Only the archived match list was rechecked. Losing openings use the archived census."
    differences = compare_all(rows, transactions)
    elapsed_ms = 1000 * (int(headers[LAST]["timestamp"], 16) - int(headers[FIRST - 1]["timestamp"], 16))
    return {
        "archive_commit": REVISION, "archived_losing_openings": 0,
        "scope": scope, **details,
        "parent": stamp(headers[FIRST - 1]), "first_block": stamp(headers[FIRST]),
        "last_block": stamp(headers[LAST]), "blocks": LAST - FIRST + 1, "elapsed_ms": elapsed_ms,
        **summary(transactions, LAST - FIRST + 1, elapsed_ms),
        "transactions": transactions, "archive_comparison": differences,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--full-window", action="store_true", help="also search for omitted matches in the full range")
    parser.add_argument("--receipt-url", default=RECEIPT_URL)
    parser.add_argument("--state-url", default=STATE_URL)
    args = parser.parse_args()
    try:
        print(json.dumps(run(chain.DATA, args.receipt_url, args.state_url, args.offline, args.full_window), indent=2))
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Ethereum comparison incomplete: {error}\n")


if __name__ == "__main__":
    main()
