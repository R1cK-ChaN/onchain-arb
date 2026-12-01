#!/usr/bin/env python3
"""Rebuild the four published candidate lists from pinned Multicall3 reads."""

import argparse
import hashlib
import json
import subprocess
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import ModuleType


LESSON = Path(__file__).resolve().parent
SOURCE_FILE = "lessons/09-long-tail-census/census.py"
SINGLE_INPUT = "c722f1ecffa87c63aad63abc20a23c3a64aef6b2"
OUTPUT_STEPS = "2a3802d24f77370b6da34c3ef213b8a52e69994a"
SHA256 = {
    SINGLE_INPUT: "8af4fc632c708228ce51ebfb27aa23f137d67fce49fe1d4b323c1c144e0b1bad",
    OUTPUT_STEPS: "a130ea3f12c7b83b5fdeb256b6bf60abc40b34a2935d74debc7c50e11216fdd5",
}
SAMPLES = {
    "26527251": (26527251, OUTPUT_STEPS),
    "26499575": (26499575, SINGLE_INPUT),
    "26503367-old": (26503367, SINGLE_INPUT),
    "26503367-new": (26503367, OUTPUT_STEPS),
}


def save(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(body)
    Path(tmp.name).replace(path)


def source_module(data, revision, offline):
    path = data / "census" / "sources" / (revision + ".py")
    if offline or path.exists():
        source = path.read_bytes()
    else:
        source = subprocess.check_output(
            ["git", "show", f"{revision}:{SOURCE_FILE}"], cwd=LESSON
        )
    if hashlib.sha256(source).hexdigest() != SHA256[revision]:
        raise ValueError(f"census source digest differs for {revision}")
    if not offline and not path.exists():
        save(path, source)
    module = ModuleType("published_census")
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


class PoolReads:
    """Use the published batch size and ABI, and require a complete census."""

    def __init__(self, source, rpc, block):
        self.source = source
        self.rpc = rpc
        self.block = block

    def eth_calls(self, calls, block):
        if block != self.block:
            raise ValueError("census read changed block")
        results = []
        size = self.source.CALLS_PER_REQUEST
        for start in range(0, len(calls), size):
            chunk = calls[start : start + size]
            calldata = self.source.encode_aggregate3(chunk)
            before = self.rpc.http_count
            reply = self.rpc.call(
                "eth_call", [{"to": self.source.MULTICALL3, "data": calldata}, hex(block)]
            )
            decoded = self.source.decode_aggregate3(reply)
            if len(decoded) != len(chunk):
                raise ValueError(f"incomplete Multicall3 reply at block {block}")
            for (target, data), result in zip(chunk, decoded):
                words = 3 if data == self.source.GET_RESERVES else 1
                if result is None or len(result) != 2 + words * 64:
                    raise ValueError(f"incomplete {data[:10]} read on {target} at block {block}")
            results.extend(decoded)
            if self.rpc.http_count != before:
                time.sleep(self.source.PAUSE)
        return results


def rebuild(source, rpc, block):
    header = rpc.header()
    if int(header["number"], 16) != block:
        raise ValueError("census header changed block")
    timestamp = int(header["timestamp"], 16)
    gas = int(header["baseFeePerGas"], 16) * source.ROUND_TRIP_GAS
    counts, pairs = source.census(PoolReads(source, rpc, block), block)
    rows = []
    for pair in pairs:
        row = source.measure_pair(pair["sushi_reserves"], pair["uni_reserves"], timestamp, gas)
        if row is not None:
            row["token"] = pair["token"]
            rows.append(row)
    selected = source.candidates(rows, block)
    summary = {
        "block": block,
        "hash": header["hash"],
        "counts": counts,
        "gas_allowance_wei": gas,
        "candidates": len(selected["tokens"]),
        "quoted_gain_wei": sum(map(int, selected["predicted"])),
    }
    return selected, summary


def run(data, sample, provider, offline):
    from rpc_evidence import Evidence

    block, revision = SAMPLES[sample]
    source = source_module(data, revision, offline)
    with Evidence(data, block, provider=provider, offline=offline) as rpc:
        selected, summary = rebuild(source, rpc, block)
    output = data / ("census-replay" if offline else "census") / sample
    summary["census_revision"] = revision
    save(output / "candidates.json", json.dumps(selected, indent=1).encode())
    save(output / "summary.json", (json.dumps(summary, indent=2) + "\n").encode())
    return summary


def main():
    from rpc_evidence import PUBLIC_RPC

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", choices=SAMPLES, help="default: all four lists")
    parser.add_argument("--provider", default=PUBLIC_RPC)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    for sample in ([args.sample] if args.sample else SAMPLES):
        summary = run(LESSON / "data", sample, args.provider, args.offline)
        print(sample, json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
