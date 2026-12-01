"""Match finalized block timestamps and measure three WETH/USDC price gaps."""

import argparse
import json
import os
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from analysis import report
from evidence import RpcEvidence
from pools import read_pool

DATA = Path(__file__).resolve().parent / "data"
NETWORKS = {
    "ethereum": (1, "https://eth.drpc.org"),
    "base": (8453, "https://mainnet.base.org"),
    "arbitrum": (42161, "https://arb-mainnet.g.alchemy.com/public"),
}
DENIM = 1793901600  # Base mainnet activation, PF-66


class Header(NamedTuple):
    number: int
    ms: int
    hash: str
    parent: str
    base_fee: int


def decode_header(chain, raw):
    seconds = int(raw["timestamp"], 16)
    ms = seconds * 1000
    if chain == "base" and seconds >= DENIM:
        if raw.get("timestampMs") is None:
            raise ValueError("Base block lacks the millisecond timestamp required after Denim")
        ms = int(raw["timestampMs"], 16)
        if ms // 1000 != seconds:
            raise ValueError("Base timestamp fields disagree")
    # An old header used only to bracket the search can predate the base fee.
    return Header(int(raw["number"], 16), ms, raw["hash"], raw["parentHash"],
                  int(raw.get("baseFeePerGas", "0x0"), 16))


def last_block(target_ms, low, high, header):
    """Return adjacent, linked headers with low.ms <= target_ms < high.ms."""
    if not low.ms <= target_ms < high.ms or low.number >= high.number:
        raise ValueError("target outside block search interval")
    attempts = 0
    while high.number - low.number > 1:
        # Interpolation usually finds a neighbor immediately. Bisect periodically
        # so that missed slots or a long stretch of tied timestamps make progress.
        width = high.number - low.number
        offset = width * (target_ms - low.ms) // (high.ms - low.ms)
        if attempts % 8 == 7:
            offset = width // 2
        number = low.number + min(width - 1, max(1, offset))
        probe = header(number)
        if probe.ms <= target_ms:
            low = probe
        else:
            high = probe
        attempts += 1
    if high.parent != low.hash:
        raise ValueError("RPC supplied adjacent headers on different branches")
    return low, high


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(value, f, separators=(",", ":"))
    os.replace(f.name, path)


class Chain:
    def __init__(self, chain, offline, directory=None):
        self.chain = chain
        self.chain_id, url = NETWORKS[chain]
        self.evidence = RpcEvidence(directory if directory is not None else DATA / "rpc", url, offline)

    @lru_cache(maxsize=2048)
    def header(self, number):
        def decode(raw):
            header = decode_header(self.chain, raw)
            if header.number != number:
                raise ValueError("RPC returned a different block height")
            return header

        return self.evidence.call("eth_getBlockByNumber", [hex(number), False], decode=decode)

    def bounds(self, first_ms, last_ms):
        def check_chain(raw):
            if int(raw, 16) != self.chain_id:
                raise ValueError("wrong network")

        def check_finalized(raw):
            upper = decode_header(self.chain, raw)
            if upper.ms <= last_ms:
                raise ValueError(f"{self.chain}: choose an end before the finalized head")
            return upper

        self.evidence.call("eth_chainId", [], decode=check_chain)
        upper = self.evidence.call("eth_getBlockByNumber", ["finalized", False],
                                   scope=str(last_ms), decode=check_finalized)
        distance = 1024
        while True:
            lower = self.header(max(0, upper.number - distance))
            if lower.ms <= first_ms:
                return lower, upper
            if lower.number == 0:
                raise ValueError("window predates chain genesis")
            distance *= 2

    def call(self, request, block_hash, decode):
        ref = {"blockHash": block_hash, "requireCanonical": True}
        return self.evidence.call("eth_call", [request, ref], decode=decode)

    def collect(self, samples):
        low, upper = self.bounds(samples[0]["target"] * 1000, samples[-1]["target"] * 1000)
        for sample in samples:
            low, following = last_block(sample["target"] * 1000, low, upper, self.header)
            block_time = low.ms // 1000
            snapshot, gas_wei = read_pool(self.chain, low.hash, self.call, block_time, low.base_fee)
            snapshot.update(block=low.number, block_hash=low.hash, timestamp_ms=low.ms,
                            next_timestamp_ms=following.ms, next_hash=following.hash,
                            base_fee_wei=low.base_fee, gas_wei=gas_wei)
            sample["chains"][self.chain] = snapshot


def timing(samples):
    lines = ["Chain | First block | Last block | Largest lag to target (ms) | "
             "First balance (whole WETH / USDC, rounded down)"]
    for chain in NETWORKS:
        states = [s["chains"][chain] for s in samples]
        lag = max(s["target"] * 1000 - p["timestamp_ms"] for s, p in zip(samples, states))
        first = states[0]
        balances = f"{first['weth_balance'] // 10**18:,} / {first['usdc_balance'] // 10**6:,}"
        lines.append(f"{chain} | {first['block']} | {states[-1]['block']} | {lag} | {balances}")
    spreads = []
    for s in samples:
        times = [state["timestamp_ms"] for state in s["chains"].values()]
        spreads.append(max(times) - min(times))
    lines.append(f"Largest spread between block timestamps at one target: {max(spreads)} ms")
    return "\n".join(lines)


def utc_second(value):
    # Python versions differ in which fractions fromisoformat accepts or truncates.
    if re.search(r"[.,]0*[1-9]", value):
        raise ValueError("use whole seconds for both the clock time and its UTC offset")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("include a UTC offset")
    return int(stamp.timestamp())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=utc_second, default="2026-11-30T11:15:00Z")
    parser.add_argument("--end", type=utc_second, default="2026-11-30T12:15:00Z")
    parser.add_argument("--step", type=int, default=120, help="seconds between targets")
    parser.add_argument("--offline", action="store_true", help="read only the local RPC cache")
    parser.add_argument("--samples-out", type=Path, help="write the rebuilt samples to this file")
    args = parser.parse_args()
    if args.step <= 0 or args.end < args.start or (args.end - args.start) % args.step:
        parser.error("the step must divide the inclusive window into equal intervals")
    targets = range(args.start, args.end + 1, args.step)

    def collect(name):
        chain_rows = [{"target": target, "chains": {}} for target in targets]
        Chain(name, args.offline).collect(chain_rows)
        return [row["chains"][name] for row in chain_rows]

    # Each provider serves one request at a time. Merge in a stable order.
    samples = [{"target": target, "chains": {}} for target in targets]
    with ThreadPoolExecutor(max_workers=len(NETWORKS)) as executor:
        for name, states in zip(NETWORKS, executor.map(collect, NETWORKS)):
            for row, state in zip(samples, states):
                row["chains"][name] = state
    path = args.samples_out or DATA / f"samples-{args.start}-{args.end}-{args.step}.json"
    save(path, samples)
    print(timing(samples))
    print(report(samples, args.step))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
