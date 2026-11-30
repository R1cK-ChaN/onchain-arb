#!/usr/bin/env python3
"""Follow Ethereum mainnet and append one fee-recipient measurement per height."""

import argparse
import fcntl
import gzip
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from measure import measure, measure_pair
from recording import DEFAULT_FILE, validate_row

RPC_URL = "https://ethereum-rpc.publicnode.com"


class Rpc:
    def call(self, method, params):
        return self.batch([(method, params)])[0]

    def batch(self, calls):
        body = [
            {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
            for i, (method, params) in enumerate(calls)
        ]
        single = len(body) == 1
        request = urllib.request.Request(
            RPC_URL, data=json.dumps(body[0] if single else body).encode(),
            headers={"Content-Type": "application/json", "Accept-Encoding": "gzip",
                     "User-Agent": "onchain-arb-lesson-19"},
        )
        for attempt in range(4):
            delay = 2 ** (attempt + 1)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    payload = response.read()
                    if response.headers.get("Content-Encoding") == "gzip":
                        payload = gzip.decompress(payload)
                    reply = json.loads(payload)
                replies = [reply] if single else reply
                if not isinstance(replies, list) or len(replies) != len(calls):
                    raise ValueError("incomplete RPC batch")
                by_id = {item["id"]: item for item in replies}
                results = []
                for i, (method, _) in enumerate(calls):
                    item = by_id[i]
                    if "error" in item:
                        error = item["error"]
                        message = str(error).lower()
                        if error.get("code") in (429, -32005) or "rate limit" in message:
                            raise OSError(f"{method}: {error}")
                        raise RuntimeError(f"{method}: {error}")
                    results.append(item["result"])
                return results
            except urllib.error.HTTPError as exc:
                if exc.code not in (408, 429) and exc.code < 500:
                    raise RuntimeError(f"HTTP {exc.code}") from None
                retry_after = exc.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    delay = max(delay, int(retry_after))
                elif retry_after:
                    try:
                        until = parsedate_to_datetime(retry_after)
                        if until.tzinfo is None:
                            until = until.replace(tzinfo=timezone.utc)
                        delay = max(delay, until.timestamp() - time.time())
                    except (ValueError, TypeError, OverflowError):
                        pass
                reason = f"HTTP {exc.code}"
            except (OSError, http.client.HTTPException, EOFError,
                    ValueError, KeyError, TypeError) as exc:
                reason = str(exc)
            if attempt < 3:
                print(f"RPC: {reason}; retrying in {delay}s", file=sys.stderr, flush=True)
                time.sleep(delay)
        raise RuntimeError(f"RPC unavailable after four attempts: {reason}")


def resume(file):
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
    if not block or block["hash"] != row["hash"]:
        raise ValueError(f"canonical hash differs at recorded block {row['number']}")


def measure_heights(rpc, number, count):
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
            time.sleep(3)
            try:
                row = measure(rpc, height)
            except RuntimeError as second:
                row = {"number": height, "status": "missing", "error": str(second)}
        rows.append(row)
    return rows


def follow(rpc, file, start=None, blocks=500):
    first, previous, last_ok = resume(file)
    if start is not None and first is not None and first != start:
        raise ValueError(f"recording starts at {first}, not {start}")
    if rpc.call("eth_chainId", []) != "0x1":
        raise ValueError("expected Ethereum mainnet")
    if last_ok:
        check_anchor(rpc, last_ok)
    number = previous["number"] + 1 if previous else start
    while first is None or number < first + blocks:
        # Stay close enough to the head to read both balances on a pruned node.
        try:
            head = int(rpc.call("eth_blockNumber", []), 16) - 3
        except RuntimeError as error:
            print(f"head unavailable: {error}; retrying in 15s", file=sys.stderr, flush=True)
            time.sleep(15)
            continue
        if number is None:
            number = head
        if first is None:
            first = number
        stop = first + blocks
        count = min(2, stop - number)
        if number + count - 1 > head:
            time.sleep(10)
            continue
        for row in measure_heights(rpc, number, count):
            validate_row(row, previous)
            if row["status"] == "ok":
                if last_ok and previous["status"] == "missing":
                    check_anchor(rpc, last_ok)
                last_ok = row
            file.write(json.dumps(row, separators=(",", ":")).encode() + b"\n")
            file.flush()
            os.fsync(file.fileno())
            previous = row
            completed = number - first + 1
            if row["status"] == "missing" or completed == 1 or completed % 25 == 0:
                print(f"{number} {row['status']} ({completed}/{blocks})", flush=True)
            number += 1
        time.sleep(0.7)
    if last_ok:
        check_anchor(rpc, last_ok)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    parser.add_argument("--start-block", type=int, help="first height for a new file (default: head minus 3)")
    parser.add_argument("--blocks", type=int, default=500, help="total heights in the file, including earlier runs")
    args = parser.parse_args()
    if args.blocks < 1 or (args.start_block is not None and args.start_block < 1):
        parser.error("--blocks and --start-block must be positive")
    args.file.parent.mkdir(parents=True, exist_ok=True)
    with args.file.open("a+b") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.exit(1, "another recorder is writing this file\n")
        try:
            follow(Rpc(), file, args.start_block, args.blocks)
        except (KeyError, OSError, ValueError, RuntimeError) as error:
            parser.exit(1, f"recording stopped: {error}\n")


if __name__ == "__main__":
    main()
