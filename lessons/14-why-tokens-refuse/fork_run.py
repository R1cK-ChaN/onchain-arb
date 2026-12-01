"""Record both Forge tests at one census block, or replay their saved observations."""

import argparse
from contextlib import contextmanager, suppress
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread

from report import parse

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HEADER = "eth_getBlockByNumber"
STATE = {"eth_getBalance": 2, "eth_getTransactionCount": 2, "eth_getCode": 2, "eth_getStorageAt": 3}
TESTS = ("test_CensusSample()", "test_USDCControl()")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def pinned_read(method, params, block, block_hash):
    """Foundry can address state by hash or number. Only this block may leave the proxy."""
    tag = hex(block)
    if len(params) == 2 and type(params[1]) is bool:
        if (method == HEADER and params[0] in (tag, "latest")) or (
                method == "eth_getBlockByHash" and params[0] == block_hash):
            return HEADER, [tag, params[1]]
    if method in STATE and len(params) == STATE[method]:
        identifier = params[-1]
        if isinstance(identifier, dict):
            identifier = identifier.get("blockHash", identifier.get("blockNumber"))
        if identifier in (tag, "latest", block_hash):
            return method, [*params[:-1], tag]
    raise ValueError(f"unsupported fork method or block for {method}")


class ForkReads:
    def __init__(self, rpc, sample):
        self.rpc = rpc
        self.block = sample["block"]
        self.reads = {}
        self.header = self.fetch(HEADER, [hex(self.block), False])
        if (self.header["number"] != hex(self.block)
                or not re.fullmatch(r"0x[0-9a-f]{64}", self.header["hash"])):
            raise ValueError("invalid pinned fork header")
        if "blockHash" in sample and sample["blockHash"] != self.header["hash"]:
            raise ValueError("fork header hash differs from the census blockHash")

    def fetch(self, method, params):
        key = json.dumps([method, params], separators=(",", ":"), sort_keys=True)
        if key not in self.reads:
            result = self.rpc.call(method, params)
            if result is None:
                raise ValueError(f"empty fork response for {method}")
            self.reads[key] = result
        return self.reads[key]

    def for_forge(self, method, params):
        if (method, params) == ("eth_chainId", []):
            result = self.fetch(method, params)
            if result != "0x1":
                raise ValueError("wrong fork chain")
            return result
        if (method, params) == ("eth_blockNumber", []):
            return self.header["number"]
        method, params = pinned_read(method, params, self.block, self.header["hash"])
        result = self.fetch(method, params)
        if method == HEADER and (result["hash"] != self.header["hash"] or result["number"] != hex(self.block)):
            raise ValueError("different fork headers for one block")
        return result

    def manifest(self):
        records = []
        for key, result in sorted(self.reads.items()):
            method, params = json.loads(key)
            records.append({"method": method, "params": params, "result_sha256": digest(result)})
        return records


@contextmanager
def endpoint(reads):
    errors = []
    failed = Event()

    def answer(req):
        envelope = {"jsonrpc": "2.0", "id": req["id"]}
        # Forge probes for node type and a combined account read. It supports
        # ordinary Ethereum RPCs for balance, nonce and bytecode when declined.
        if req["method"] in ("anvil_nodeInfo", "eth_getAccountInfo"):
            return {**envelope, "error": {"code": -32601, "message": "Method not available"}}
        if failed.is_set():
            return {**envelope, "error": {"code": -32000, "message": errors[0]}}
        try:
            return {**envelope, "result": reads.for_forge(req["method"], req.get("params") or [])}
        except Exception as exc:
            errors.append(f"{req['method']}: {exc}")
            failed.set()
            return {**envelope, "error": {"code": -32000, "message": str(exc)}}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = [answer(item) for item in req] if isinstance(req, list) else answer(req)
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            with suppress(ConnectionResetError, BrokenPipeError):
                self.wfile.write(body)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", failed
        finally:
            server.shutdown()
            thread.join()
    if errors:
        raise ValueError("fork read failed: " + errors[0])


def verified_log(raw, sample, header):
    suite = json.loads(raw)["test/Refusals.t.sol:RefusalsTest"]["test_results"]
    if set(suite) != set(TESTS):
        raise ValueError("incomplete Forge test results")
    lines = []
    for test in TESTS:
        result = suite[test]
        if result["status"] != "Success":
            raise ValueError(f"{test} failed: {result['reason']}")
        if result["fork_block_number"] != sample["block"]:
            raise ValueError(f"{test} ran at a different block")
        gas = result["kind"]["Unit"]["gas"]
        if type(gas) is not int or gas < 0:
            raise ValueError(f"invalid gas for {test}")
        lines.append(f"[PASS] {test} (gas: {gas})")
        lines.extend(result["decoded_logs"])
    measured, _, cases = parse(lines)
    expected = [int(header[field], 16) for field in ("number", "timestamp", "baseFeePerGas")]
    if measured != [*expected, len(sample["tokens"]), sample.get("gasUnits")]:
        raise ValueError("Forge header differs from the pinned block or sample")
    if ([case.token for case in cases] != [token.lower() for token in sample["tokens"]]
            or [case.input for case in cases] != list(map(int, sample["inputs"]))
            or [case.predicted for case in cases] != list(map(int, sample["predicted"]))):
        raise ValueError("Forge observations differ from the census input")
    return "\n".join(lines) + "\n"


