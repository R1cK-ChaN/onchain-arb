"""Walk the published candidates on the fork, or replay the same tests from saved state."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread

from control_receipt import ROOT, binary, save_entries, upstream_reads

BLOCK = 26_527_920
BLOCK_HASH = "0x384e7681f9de64563eba34bd9a3e738ad5ecd7397bb5f5b3064b19a3045e4d30"
DATA = ROOT / "data"
CANDIDATES = DATA / f"candidates-{BLOCK}.json"
CACHE = DATA / f"walk-{BLOCK}.sqlite3"
REPORT = DATA / f"walk-{BLOCK}.json"
TESTS = ("test_Candidates_ThreePoolCyclesFromTheSearch()", "test_PlainTokens_ThreePoolCycleReturnsExactlyTheFormula()")
FIELDS = {"eth_getBalance": "balance", "eth_getTransactionCount": "nonce", "eth_getCode": "code"}
CHEATCODES = "0x7109709ecfa91a80626ff3989d68f67f5b1dd12d"


def fork_state(db):
    """Turn Forge's pinned reads into the account allocation understood by vm.loadAllocs."""
    header, accounts = None, {}
    for request, result in db.execute("SELECT request, result FROM reads"):
        method, params = json.loads(request)
        value = json.loads(result)
        if method == "eth_getBlockByNumber":
            if params != [hex(BLOCK), False] or int(value["number"], 16) != BLOCK or value["hash"] != BLOCK_HASH:
                raise ValueError("unexpected cached walk header")
            header = value
            continue
        if params[-1] != hex(BLOCK):
            raise ValueError("walk state read at the wrong block")
        account = accounts.setdefault(params[0], {})
        if method == "eth_getStorageAt":
            slot = f"0x{int(params[1], 16):064x}"
            account.setdefault("storage", {})[slot] = value
        else:
            account[FIELDS[method]] = value
    if header is None:
        raise ValueError("missing walk header")
    return header, accounts


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def forge(env, options):
    cmd = [binary("forge"), "test", "--root", ROOT, "--offline", "--threads", "1", "--match-test",
           "^test_(Candidates|PlainTokens)", "-vv", "--json", *options]
    proc = subprocess.run(cmd, env={**os.environ, "CANDIDATES": str(CANDIDATES), **env}, stdout=subprocess.PIPE)
    results = json.loads(proc.stdout)["test/Cycles.t.sol:CyclesTest"]["test_results"]
    for test in TESTS:
        if results[test]["status"] != "Success":
            raise RuntimeError(f"{test}: {results[test]['reason']}")
    proc.check_returncode()
    return {test: {"events": results[test]["logs"], "lines": results[test]["decoded_logs"]} for test in TESTS}


def measure(db):
    with upstream_reads(db, BLOCK, BLOCK_HASH, refresh_origin=True) as proxy:
        url = f"http://127.0.0.1:{proxy.server_port}"
        Thread(target=proxy.serve_forever, daemon=True).start()
        try:
            logs = forge({"RPC_URL": url, "WALK_ALLOCS": ""}, ["--fork-state-by-number", "--no-storage-caching"])
        finally:
            proxy.shutdown()
        print(f"Public HTTP requests: {proxy.public_rpc.network_requests}", file=sys.stderr)
    return logs


def replay(header, accounts):
    options = ["--chain-id", "1", "--block-number", str(BLOCK), "--block-coinbase", header["miner"],
               "--block-prevrandao", header["mixHash"]]
    for option, key in (("--block-gas-limit", "gasLimit"), ("--block-timestamp", "timestamp"),
                        ("--block-base-fee-per-gas", "baseFeePerGas"), ("--block-difficulty", "difficulty")):
        options.extend([option, str(int(header[key], 16))])
    with tempfile.TemporaryDirectory(dir=DATA) as folder:
        allocs = Path(folder) / "allocs.json"
        # Forge installs its own cheatcodes in both execution modes.
        allocs.write_text(json.dumps({"alloc": {a: v for a, v in accounts.items() if a != CHEATCODES}}))
        return forge({"WALK_ALLOCS": str(allocs)}, options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    candidates = json.loads(CANDIDATES.read_text())
    if candidates["block"] != BLOCK:
        raise ValueError("candidate file is from another block")
    location = CACHE.as_uri() + "?mode=ro" if args.offline else CACHE
    with closing(sqlite3.connect(location, uri=args.offline, check_same_thread=False)) as db:
        if not args.offline:
            logs = measure(db)
        header, accounts = fork_state(db)

    # Missing zero-valued slots can otherwise look identical to a complete allocation.
    inputs = digest([header, accounts, candidates])
    if args.offline:
        report = json.loads(REPORT.read_text())
        if (report["block"], report["hash"], report["inputs_sha256"]) != (BLOCK, BLOCK_HASH, inputs):
            raise ValueError("saved fork reads or candidates differ from the measured inputs")
        logs = replay(header, accounts)
        if logs != report["logs"]:
            raise ValueError("offline walk output differs from the measured walks")
    else:
        save_entries(REPORT, {"block": BLOCK, "hash": BLOCK_HASH, "inputs_sha256": inputs, "logs": logs})
    for test, result in logs.items():
        print(test)
        print("\n".join(result["lines"]))


if __name__ == "__main__":
    main()
