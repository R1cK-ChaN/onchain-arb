"""Capture the six Forge tests at block 19000000, or replay their saved evidence."""

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from chain_state import USDC, WETH
from rpc_evidence import RpcEvidence

ROOT = Path(__file__).resolve().parent
BLOCK = 19_000_000
BLOCK_HASH = "0xcf384012b91b081230cdf17a3f7dd370d8e67056058af6b272b3d54aa2714fac"
DATA = ROOT / "data" / f"fork-{BLOCK}"
DEFAULT_URL = "https://eth.drpc.org"
STATE_READS = {"eth_getBalance": 2, "eth_getCode": 2, "eth_getTransactionCount": 2, "eth_getStorageAt": 3}
GAS_TESTS = {
    "test_V2ThenV3": "USDC returned (six decimals)",
    "test_V3ThenV2": "USDC returned (six decimals)",
    "test_V3Hop": "WETH received (wei)",
    "test_V3HopCrossing": "WETH received (wei)",
}
DUST_TESTS = {"test_OneMicroV2ThenV3ReturnsZero", "test_OneMicroV3ThenV2RevertsAndRestoresUsdc"}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def answer(call, archive):
    """Only the chain ID and reads of the published state can reach the provider."""
    method, params = call["method"], call.get("params", [])
    if method == "eth_blockNumber" and not params:
        result = hex(BLOCK)
    elif method == "eth_chainId" and not params:
        result = archive.call(method, [])
        if int(result, 16) != 1:
            raise ValueError("fork provider is not on Ethereum mainnet")
    elif method in ("eth_getBlockByNumber", "eth_getBlockByHash") and len(params) == 2:
        allowed = ("latest", hex(BLOCK)) if method == "eth_getBlockByNumber" else (BLOCK_HASH,)
        if params[0] not in allowed or type(params[1]) is not bool:
            raise ValueError("fork header does not name the published block")
        result = archive.call("eth_getBlockByNumber", [hex(BLOCK), params[1]])
        if result["number"] != hex(BLOCK) or result["hash"] != BLOCK_HASH:
            raise ValueError("fork header differs from the published block")
    elif method in STATE_READS and len(params) == STATE_READS[method]:
        tag = params[-1]
        if isinstance(tag, dict):
            tag = tag.get("blockHash", tag.get("blockNumber"))
        if tag not in ("latest", hex(BLOCK), BLOCK_HASH):
            raise ValueError("fork state read does not name the published block")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", params[0]):
            raise ValueError("invalid account address")
        if method == "eth_getStorageAt" and not re.fullmatch(r"0x[0-9a-fA-F]{1,64}", params[1]):
            raise ValueError("invalid storage slot")
        result = archive.call(method, [*params[:-1], hex(BLOCK)])
        if not isinstance(result, str) or not re.fullmatch(r"0x[0-9a-fA-F]*", result):
            raise ValueError(f"invalid pinned {method} response")
    else:
        raise ValueError(f"unsupported fork read: {method}")
    return {"jsonrpc": "2.0", "id": call["id"], "result": result}


def reply_to(raw_request, archive):
    calls = json.loads(raw_request)
    # Forge probes for optional node capabilities, then uses standard state reads.
    if isinstance(calls, dict) and calls["method"] in ("anvil_nodeInfo", "eth_getAccountInfo"):
        return json.dumps({"jsonrpc": "2.0", "id": calls["id"],
                           "error": {"code": -32000, "message": f"unsupported fork read: {calls['method']}"}})
    if isinstance(calls, list):
        reply = [answer(call, archive) for call in calls]
    else:
        reply = answer(calls, archive)
    return json.dumps(reply, separators=(",", ":"))


