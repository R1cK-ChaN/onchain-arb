"""Match finalized block timestamps and measure three WETH/USDC price gaps."""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from analysis import report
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


def retry_after_seconds(header):
    if header.isdecimal():
        return int(header)
    try:
        retry_at = parsedate_to_datetime(header)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return retry_at.timestamp() - time.time()
    except (ValueError, TypeError, OverflowError):
        return 0


class Chain:
    def __init__(self, chain, offline):
        self.chain = chain
        self.chain_id, self.url = NETWORKS[chain]
        self.directory = DATA / chain
        self.offline = offline

    def rpc(self, method, params):
        if self.offline:
            raise RuntimeError(f"{self.chain}: missing cached data for {method} in offline mode")
        request_id = 1
        body = json.dumps(dict(jsonrpc="2.0", id=request_id, method=method, params=params)).encode()
        req = urllib.request.Request(self.url, body, {"Content-Type": "application/json",
                                                    "User-Agent": "onchain-arb-lesson31/1"})
        for attempt in range(6):
            time.sleep(0.15)
            delay = 2 ** (attempt + 1)
            try:
                with urllib.request.urlopen(req, timeout=25) as response:
                    reply = json.load(response)
                reply_id = reply.get("id")
                if type(reply_id) is not int or reply_id != request_id:
                    raise ValueError(f"{self.chain}: {method} response ID differs from request")
                if "error" not in reply:
                    if reply["result"] is None:
                        raise ValueError(f"{self.chain}: {method} returned no data")
                    return reply["result"]
                error = reply["error"]
                message = str(error).lower()
                limited = error.get("code") in (429, -32005) or any(
                    term in message for term in ("rate limit", "too many requests")
                )
                if not limited:
                    raise ValueError(f"{self.chain}: {method}: {error}")
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 502, 503, 504):
                    raise RuntimeError(f"{self.chain}: {method} returned HTTP {exc.code}") from exc
                retry_after = exc.headers.get("Retry-After", "")
                delay = max(delay, retry_after_seconds(retry_after))
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == 5:
                    raise
            if attempt < 5:
                print(f"{self.chain}: retrying {method} in {delay}s", file=sys.stderr)
                time.sleep(delay)
        raise RuntimeError(f"{self.chain}: {method} unavailable after backoff")

    @lru_cache(maxsize=2048)
    def header(self, number):
        path = self.directory / "headers" / f"{number}.json"
        if path.exists():
            return Header(*json.loads(path.read_text()))
        result = self.rpc("eth_getBlockByNumber", [hex(number), False])
        header = decode_header(self.chain, result)
        if header.number != number:
            raise ValueError("RPC returned a different block height")
        save(path, header)
        return header

    def bounds(self, first_ms, last_ms):
        path = self.directory / "anchors" / f"{last_ms}.json"
        if path.exists():
            upper = Header(*json.loads(path.read_text()))
        else:
            if int(self.rpc("eth_chainId", []), 16) != self.chain_id:
                raise ValueError("wrong network")
            raw = self.rpc("eth_getBlockByNumber", ["finalized", False])
            upper = decode_header(self.chain, raw)
            if upper.ms <= last_ms:
                raise ValueError(f"{self.chain}: choose an end before the finalized head")
            save(path, upper)
        distance = 1024
        while True:
            lower = self.header(max(0, upper.number - distance))
            if lower.ms <= first_ms:
                return lower, upper
            if lower.number == 0:
                raise ValueError("window predates chain genesis")
            distance *= 2

    def call(self, request, block_hash, decode):
        digest = hashlib.sha256((request["to"] + request["data"]).encode()).hexdigest()
        path = self.directory / "calls" / f"{block_hash}-{digest}.json"
        if path.exists():
            try:
                return decode(json.loads(path.read_text()))
            except ValueError:
                if self.offline:
                    raise
        ref = {"blockHash": block_hash, "requireCanonical": True}
        reply = self.rpc("eth_call", [request, ref])
        result = decode(reply)
        save(path, reply)
        return result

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
    args = parser.parse_args()
    if args.step <= 0 or args.end < args.start or (args.end - args.start) % args.step:
        parser.error("the step must divide the inclusive window into equal intervals")
    samples = [{"target": t, "chains": {}} for t in range(args.start, args.end + 1, args.step)]
    for chain in NETWORKS:
        Chain(chain, args.offline).collect(samples)
    path = DATA / f"samples-{args.start}-{args.end}-{args.step}.json"
    save(path, samples)
    print(timing(samples))
    print(report(samples, args.step))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
