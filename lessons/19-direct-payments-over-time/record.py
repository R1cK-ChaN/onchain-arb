#!/usr/bin/env python3
"""Follow Ethereum mainnet and append one fee-recipient measurement per height."""

import argparse
import fcntl
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from measure import measure, measure_pair
from recording import DEFAULT_FILE, validate_row
from rpc_evidence import EvidenceError, RPC_URL, Rpc


def resume(file, *, require_complete=False):
    """Keep every newline-terminated row. A torn final write is retried."""
    file.seek(0)
    first = previous = last_ok = None
    for line_no, raw in enumerate(file, 1):
        if not raw.endswith(b"\n"):
            print(f"retrying incomplete final line {line_no}", file=sys.stderr)
            file.truncate(file.tell() - len(raw))
            break
        try:
            row = json.loads(raw)
            validate_row(row, previous)
            if require_complete and row["status"] == "missing":
                raise ValueError(f"missing block {row['number']} in a required complete window")
        except ValueError as error:
            raise ValueError(f"line {line_no}: {error}") from error
        if row["status"] == "ok":
            last_ok = row
        first = row["number"] if first is None else first
        previous = row
    return first, previous, last_ok


def check_anchor(rpc, row):
    """Stop before extending a recording from a different chain or fork."""
    block = rpc.call("eth_getBlockByNumber", [hex(row["number"]), False])
    if (not block or int(block["number"], 16) != row["number"]
            or block["hash"] != row["hash"]):
        raise ValueError(f"canonical hash differs at recorded block {row['number']}")


def measure_heights(rpc, number, count, *, require_complete=False, offline=False):
    """Use the shared state when possible. Isolate failures by height."""
    if count == 2:
        try:
            return measure_pair(rpc, number)
        except RuntimeError as error:
            print(f"pair {number}/{number + 1}: {error}; trying separately",
                  file=sys.stderr, flush=True)
    rows = []
    for height in range(number, number + count):
        try:
            row = measure(rpc, height)
        except RuntimeError as error:
            print(f"retrying block {height}: {error}", file=sys.stderr, flush=True)
            if not offline:
                time.sleep(3)
            try:
                row = measure(rpc, height)
            except RuntimeError as second:
                if require_complete:
                    raise RuntimeError(f"block {height} missing: {second}") from second
                row = {"number": height, "status": "missing", "error": str(second)}
        rows.append(row)
    return rows


def wait_for_head(rpc, minimum=None, *, offline=False):
    while True:
        try:
            head = int(rpc.call("eth_blockNumber", []), 16) - 3
        except RuntimeError as error:
            if offline:
                raise
            print(f"head unavailable: {error}; retrying in 15s", file=sys.stderr, flush=True)
            time.sleep(15)
            continue
        if minimum is None or head >= minimum:
            return head
        if offline:
            raise ValueError(f"recorded head does not cover block {minimum}")
        time.sleep(10)


def follow(rpc, file, start=None, blocks=500, *, require_complete=False, offline=False):
    first, previous, last_ok = resume(file, require_complete=require_complete)
    if start is not None and first is not None and first != start:
        raise ValueError(f"recording starts at {first}, not {start}")
    if rpc.call("eth_chainId", []) != "0x1":
        raise ValueError("expected Ethereum mainnet")
    if last_ok:
        check_anchor(rpc, last_ok)
    if first is None:
        first = start if start is not None else wait_for_head(rpc)
    number = previous["number"] + 1 if previous else first
    stop = first + blocks
    if require_complete and number > stop:
        raise ValueError("recording already extends beyond the requested range")
    # A journal may predate raw evidence or come from another provider. In
    # historical mode recheck its prefix against this provider's saved reads
    # and fill any gaps in the evidence before appending to the journal.
    recorded_end = number - 1
    if require_complete and previous:
        file.seek(0)
        number, previous, last_ok = first, None, None
    head = first - 1
    while number < stop:
        # Keep pair boundaries tied to the first height, even after a torn write
        # or an extension of a recording that originally ended at an odd length.
        pair_start = number - (number - first) % 2
        count = min(2, stop - pair_start)
        if not require_complete and head < pair_start + count - 1:
            head = wait_for_head(rpc, pair_start + count - 1, offline=offline)
        before_reads = getattr(rpc, "network_requests", None)
        rows = measure_heights(rpc, pair_start, count, require_complete=require_complete,
                               offline=offline)
        if pair_start < number:
            if previous["status"] == "ok" and rows[0] != previous:
                raise ValueError(f"measurement differs at recorded block {pair_start}")
            rows = rows[1:]
        for row in rows:
            validate_row(row, previous)
            if row["status"] == "ok":
                if last_ok and previous["status"] == "missing":
                    check_anchor(rpc, last_ok)
                last_ok = row
            line = json.dumps(row, separators=(",", ":")).encode() + b"\n"
            if number <= recorded_end:
                if file.readline() != line:
                    raise ValueError(f"row differs from raw evidence at block {number}")
            else:
                file.write(line)
                file.flush()
                os.fsync(file.fileno())
            previous = row
            completed = number - first + 1
            if row["status"] == "missing" or completed == 1 or completed % 25 == 0:
                print(f"{number} {row['status']} ({completed}/{blocks})", flush=True)
            number += 1
        if not offline and (before_reads is None or rpc.network_requests > before_reads):
            time.sleep(0.7)
    if last_ok:
        check_anchor(rpc, last_ok)


def record_file(rpc, path, start, blocks, *, require_complete=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as file:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if rpc.offline:
            if start is None:
                raise ValueError("offline replay needs --start-block from the original window")
            # Ignore any existing rows. Publish the replacement only after
            # validating the full raw window, including its last block hash.
            with tempfile.TemporaryFile(dir=path.parent) as replay:
                follow(rpc, replay, start, blocks, require_complete=require_complete, offline=True)
                replay.seek(0)
                file.truncate(0)
                shutil.copyfileobj(replay, file)
                file.flush()
                os.fsync(file.fileno())
        else:
            follow(rpc, file, start, blocks, require_complete=require_complete)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--start-block", type=int, help="first height for a new file (default: head minus 3)")
    parser.add_argument("--blocks", type=int, default=500, help="total heights in the file, including earlier runs")
    parser.add_argument("--rpc-url", default=RPC_URL, help="free public Ethereum endpoint without a key")
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_FILE.parent / "rpc",
                        help="directory for raw RPC replies and request metadata")
    parser.add_argument("--offline", action="store_true",
                        help="rebuild --file from saved RPC replies for --start-block and --blocks")
    parser.add_argument("--require-complete", action="store_true",
                        help="read a historical window directly and stop on a missing block")
    args = parser.parse_args()
    if args.blocks < 1 or (args.start_block is not None and args.start_block < 1):
        parser.error("--blocks and --start-block must be positive")
    if (args.offline or args.require_complete) and args.start_block is None:
        parser.error("--offline and --require-complete each need --start-block")
    try:
        rpc = Rpc(args.evidence_dir, args.rpc_url, offline=args.offline)
        record_file(rpc, args.file, args.start_block, args.blocks,
                    require_complete=args.require_complete)
    except BlockingIOError:
        parser.exit(1, "another recorder is writing this file\n")
    except (EvidenceError, KeyError, OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"recording stopped: {error}\n")


if __name__ == "__main__":
    main()
