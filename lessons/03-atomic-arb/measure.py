"""Record both published forks or rebuild their comparisons with Python alone."""

import argparse
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory

from figures import round_trip_outcomes
from fork_cache import ForkCache, PUBLIC_ENDPOINTS
import results

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BLOCKS = (results.MAIN_BLOCK, results.ORIGINAL_BLOCK)
DEFAULT_PROVIDER = "https://rpc.mevblocker.io/archive"


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def save(path, body):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(body)
    Path(temporary.name).replace(path)


def reserves(cache):
    call = {"to": results.MULTICALL, "data": results.reserve_calldata()}
    return cache.read("eth_call", [call, hex(cache.block)])


def report_block(audit, raw_forge, raw_reserves):
    rows = results.compare(audit["block"], json.loads(raw_forge), raw_reserves)
    return {"block": audit["block"], "hash": audit["block_hash"], "provider": audit["provider"],
            "http_attempts": audit["http_attempts"], "rpc_requests": audit["rpc_requests"], "measurements": rows}


def capture(directory, block, provider):
    forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    version = subprocess.check_output([forge, "--version"], text=True).splitlines()[0]
    started = datetime.now(timezone.utc).isoformat()
    flags = ["test", "--offline", "--no-storage-caching", "--disable-external-identification",
             "--match-contract", "^TwoPoolArbTest$", "-j1", "-vvvv", "--json"]
    print(f"Recording fork {block} from {provider}", file=sys.stderr, flush=True)
    with ForkCache(directory, block, provider) as cache:
        cache.header()
        raw_reserves = reserves(cache)
        results.decode_reserves(raw_reserves)
        with cache.endpoint() as url, TemporaryDirectory() as tmp:
            # Forge runs all calls inside its own EVM. The proxy forwards only pinned reads.
            env = {name: os.environ[name] for name in ("HOME", "PATH", "XDG_DATA_HOME") if name in os.environ}
            env.update(RPC_URL=url, FORK_BLOCK=str(block), FOUNDRY_OUT=tmp + "/out", FOUNDRY_CACHE_PATH=tmp + "/cache")
            process = subprocess.run([forge, *flags], cwd=ROOT, env=env, stdout=subprocess.PIPE)
        if process.returncode:
            failed = directory / f"failed-forge-{block}.json.gz"
            save(failed, gzip.compress(process.stdout, mtime=0))
            raise RuntimeError(f"Forge returned {process.returncode}. Its output is in {failed}")
        raw = process.stdout
        audit = cache.audit()

    save(directory / f"forge-{block}.json.gz", gzip.compress(raw, mtime=0))
    manifest = {"started_utc": started, "forge": version, "arguments": flags, "fork_block": block,
                "forge_json_sha256": sha256(raw).hexdigest(), "rpc": audit}
    save(directory / f"run-{block}.json", json_bytes(manifest))
    return report_block(audit, raw, raw_reserves)


def read_block(directory, block):
    manifest = json.loads((directory / f"run-{block}.json").read_bytes())
    if manifest["fork_block"] != block:
        raise ValueError(f"Wrong fork in the run record for {block}")
    raw = gzip.decompress((directory / f"forge-{block}.json.gz").read_bytes())
    if sha256(raw).hexdigest() != manifest["forge_json_sha256"]:
        raise ValueError(f"Forge output differs from the recorded run for {block}")
    with ForkCache(directory, block, manifest["rpc"]["provider"], offline=True) as cache:
        audit = cache.audit()
        if audit != manifest["rpc"] or cache.header()["hash"] != audit["block_hash"]:
            raise ValueError(f"RPC evidence differs from the recorded run for {block}")
        return report_block(audit, raw, reserves(cache))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="replay only the saved replies and test output")
    parser.add_argument("--provider", choices=sorted(PUBLIC_ENDPOINTS), help="public archive to use for capture")
    args = parser.parse_args()
    if args.offline and args.provider:
        parser.error("offline replay uses the provider in each run record")
    if args.offline:
        report = [read_block(DATA, block) for block in BLOCKS]
    else:
        report = [capture(DATA, block, args.provider or DEFAULT_PROVIDER) for block in BLOCKS]
    output = json_bytes(report)
    if not args.offline:
        save(DATA / "online.json", output)
        scenarios = results.figure_scenarios(report[0]["measurements"])
        save(DATA / "online.svg", round_trip_outcomes(scenarios).encode())
        shutil.copy2(ROOT / "replay.sh", DATA / "replay.sh")
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
