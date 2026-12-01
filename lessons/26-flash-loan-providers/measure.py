"""Repeat the four funding trials at their published block, or replay the saved fork."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from fork_evidence import BLOCK, PUBLIC_RPC, PUBLIC_RPCS, Evidence
from pinned_state import read_state
from results import summarize


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FORGE_OUTPUT = f"forge-{BLOCK}.json.gz"
MANIFEST = f"run-{BLOCK}.json"
REPORT = "measurement.json"
CHEATCODES = "0x7109709ecfa91a80626ff3989d68f67f5b1dd12d"


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def save(path, content):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def allocations(reads):
    fields = {"eth_getBalance": "balance", "eth_getTransactionCount": "nonce", "eth_getCode": "code"}
    accounts = {}
    for method, params, value in reads:
        if method not in (*fields, "eth_getStorageAt"):
            continue
        if params[-1] != hex(BLOCK):
            raise ValueError("Account read at a different block")
        address = params[0].lower()
        if address == CHEATCODES:
            continue
        account = accounts.setdefault(address, {})
        if method == "eth_getStorageAt":
            slot = f"0x{int(params[1], 16):064x}"
            account.setdefault("storage", {})[slot] = value
        else:
            account[fields[method]] = value
    if not accounts:
        raise ValueError("Missing the accounts read by Forge")
    return {"alloc": accounts}


def block_options(header):
    options = ["--chain-id", "1", "--block-number", str(BLOCK), "--block-coinbase", header["miner"],
               "--block-prevrandao", header["mixHash"]]
    for option, field in (("--block-gas-limit", "gasLimit"), ("--block-timestamp", "timestamp"),
                          ("--block-base-fee-per-gas", "baseFeePerGas"), ("--block-difficulty", "difficulty")):
        options.extend([option, str(int(header[field], 16))])
    return options


def forge_binary():
    return shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")


def forge_version():
    return subprocess.check_output([forge_binary(), "--version"], text=True).strip()


def run_forge(work, options, *, endpoint="", allocs=""):
    env = {key: os.environ[key] for key in ("HOME", "PATH", "XDG_DATA_HOME") if key in os.environ}
    env.update(RPC_URL=endpoint, FUNDING_ALLOCS=str(allocs), FORK_BLOCK=str(BLOCK), TMPDIR=str(work),
               FOUNDRY_TEST_FAILURES_FILE=str(work / "cache" / "test-failures"))
    command = [forge_binary(), "test", "--offline", "--threads", "1", "--disable-external-identification",
               "--json", "-vvvv", "--out", str(work / "out"),
               "--cache-path", str(work / "cache"), *options]
    process = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE)
    if process.returncode:
        # Keep the original machine-readable failure as well, without replacing a successful run.
        path = DATA / ("failed-replay.json.gz" if allocs else "failed-fork.json.gz")
        save(path, gzip.compress(process.stdout, mtime=0))
        raise RuntimeError(f"Forge exited with status {process.returncode}. See {path}")
    return process.stdout


def capture(evidence, work):
    with evidence.endpoint() as endpoint:
        raw = run_forge(work, ["--fork-state-by-number", "--no-storage-caching", "--fork-retries", "0"],
                        endpoint=endpoint)
    info = {
        "block": BLOCK,
        "provider": evidence.provider,
        "finished_utc": datetime.now(timezone.utc).isoformat(),
        "rpc": evidence.verify(),
        "forge_version": forge_version(),
        "forge_stdout_sha256": hashlib.sha256(raw).hexdigest(),
    }
    save(DATA / FORGE_OUTPUT, gzip.compress(raw, mtime=0))
    save(DATA / MANIFEST, json_bytes(info))
    return raw


def replay(evidence, work, state, manifest):
    raw = gzip.decompress((DATA / FORGE_OUTPUT).read_bytes())
    if (evidence.verify() != manifest["rpc"] or manifest["block"] != BLOCK or manifest["provider"] != evidence.provider
            or hashlib.sha256(raw).hexdigest() != manifest["forge_stdout_sha256"]):
        raise ValueError("Saved fork reads or Forge output differ from the recorded run")
    original = summarize(json.loads(raw), state)
    path = work / "allocs.json"
    path.write_bytes(json_bytes(allocations(evidence.reads())))
    header = evidence.read("eth_getBlockByNumber", [hex(BLOCK), False])
    rerun = run_forge(work, block_options(header), allocs=path)
    actual = summarize(json.loads(rerun), state)
    if actual != original:
        raise ValueError("Execution from the saved accounts differs from the recorded Forge results")
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="execute the tests using only saved state")
    parser.add_argument("--provider", choices=PUBLIC_RPCS, help="public RPC for the online run")
    args = parser.parse_args()
    manifest = json.loads((DATA / MANIFEST).read_bytes()) if args.offline else {}
    provider = args.provider or manifest.get("provider", PUBLIC_RPC)
    with Evidence(DATA, provider, args.offline) as evidence, TemporaryDirectory(dir=DATA) as directory:
        work = Path(directory)
        state = read_state(evidence.read)
        if args.offline:
            report = replay(evidence, work, state, manifest)
        else:
            raw = capture(evidence, work)
            report = summarize(json.loads(raw), state)
            save(DATA / REPORT, json_bytes(report))
    sys.stdout.buffer.write(json_bytes(report))


if __name__ == "__main__":
    main()