def prefetch(rpc, previous, sample):
    """Fetch known account reads together. Reuse only request keys across blocks."""
    from prepare import census

    addresses = {census.USDC, census.WETH, census.SUSHISWAP_FACTORY, census.UNISWAP_FACTORY}
    for field in ("tokens", "sushi", "uni"):
        addresses.update(address.lower() for address in sample[field])
    target = hex(sample["block"])
    calls = [(method, [address, target]) for address in sorted(addresses)
             for method in ("eth_getBalance", "eth_getCode", "eth_getTransactionCount")]
    if previous is not None:
        for record in previous["reads"]:
            method, params = record["method"], record["params"]
            if method != "eth_getStorageAt":
                continue
            if len(params) != STATE[method] or params[-1] != hex(previous["block"]):
                raise ValueError("prefetch source contains an unpinned storage request")
            if params[0].lower() in addresses:
                calls.append((method, [params[0].lower(), params[1], target]))
    rpc.prefetch(calls)


def run_forge(command, env, failed):
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE) as process:
        while True:
            try:
                raw, _ = process.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if failed.is_set():
                    process.kill()
                    raw, _ = process.communicate()
                    break
        return process.returncode, raw


def online(directory, sample_path, sample, provider, rpc, previous=None):
    reads = ForkReads(rpc, sample)
    prefetch(rpc, previous, sample)
    forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    command = [forge, "test", "--root", str(ROOT), "--match-contract", "^RefusalsTest$",
               "--offline", "--no-storage-caching", "--fork-state-by-number", "--rpc-timeout", "360",
               "-j", "1", "-vv", "--json"]
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as build, endpoint(reads) as (url, failed):
        status, raw = run_forge(
            command + ["--out", build + "/out", "--cache-path", build + "/cache"],
            {**os.environ, "LESSON14_RPC": url, "LESSON14_SAMPLE": str(sample_path.resolve())},
            failed,
        )
        if status and raw:
            name = f"failed-{provider}-{hashlib.sha256(raw).hexdigest()[:16]}.json.gz"
            (directory / name).write_bytes(gzip.compress(raw, mtime=0))
    if status:
        raise RuntimeError(f"Forge exited with status {status} at block {sample['block']}")
    try:
        log = verified_log(raw, sample, reads.header)
    except (KeyError, TypeError, ValueError):
        name = f"unparsed-{provider}-{hashlib.sha256(raw).hexdigest()[:16]}.json.gz"
        (directory / name).write_bytes(gzip.compress(raw, mtime=0))
        raise
    records = reads.manifest()
    manifest = {"provider": provider, "block": sample["block"], "hash": reads.header["hash"],
                "sample_sha256": digest(sample), "forge_sha256": hashlib.sha256(raw).hexdigest(),
                "reads_sha256": digest(records), "reads": records}
    with TemporaryDirectory(dir=directory) as tmp:
        pending = Path(tmp)
        (pending / "forge.json.gz").write_bytes(gzip.compress(raw, mtime=0))
        (pending / "reads.json").write_text(json.dumps(manifest, indent=1) + "\n")
        for name in ("forge.json.gz", "reads.json"):
            (pending / name).replace(directory / name)
    return log


def offline(directory, sample, provider, rpc):
    reads = ForkReads(rpc, sample)
    manifest = json.loads((directory / "reads.json").read_bytes())
    if (manifest["block"], manifest["provider"], manifest["hash"], manifest["sample_sha256"]) != (
            sample["block"], provider, reads.header["hash"], digest(sample)):
        raise ValueError("saved run differs from the requested sample, block, or provider")
    if manifest["reads_sha256"] != digest(manifest["reads"]):
        raise ValueError("saved fork read list checksum differs")
    for record in manifest["reads"]:
        result = reads.for_forge(record["method"], record["params"])
        if record["result_sha256"] != digest(result):
            raise ValueError(f"changed fork reply for {record['method']} {record['params']}")
    if reads.manifest() != manifest["reads"] or not any(r["method"] == "eth_getStorageAt" for r in manifest["reads"]):
        raise ValueError("invalid saved fork read list")
    with gzip.open(directory / "forge.json.gz", "rb") as stream:
        raw = stream.read()
    if hashlib.sha256(raw).hexdigest() != manifest["forge_sha256"]:
        raise ValueError("changed Forge JSON")
    return verified_log(raw, sample, reads.header)


def main():
    from evidence import Rpc

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--block", type=int, required=True)
    parser.add_argument("--sample", type=Path)
    parser.add_argument("--provider", default="eth.drpc.org")
    parser.add_argument("--prefetch-from", type=int, metavar="HEIGHT",
                        help="batch reads for contracts also measured at this saved block")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    path = args.sample or DATA / str(args.block) / "sample.json"
    sample = json.loads(path.read_bytes())
    if sample["block"] != args.block:
        raise ValueError("census sample is from another block")
    directory = DATA / "fork" / str(args.block)
    rpc = Rpc(DATA, provider=args.provider, offline=args.offline)
    try:
        if args.offline:
            log = offline(directory, sample, args.provider, rpc)
        else:
            previous = None
            if args.prefetch_from is not None:
                previous = json.loads((directory.parent / str(args.prefetch_from) / "reads.json").read_bytes())
                if previous["block"] != args.prefetch_from:
                    raise ValueError("prefetch source is from another block")
            log = online(directory, path, sample, args.provider, rpc, previous)
    finally:
        rpc.close()
    sys.stdout.write(log)


if __name__ == "__main__":
    main()