@contextmanager
def fork_endpoint(archive, journal, errors):
    """Serve one read at a time. Save the exact messages exchanged with Forge."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            start = utc_now()
            request = self.rfile.read(int(self.headers["Content-Length"])).decode("ascii")
            try:
                body = reply_to(request, archive)
            except (ValueError, KeyError, RuntimeError, OSError) as exc:
                errors.append(str(exc))
                call = json.loads(request)
                if isinstance(call, list):
                    call = call[0]
                body = json.dumps({"jsonrpc": "2.0", "id": call.get("id"),
                                   "error": {"code": -32000, "message": str(exc)}})
            journal.write(json.dumps(dict(provider="127.0.0.1", utc=start, attempt=1, status=200,
                                          retry_after=None, request=request, reply=body)) + "\n")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            with suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def dust_result(name, test):
    """Read the one-micro-USDC outcomes directly from the execution frames."""
    nodes = dict(test["traces"])["Execution"]["arena"]
    frames = [node["trace"] for node in nodes]
    account = frames[0]["address"]

    def calls(depth, selector, address=None):
        return [f for f in frames if f["depth"] == depth and f["data"].startswith(selector)
                and (address is None or f["address"] == address)]

    balance_calls = calls(1, "0x70a08231", USDC)
    if any(not f["success"] or int(f["data"][10:], 16) != int(account, 16) for f in balance_calls):
        raise ValueError(f"wrong account in {name} balance trace")
    before, after = (int(f["output"], 16) for f in balance_calls)
    route, = calls(1, "0xcce9be5f", account)
    v3, = calls(2, "0x128acb08", "0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640")
    v2, = calls(2, "0x022c0d9f", "0xb4e16d0168e52d35cacd2c6185b44281ec28c9dc")
    v3_out = bytes.fromhex(v3["output"][2:])
    if not v3["success"] or len(v3_out) != 64:
        raise ValueError(f"invalid V3 swap result in {name}")
    delta0 = int.from_bytes(v3_out[:32], "big", signed=True)
    delta1 = int.from_bytes(v3_out[32:], "big", signed=True)
    amount0, amount1 = (int(v2["data"][i:i+64], 16) for i in (10, 74))
    reason = None
    if name == "test_OneMicroV3ThenV2RevertsAndRestoresUsdc":
        reason = "UniswapV2: INSUFFICIENT_OUTPUT_AMOUNT"
        msg = reason.encode()
        error_data = "0x08c379a0" + (32).to_bytes(32, "big").hex() + len(msg).to_bytes(32, "big").hex()
        error_data += (msg + bytes(-len(msg) % 32)).hex()
        if ((delta0, delta1, amount0, amount1, after - before) != (1, 0, 0, 0, 0)
                or any(f["success"] or f["output"] != error_data for f in (v2, route))):
            raise ValueError("one-micro V3-first revert or swap deltas disagree")
    else:
        transfers = calls(3, "0xa9059cbb", WETH)
        paid, = [f for f in transfers if f["caller"] == v2["address"] and f["success"]]
        if (not route["success"] or int(route["output"], 16) != 0 or not v2["success"]
                or (delta0, amount0, after - before) != (0, 0, -1) or not amount1 == delta1 > 0
                or int(paid["data"][10:74], 16) != int(account, 16) or int(paid["data"][74:], 16) != amount1):
            raise ValueError("one-micro V2-first WETH transfer, swap deltas or balances disagree")
    return dict(status=test["status"], balance_before=before, balance_after=after, v3_delta0=delta0,
                v3_delta1=delta1, v2_weth_out=amount1, revert_reason=reason)


def checked_results(suites):
    results = {}
    for suite_name, expected_names in (("GasTest", set(GAS_TESTS)), ("OneMicroUsdcTest", DUST_TESTS)):
        tests = suites[f"test/Gas.t.sol:{suite_name}"]["test_results"]
        if set(tests) != {f"{name}()" for name in expected_names}:
            raise ValueError(f"incomplete Forge suite {suite_name}")
        for name in sorted(expected_names):
            test = tests[f"{name}()"]
            if test["status"] != "Success":
                raise ValueError(f"{name} {test['status']}: {test.get('reason')}")
            if name in DUST_TESTS:
                results[name] = dust_result(name, test)
                continue
            amounts = {}
            for line in test["decoded_logs"]:
                label, value = line.rsplit(": ", 1)
                if label in amounts:
                    raise ValueError(f"duplicate Forge log {label} at {name}")
                amounts[label] = int(value)
            expected_labels = {"gas before refund", "gas refund", "gas after refund", GAS_TESTS[name]}
            if amounts.keys() != expected_labels or any(amount < 0 for amount in amounts.values()):
                raise ValueError(f"missing or invalid Forge logs at {name}")
            before, refund, after = (amounts[key] for key in ("gas before refund", "gas refund", "gas after refund"))
            if before - refund != after:
                raise ValueError(f"gas after refund disagrees at {name}")
            results[name] = dict(gas=after, amount_out=amounts[GAS_TESTS[name]], gas_before_refund=before,
                                 gas_refund=refund)
    return results


def record(url, data=DATA):
    archive = RpcEvidence(data / "rpc", url, offline=False)
    data.mkdir(parents=True, exist_ok=True)
    run = data / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    run.mkdir()
    forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
    errors = []
    options = ["test", "--offline", "--no-storage-caching", "--disable-external-identification",
               "--fork-retries", "0", "-j", "1", "-vvvv", "--json"]
    manifest = dict(block=BLOCK, block_hash=BLOCK_HASH, provider=archive.provider, started_utc=utc_now(),
                    forge=subprocess.check_output([forge, "--version"], text=True).strip(), options=options,
                    test_sha256=hashlib.sha256((ROOT / "test/Gas.t.sol").read_bytes()).hexdigest())
    with tempfile.TemporaryDirectory() as build, gzip.open(run / "relay.jsonl.gz", "wt") as journal:
        with fork_endpoint(archive, journal, errors) as loopback:
            cmd = [forge, *options, "--root", str(ROOT), "--out", f"{build}/out", "--cache-path", f"{build}/cache"]
            proc = subprocess.run(cmd, env={**os.environ, "RPC_URL": loopback}, capture_output=True)
    (run / "forge.json.gz").write_bytes(gzip.compress(proc.stdout, mtime=0))
    manifest.update(finished_utc=utc_now(), exit_code=proc.returncode, network_requests=archive.network_requests)
    (run / "run.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if proc.stderr:
        (run / "forge.stderr").write_bytes(proc.stderr)
    print(f"Forge capture {run.name}, {archive.network_requests} upstream requests", file=sys.stderr)
    if errors:
        raise ValueError(f"fork relay failed: {errors[0]}")
    if proc.returncode:
        raise ValueError(f"Forge exited {proc.returncode}, see {run}")
    return select_capture(run, data)


def select_capture(run, data):
    results = replay(run, data)
    (data / "selected.tmp").write_text(run.name + "\n")
    (data / "selected.tmp").replace(data / "selected")
    return results


def replay(run, data):
    meta = json.loads((run / "run.json").read_bytes())
    if (meta["block"], meta["block_hash"], meta["exit_code"]) != (BLOCK, BLOCK_HASH, 0):
        raise ValueError("wrong fork or unsuccessful Forge capture")
    if meta["test_sha256"] != hashlib.sha256((ROOT / "test/Gas.t.sol").read_bytes()).hexdigest():
        raise ValueError("the current fork assertions differ from those Forge ran")
    archive = RpcEvidence(data / "rpc", meta["provider"], offline=True)
    seen = set()
    with gzip.open(run / "relay.jsonl.gz", "rt") as journal:
        for line in journal:
            exchange = json.loads(line)
            calls = json.loads(exchange["request"])
            seen.update(call["method"] for call in (calls if isinstance(calls, list) else [calls]))
            if (exchange["provider"] != "127.0.0.1" or exchange["status"] != 200 or exchange["attempt"] != 1
                    or exchange["retry_after"] is not None or not exchange["utc"].endswith("+00:00")):
                raise ValueError("invalid fork relay request record")
            if reply_to(exchange["request"], archive) != exchange["reply"]:
                raise ValueError("fork state differs from the reply supplied to Forge")
    if not ({"eth_getBlockByNumber", "eth_getBlockByHash"} & seen and STATE_READS.keys() <= seen):
        raise ValueError("fork input journal lacks the header or state reads")
    return checked_results(json.loads(gzip.decompress((run / "forge.json.gz").read_bytes())))


def load_fork_results(data=DATA):
    run_name = (data / "selected").read_text().strip()
    if not re.fullmatch(r"\d{8}T\d{6}\.\d{6}Z", run_name):
        raise ValueError("invalid saved fork run name")
    return replay(data / run_name, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="verify saved fork reads and Forge output with Python")
    args = parser.parse_args()
    try:
        results = load_fork_results() if args.offline else record(os.environ.get("RPC_URL", DEFAULT_URL))
    except (KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Block {BLOCK}: {exc}\n")
    print(json.dumps(dict(block=BLOCK, block_hash=BLOCK_HASH, tests=results), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
