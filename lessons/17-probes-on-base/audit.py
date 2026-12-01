#!/usr/bin/env python3
"""Compare the published Base measurements with their original block windows."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import ModuleType

import figures
import probes
import swaps
from chain import Reader
from evidence import write_atomic


TARGET = "0xecd4ccce64c13499895a61cf9f16bcf3280167cd"
QUIET = "0x998b2f003e79c01b88b3cdbfde90cadef53d996b"
POOL_CYCLE = "0xed7578f97078f8a2450d1ea0282ff67ed28560b8390ba68fcea898f3b56463e7"
V4_CYCLE = "0xfe12ab2a4d5f934b780286595505af2c553df7f5cca996002d53f2c07f0d27ad"
SPLIT = "0xed827b4622d486330f6c9cbd1c99362f275c05975cf6a973962d0299f1721229"
WINDOWS = {
    "short": (64_238_508, 64_238_567),
    "long": (64_238_268, 64_238_567),
    "earlier": (64_209_518, 64_209_817),
}
OLD_COMMIT = "3d2a936fc7ebad81809eea9eae1aba9abb195873"
SOURCE_HASH = {
    "probes.py": "c06831fd4e1740bbc58c1cb1580f572afce1af11ee2aa4894cb707a89dbb31b4",
    "swaps.py": "179caa48cbd49ccdef0c59a73198e590e00bc0eb8f119fa37346bcef932a9031",
}


def previous_classifier(data, offline):
    """Load the classifier used before 96661c4 from its two pinned source blobs."""
    folder = data / "classifier-3d2a936"
    sources = {}
    for name, checksum in SOURCE_HASH.items():
        path = folder / name
        if path.exists() or offline:
            source = path.read_bytes()
        else:
            source = subprocess.check_output(
                ["git", "show", f"{OLD_COMMIT}:lessons/17-probes-on-base/{name}"],
                cwd=Path(__file__).resolve().parent,
            )
        if hashlib.sha256(source).hexdigest() != checksum:
            raise ValueError(f"historical classifier digest differs for {name}")
        if not path.exists():
            folder.mkdir(parents=True, exist_ok=True)
            write_atomic(path, source)
        sources[name] = compile(source, str(path), "exec")
    # The old probes module imports its own swaps module by its plain name.
    archived_swaps = ModuleType("swaps")
    archived_probes = ModuleType("archived_probes")
    archived_probes.__file__ = str(folder / "probes.py")
    sys.modules["swaps"] = archived_swaps
    try:
        exec(sources["swaps.py"], archived_swaps.__dict__)
        exec(sources["probes.py"], archived_probes.__dict__)
    finally:
        sys.modules["swaps"] = swaps
    return archived_probes.classify


class Comparison:
    def __init__(self):
        self.rows = []

    def check(self, metric, published, measured):
        self.rows.append({"measurement": metric, "published": published, "measured": measured,
                          "match": measured == published})


def fill_rate(group):
    fills = sum(bool(tx.route) for tx in group)
    return [fills, len(group), probes.percent(fills, len(group))]


def target_stats(group):
    fills, attempts, rate = fill_rate(group)
    silent = [tx for tx in group if tx.silent]
    reverts = sum(tx.status == 0 for tx in group)
    return [attempts, fills, rate, len(silent), reverts, attempts - fills - len(silent) - reverts,
            sum(tx.gas for tx in silent), sum(sum(tx.fees) for tx in silent)]


def transfers(logs):
    return [(swaps.abi_address(log["topics"][1]), swaps.abi_address(log["topics"][2]),
             log["address"].lower(), int(log["data"], 16))
            for log in logs if len(log["topics"]) == 3 and log["topics"][0].lower() == swaps.TRANSFER
            and len(log["data"]) == 66]


def circuit(tx):
    """Follow exactly three token transfers by their endpoints, in payment order."""
    edges = transfers(tx.logs)
    by_sender = {sender: (recipient, token, amount) for sender, recipient, token, amount in edges}
    if len(edges) != 3 or len(by_sender) != 3:
        return []
    ordered = []
    sender = tx.target
    while sender in by_sender:
        recipient, token, amount = by_sender.pop(sender)
        ordered.append((recipient, token, amount))
        sender = recipient
    return ordered if sender == tx.target and not by_sender else []


def venue(address, pools):
    if address == TARGET:
        return "target"
    if address == swaps.V4_MANAGER:
        return "V4 manager"
    pool = pools.get(address)
    if pool is None:
        return address
    return {**dict.fromkeys(swaps.SLIPSTREAM, "Aerodrome Slipstream"),
            swaps.PANCAKE_V3: "PancakeSwap V3", swaps.UNISWAP_V3: "Uniswap V3"}.get(
                pool.factory, pool.factory)


def compact_token(address):
    return address[:6] + "…" + address[-4:]


def compare_earlier(report, rows, groups, pools, old_groups):
    report.check("3d2a936 target fills / attempts / rate", [7, 15, "46.667%"],
                 fill_rate(old_groups.get(TARGET, [])))
    report.check("current target fills / attempts / rate", [7, 15, "46.667%"],
                 fill_rate(groups.get(TARGET, [])))
    by_hash = {tx.tx_hash: tx for tx in rows}
    for tx_hash, block, expected in [
        (POOL_CYCLE, 64_209_538, [
            ["Aerodrome Slipstream", "0x8335…2913", 3_743_476],
            ["PancakeSwap V3", "0xbf92…7cdd", 35_666_306_307_475_833_206],
            ["target", "0x8335…2913", 3_747_904],
        ]),
        (V4_CYCLE, 64_209_720, [
            ["V4 manager", "0x8335…2913", 14_709_533],
            ["Uniswap V3", "0x624e…8831", 42_402_275_914_692_892_096],
            ["target", "0x8335…2913", 14_712_531],
        ]),
    ]:
        tx = by_hash.get(tx_hash)
        report.check(f"{tx_hash} block", block, tx.block if tx else None)
        report.check(f"{tx_hash} target", TARGET, tx.target if tx else None)
        edges = circuit(tx) if tx else []
        report.check(f"{tx_hash} transfers [recipient, token, raw units]", expected,
                     [[venue(recipient, pools), compact_token(token), amount]
                      for recipient, token, amount in edges])
        report.check(f"{tx_hash} verified swaps", 2, sum(swaps.is_verified_swap(log, pools)
                     for log in swaps.swap_logs(tx.logs)) if tx else None)
        report.check(f"{tx_hash} matched cycle", True, bool(tx.route) if tx else None)
        if tx_hash == POOL_CYCLE:
            report.check(f"{tx_hash} position", 6, tx.position if tx else None)
            report.check(f"{tx_hash} residual (starting token units)", 4428,
                         edges[-1][2] - edges[0][2] if edges else None)
    tx = by_hash.get(SPLIT)
    report.check(f"{SPLIT} block", 64_209_593, tx.block if tx else None)
    report.check(f"{SPLIT} target differs from cycle target", True,
                 tx.target != TARGET if tx else None)
    logs = list(swaps.swap_logs(tx.logs)) if tx else []
    report.check(f"{SPLIT} distinct pools", 2, len(swaps.swap_emitters(logs)))
    directions = []
    for log in logs:
        pool = pools.get(log["address"].lower())
        leg = swaps.decode_swap(log, pool) if pool else None
        directions.append([leg.token_in[:6], leg.token_out[:6]] if leg else None)
    report.check(f"{SPLIT} token prefixes in swap order", [["0xe0cd", "0x8335"]] * 2, directions)
    report.check(f"{SPLIT} matched cycle", False,
                 bool(swaps.cycle_route(tx.logs, pools, tx.target)) if tx else None)


def compare_screen(report, window, blocks, rows, groups):
    short = window == "short"
    def check(metric, left, right, measured):
        report.check(metric, left if short else right, measured)

    first, last = blocks[0][0], blocks[-1][0]
    check("block count", 60, 300, len(blocks))
    check("first block UTC", "2026-11-30T11:27:57.200+00:00", "2026-11-30T11:27:09.200+00:00",
          probes.utc(first))
    report.check("last block UTC", "2026-11-30T11:28:09.000+00:00", probes.utc(last))
    gas = sum(int(header["gasUsed"], 16) for header, _ in blocks)
    cycles = sorted(address for address, group in groups.items() if any(tx.route for tx in group))
    cohort = [tx for address in cycles for tx in groups[address]]
    silent = [tx for tx in rows if tx.silent and tx.contract]
    reverts = [tx for tx in rows if tx.status == 0]
    check("transactions", 1224, 6905, len(rows))
    check("block gas used", 222_832_409, 1_120_348_015, gas)
    check("frequent targets", 8, 16, len(groups))
    check("frequent targets with a verified swap", 1, 4,
          sum(any(tx.has_swap for tx in group) for group in groups.values()))
    check("cycle targets", [], [TARGET], cycles)
    check("silent contract calls", 146, 959, len(silent))
    check("reverted transactions", 64, 639, len(reverts))
    for label, subset, left, right in [
        ("silent gas", silent, [5_431_944, "2.438%"], [33_723_375, "3.010%"]),
        ("revert gas", reverts, [3_238_966, "1.454%"], [35_886_810, "3.203%"]),
        ("cycle target gas", cohort, [0, "0.000%"], [530_158, "0.047%"]),
        ("cycle target silent gas", [tx for tx in cohort if tx.silent],
         [0, "0.000%"], [164_968, "0.015%"]),
        ("cycle target revert gas", [tx for tx in cohort if tx.status == 0],
         [0, "0.000%"], [0, "0.000%"]),
    ]:
        used = sum(tx.gas for tx in subset)
        check(label + " / share", left, right, [used, probes.percent(used, gas)])
    check("cycle target fills / attempts / rate", [0, 0, "n/a"], [2, 7, "28.571%"],
          fill_rate(cohort))
    if short:
        report.check("silent calls to long-window cycle target", 2,
                     sum(tx.target == TARGET for tx in silent))
        report.check("long-window cycle target screened", False, TARGET in groups)
        return

    report.check("cycle target [attempts, fills, rate, silent, reverted, other, silent gas, silent wei]",
                 [7, 2, "28.571%", 5, 0, 0, 164_968, 8_553_740_313_785],
                 target_stats(groups.get(TARGET, [])))
    report.check("all reverted / transactions / rate", [639, 6905, "9.254%"],
                 [len(reverts), len(rows), probes.percent(len(reverts), len(rows))])
    report.check("cycle target reverted / attempts", [0, 7],
                 [sum(tx.status == 0 for tx in cohort), len(cohort)])
    fills = [tx for tx in cohort if tx.route]
    report.check("fill blocks", [64_238_553, 64_238_559], sorted(tx.block for tx in fills))
    report.check("transfers linking target, V4 manager and swap pool in each fill", [3, 3], [
        len(circuit(tx)) if {leg[0] for leg in circuit(tx)} ==
        {tx.target, swaps.V4_MANAGER, *swaps.swap_emitters(tx.logs)} else 0 for tx in fills
    ])
    quiet = [tx for tx in rows if tx.target == QUIET]
    report.check(f"{QUIET} [calls, successful, without logs, gas]", [221, 221, 221, 8_625_544],
                 [len(quiet), sum(tx.status for tx in quiet), sum(not tx.logs for tx in quiet),
                  sum(tx.gas for tx in quiet)])
    fees = [int(h["baseFeePerGas"], 16) for h, _ in blocks]
    report.check("base fee min / max (wei per gas)", [5_000_000, 5_015_091], [min(fees), max(fees)])
    times = [int(h["timestampMs"], 16) if h.get("timestampMs") else int(h["timestamp"], 16) * 1000
             for h, _ in blocks]
    intervals = Counter(b - a for a, b in zip(times, times[1:]))
    report.check("adjacent header intervals [milliseconds, count]", [[200, 299]],
                 [[ms, count] for ms, count in sorted(intervals.items())])
    report.check("first-to-last elapsed milliseconds", 59_800, times[-1] - times[0])
    attempts, matched, rate, silent_n, reverted, other, _, _ = target_stats(cohort)
    report.check("figure [first, last, screened, qualified, attempts, fills, rate, silent, reverts, other]",
                 [figures.FIRST_BLOCK, figures.LAST_BLOCK, figures.SCREENED, figures.QUALIFIED,
                  figures.ATTEMPTS, figures.FILLS, figures.FILL_RATE, figures.SILENT,
                  figures.REVERTS, figures.OTHER_LOGGED],
                 [int(first["number"], 16), int(last["number"], 16), len(groups), len(cycles),
                  attempts, matched, rate, silent_n, reverted, other])


def audit(window, reader, offline):
    start, end = WINDOWS[window]
    blocks = list(reader.blocks(start, end))
    rows, groups, pools = probes.classify(reader, blocks, 5)
    reader.check_end_hash(blocks[-1][0])
    report = Comparison()
    report.check("first / last block", [start, end],
                 [int(blocks[0][0]["number"], 16), int(blocks[-1][0]["number"], 16)])
    if window != "earlier":
        compare_screen(report, window, blocks, rows, groups)
    if window != "short":
        old_rows, old_groups, _ = previous_classifier(probes.DATA, offline)(reader, blocks, 5)
        if window == "long":
            report.check("3d2a936 target fills / attempts / rate", [2, 7, "28.571%"],
                         fill_rate(old_groups.get(TARGET, [])))
            differing = [tx.tx_hash for tx, old in zip(rows, old_rows, strict=True)
                         if vars(tx) != vars(old)]
            report.check("transactions with differing classifier outputs", [], differing)
        else:
            # A cited receipt can fall outside the threshold. Verify its pools too.
            extra = set()
            for tx in rows:
                if tx.tx_hash in {POOL_CYCLE, V4_CYCLE, SPLIT}:
                    extra.update(swaps.swap_emitters(tx.logs))
            extra -= pools.keys()
            pools.update(swaps.verified_pools(extra, lambda calls: reader.multicall(calls, blocks[-1][0])))
            compare_earlier(report, rows, groups, pools, old_groups)
    return {"window": [start, end], "first_hash": blocks[0][0]["hash"], "end_hash": blocks[-1][0]["hash"],
            "mismatches": sum(not row["match"] for row in report.rows), "comparisons": report.rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, choices=WINDOWS)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    reader = Reader(os.environ.get("BASE_RPC_URL", probes.DEFAULT_RPC), probes.DATA, args.offline)
    print(json.dumps(audit(args.window, reader, args.offline), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
