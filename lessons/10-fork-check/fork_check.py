"""Execute the published inputs on a pinned fork or reconstruct that EVM from raw reads."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from census_evidence import LESSON, SAMPLES, save

DATA = LESSON / "data"
FIELDS = {"eth_getBalance": "balance", "eth_getCode": "code", "eth_getTransactionCount": "nonce"}
CHEATCODES = "0x7109709ecfa91a80626ff3989d68f67f5b1dd12d"


def read_json(path):
    return json.loads(path.read_bytes())


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def allocation(reads):
    accounts = {}
    for method, params, result in reads:
        address = params[0].lower()
        if address == CHEATCODES:
            continue  # Forge supplies its cheatcode account in both modes.
        account = accounts.setdefault(address, {})
        if method == "eth_getStorageAt":
            key = f"0x{int(params[1], 16):064x}"
            account.setdefault("storage", {})[key] = result
        else:
            account[FIELDS[method]] = result
    if not accounts:
        raise ValueError("No fork state was recorded")
    return {"alloc": accounts}


def block_options(header):
    flags = ["--chain-id", "1", "--block-coinbase", header["miner"], "--block-prevrandao", header["mixHash"]]
    for flag, key in (("--block-number", "number"), ("--block-timestamp", "timestamp"),
                      ("--block-base-fee-per-gas", "baseFeePerGas"), ("--block-gas-limit", "gasLimit"),
                      ("--block-difficulty", "difficulty")):
        flags.extend([flag, str(int(header[key], 16))])
    return flags


def forge(candidates, location, scratch, *, header=None, allocs=None, rpc_url=None):
    exe = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    env = {key: os.environ[key] for key in ("HOME", "PATH", "LANG", "XDG_DATA_HOME") if key in os.environ}
    env.update({
        "CANDIDATES": str(candidates),
        "CHECK_PUBLISHED": "true" if candidates.parent.name == "26527251" else "false",
        "TMPDIR": str(scratch),
        "FOUNDRY_CACHE_DIR": str(scratch / "foundry"),
        "XDG_CACHE_HOME": str(scratch / "cache"),
    })
    cmd = [exe, "test", "--offline", "--root", str(LESSON), "--match-contract", "^LongTailTest$",
           "--threads", "1", "--no-storage-caching", "--out", str(scratch / "out"),
           "--cache-path", str(scratch / "compiler"), "-vv", "--json"]
    if allocs is not None:
        env["FORK_CHECK_ALLOCS"] = str(allocs)
        cmd += block_options(header)
    else:
        env["RPC_URL"] = rpc_url
        # The recorder waits out upstream 429s before answering the loopback request.
        cmd += ["--fork-state-by-number", "--compute-units-per-second", "160",
                "--rpc-timeout", "600", "--fork-retries", "4", "--fork-retry-backoff", "3000"]
    run = subprocess.run(cmd, cwd=LESSON, env=env, stdout=subprocess.PIPE)
    if run.returncode:
        with tempfile.NamedTemporaryFile(prefix="forge-failed-", suffix=".json", dir=location.parent,
                                         delete=False) as failed:
            failed.write(run.stdout)
            failure = Path(failed.name)
        raise RuntimeError(f"Forge exited {run.returncode}. Output: {failure}")
    save(location, run.stdout)
    return json.loads(run.stdout)


def test_evidence(output):
    tests = output["test/LongTail.t.sol:LongTailTest"]["test_results"]
    return {name: (test["status"], test["kind"], test["logs"], test["decoded_logs"])
            for name, test in tests.items()}


def measure(data, sample, provider, offline):
    from fork_results import parse_forge
    from rpc_evidence import Evidence

    block, _ = SAMPLES[sample]
    names = data / ("census-replay" if offline else "census") / sample
    candidate_path = names / "candidates.json"
    candidates = read_json(candidate_path)
    summary = read_json(names / "summary.json")
    online = data / "fork" / sample
    folder = data / ("fork-replay" if offline else "fork") / sample
    folder.mkdir(parents=True, exist_ok=True)
    with Evidence(data, block, provider=provider, offline=offline) as rpc, tempfile.TemporaryDirectory(dir=data) as tmp:
        header = rpc.header()
        if candidates["block"] != block or summary["hash"] != header["hash"] or int(header["number"], 16) != block:
            raise ValueError(f"{sample}: census and fork block differ")
        scratch = Path(tmp)
        if offline:
            recorded = read_json(online / "inputs.json")
            if recorded["provider"] != provider:
                raise ValueError(f"{sample}: wrong fork provider")
            last_read = recorded["last_attempt_id"]
        else:
            with rpc.endpoint() as url:
                output = forge(candidate_path, folder / "forge.json", scratch, rpc_url=url)
            last_read = rpc.last_attempt_id()
        allocs = json_bytes(allocation(rpc.state_reads(through=last_read)))
        inputs = {"block": block, "hash": header["hash"], "last_attempt_id": last_read, "provider": provider,
                  "allocation_sha256": hashlib.sha256(allocs).hexdigest(),
                  "candidates_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest()}
        if offline:
            if inputs != recorded:
                raise ValueError(f"{sample}: saved fork inputs differ")
            alloc_path = scratch / "allocs.json"
            alloc_path.write_bytes(allocs)
            # Only the local EVM runs. It receives no RPC URL.
            output = forge(candidate_path, scratch / "forge.json", scratch, header=header, allocs=alloc_path)
            original = read_json(online / "forge.json")
            if test_evidence(output) != test_evidence(original):
                raise ValueError(f"{sample}: replayed Forge gas, status or events differ")
            if parse_forge(original, candidates) != parse_forge(output, candidates):
                raise ValueError(f"{sample}: replayed test results differ")
        else:
            save(online / "inputs.json", json_bytes(inputs))
    report = parse_forge(output, candidates)
    save(folder / "results.json", json_bytes(report))
    return report


def main():
    from fork_results import compare_published
    from rpc_evidence import Evidence, PUBLIC_RPC

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", choices=SAMPLES, help="run one candidate list")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--provider", default=PUBLIC_RPC)
    parser.add_argument("--compare-only", action="store_true", help="compare all four saved runs without running Forge")
    args = parser.parse_args()
    if args.sample and args.compare_only:
        parser.error("--compare-only requires all samples")
    folder = DATA / ("fork-replay" if args.offline else "fork")
    census = DATA / ("census-replay" if args.offline else "census")
    runs, allowances = {}, {}
    for sample in ([args.sample] if args.sample else SAMPLES):
        if args.compare_only:
            runs[sample] = read_json(folder / sample / "results.json")
        else:
            runs[sample] = measure(DATA, sample, args.provider, args.offline)
        allowances[sample] = read_json(census / sample / "summary.json")["gas_allowance_wei"]
    comparison = compare_published(runs, allowances)
    if args.sample is None:
        inventory = {}
        for block in sorted({block for block, _ in SAMPLES.values()}):
            with Evidence(DATA, block, provider=args.provider, offline=True) as rpc:
                inventory[str(block)] = rpc.request_inventory()
        save(folder / "requests.json", json_bytes(inventory))
    sys.stdout.buffer.write(json_bytes(comparison))


if __name__ == "__main__":
    main()
