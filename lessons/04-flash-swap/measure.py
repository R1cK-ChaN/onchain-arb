"""Record and replay the two published flash-swap fork comparisons."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import figures
import legacy
import measurements
from fork_reads import ForkReads, HEADER, PROVIDERS


LESSON = Path(__file__).resolve().parent
DATA = LESSON / "data"
CURRENT = 26_527_219
EARLIER = 26_499_359
OUTPUTS = {
    "current": f"forge-{CURRENT}.json.gz",
    "funded": f"forge-{EARLIER}-funded.json.gz",
    "flash": f"forge-{EARLIER}-flash.json.gz",
    "rounded": f"forge-{EARLIER}-rounded.json.gz",
}


def write_file(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(content)
    Path(temporary.name).replace(path)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def run_forge(forge, root, block, url, name):
    # No user RPC aliases, signer configuration, or explorer credentials.
    env = {k: os.environ[k] for k in ("HOME", "PATH", "XDG_DATA_HOME") if k in os.environ}
    env.update(RPC_URL=url, FORK_BLOCK=str(block), NO_COLOR="1", NO_PROXY="127.0.0.1")
    with tempfile.TemporaryDirectory() as build:
        cmd = [
            forge, "test", "--offline", "--root", root, "--out", Path(build) / "out",
            "--cache-path", Path(build) / "cache", "--threads", "1", "--fork-state-by-number",
            "--no-storage-caching", "--fork-retries", "0", "--disable-external-identification",
            "--json", "-vvvv",
        ]
        if name != "current":
            test = {**legacy.TESTS, "rounded": measurements.ROUTES}[name]
            cmd.extend(("--match-test", f"^{test}" + r"\(\)$"))
        run = subprocess.run(cmd, env=env, cwd=root, stdout=subprocess.PIPE)
    if run.returncode:
        # A Forge test failure can still carry structured diagnostics.
        try:
            suites = json.loads(run.stdout)
            reasons = [r.get("reason") for s in suites.values() for r in s["test_results"].values()
                       if r["status"] != "Success"]
        except (ValueError, AttributeError, KeyError, TypeError):
            reasons = ["Forge did not produce a test suite"]
        raise ValueError(f"Forge {name} at {block} failed: {reasons}")
    if not any(suite["test_results"] for suite in json.loads(run.stdout).values()):
        raise ValueError(f"Forge ran no tests for {name} at {block}")
    return run.stdout


def state_record(reads):
    # Bind even zero-valued slots to the complete set of replies used for this fork.
    rows = list(reads.items())
    methods = {method for method, _, _ in rows}
    required = {"eth_getCode", "eth_getBalance", "eth_getTransactionCount", "eth_getStorageAt"}
    if not required <= methods:
        raise ValueError(f"missing fork state for {reads.block}: {sorted(required - methods)}")
    return {"accepted_reads": len(rows), "sha256": digest(encode(rows))}


def reserve_read(reads):
    call = {"to": measurements.MULTICALL, "data": measurements.reserve_calldata()}
    return measurements.decode_reserves(reads.read("eth_call", [call, hex(reads.block)]))


def capture(data, provider):
    projects = legacy.prepare(data)
    forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    results, reserves, blocks = {}, {}, {}
    manifest = {"provider": provider, "forge": subprocess.check_output([forge, "--version"], text=True).strip(),
                "forks": {}, "forge_outputs": {}}
    for block, names in ((CURRENT, ("current",)), (EARLIER, ("funded", "flash", "rounded"))):
        path = data / f"fork-{block}.sqlite3"
        with ForkReads(path, block, provider) as reads:
            reads.read("eth_chainId", [])
            header = reads.read(HEADER, [hex(block), False])
            reserves[block] = reserve_read(reads)
            with reads.endpoint() as url:
                for name in names:
                    print(f"Forge {name} at {block}", file=sys.stderr, flush=True)
                    raw = run_forge(forge, projects.get(name, LESSON), block, url, name)
                    write_file(data / OUTPUTS[name], gzip.compress(raw, mtime=0))
                    results[name] = json.loads(raw)
                    manifest["forge_outputs"][name] = digest(raw)
            manifest["forks"][str(block)] = {"hash": header["hash"], **state_record(reads)}
            blocks[str(block)] = {"hash": header["hash"], "attempts": reads.verify_all()}
    write_file(data / "capture.json", encode(manifest))
    return compare(results, reserves, blocks, provider)


def replay(data):
    manifest = json.loads((data / "capture.json").read_bytes())
    legacy.prepare(data, offline=True)
    reserves, blocks = {}, {}
    for block in (CURRENT, EARLIER):
        with ForkReads(data / f"fork-{block}.sqlite3", block, manifest["provider"], offline=True) as reads:
            attempts = reads.verify_all()
            reads.read("eth_chainId", [])
            header = reads.read(HEADER, [hex(block), False])
            if {"hash": header["hash"], **state_record(reads)} != manifest["forks"][str(block)]:
                raise ValueError(f"the saved fork reads differ at block {block}")
            reserves[block] = reserve_read(reads)
            blocks[str(block)] = {"hash": header["hash"], "attempts": attempts}
    results = {}
    for name, filename in OUTPUTS.items():
        raw = gzip.decompress((data / filename).read_bytes())
        if digest(raw) != manifest["forge_outputs"][name]:
            raise ValueError(f"{filename} differs from the captured Forge output")
        results[name] = json.loads(raw)
    return compare(results, reserves, blocks, manifest["provider"])


def compare(results, reserves, blocks, provider):
    result = measurements.report(results["current"], results["funded"], results["flash"], reserves, results["rounded"])
    result.update(forks=blocks, provider=provider)
    observed = {row["measurement"]: row["rerun"] for row in result["comparisons"] if row["block"] == CURRENT}
    trades = [(label, observed[f"{route} starting balance (WETH wei)"], observed[f"{route} call gas"])
              for label, route in (("Own funds", "funded"), ("Flash swap", "flash"))]
    svg = figures.render(CURRENT, observed["flash gross WETH gain (wei)"], trades).encode()
    reference = (LESSON / "figures/funding-and-gas.svg").read_bytes()
    result["figure"] = {"sha256": digest(svg), "matches_published": svg == reference}
    return encode(result), svg


REPLAY_SCRIPT = """#!/bin/sh
L=lessons/04-flash-swap
D=$L/data
if ! python3 -B "$L/measure.py" --offline > "$D/replayed.json"; then
    echo 'REPLAY DIFFERS: evidence'
    exit 1
fi
if ! python3 -B "$L/figures.py" --offline > "$D/replayed.svg"; then
    echo 'REPLAY DIFFERS: figure'
    exit 1
fi
for ext in json svg; do
    if ! cmp -s "$D/online.$ext" "$D/replayed.$ext"; then
        echo "REPLAY DIFFERS: online.$ext"
        exit 1
    fi
done
echo 'REPLAY OK'
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="check the saved evidence with Python alone")
    parser.add_argument("--provider", choices=PROVIDERS, default="https://eth.drpc.org", help="free public RPC for capture")
    args = parser.parse_args()
    if args.offline:
        result, svg = replay(DATA)
    else:
        DATA.mkdir(exist_ok=True)
        result, svg = capture(DATA, args.provider)
        write_file(DATA / "online.json", result)
        write_file(DATA / "online.svg", svg)
        script = DATA / "replay.sh"
        write_file(script, REPLAY_SCRIPT.encode())
        script.chmod(0o755)
    sys.stdout.buffer.write(result)


if __name__ == "__main__":
    main()
