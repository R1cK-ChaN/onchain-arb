#!/usr/bin/env python3
"""Record the Foundry fork or replay its public reads, traces and test logs."""

import argparse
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
import tempfile
from threading import Thread

from evidence import Evidence, atomic_write

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PROVIDERS = ("https://tenderly.rpc.polygon.community", "https://polygon.drpc.org",
             "https://polygon-bor-rpc.publicnode.com")
ACCOUNT = ("eth_getBalance", "eth_getCode", "eth_getTransactionCount")
UNIT = 1_000_000
# The same contracts and test actor as NegRisk.t.sol.
CTF = "0x4d97dcd97ec945f40cf65f87097ace5ea0476045"
LEGACY = "0xd91e80cf2e7be2e162c6513ced06f1dd0da35296"
PUSD = "0xc011a7e12a19f7b1f670d46f03b03f3342e82dfb"
ADAPTER = "0xada2005600dec949baf300f4c6120000bdb6eaab"
ACTOR = int("328c7d6f5b89d2b8a96a7805226e534f60b21f35", 16)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def pin(method, params, candidate):
    """Only serve a header, chain ID or account/storage read at this block."""
    height = hex(candidate["block"])
    block_hash = candidate["blockHash"]
    if method == "eth_chainId" and not params:
        return method, []
    if len(params) == 2 and type(params[1]) is bool:
        if ((method == "eth_getBlockByNumber" and params[0] in (height, "latest"))
                or (method == "eth_getBlockByHash" and params[0] == block_hash)):
            return "eth_getBlockByNumber", [height, params[1]]
    if (method in ACCOUNT and len(params) == 2) or (method == "eth_getStorageAt" and len(params) == 3):
        block = params[-1]
        if isinstance(block, dict):
            block = block.get("blockHash", block.get("blockNumber"))
        check(block in (height, block_hash, "latest"), f"Wrong block for {method}")
        check(re.fullmatch("0x[0-9a-fA-F]{40}", params[0]), "Malformed account address")
        if method == "eth_getStorageAt":
            check(re.fullmatch("0x[0-9a-fA-F]{1,64}", params[1]), "Malformed storage slot")
        return method, [*params[:-1], height]
    raise ValueError(f"Unsupported fork RPC method or parameters: {method}")


def validate_result(request, result, candidate):
    method, params = request["method"], request["params"]
    check((method, params) == pin(method, params, candidate), "Evidence contains an unpinned read")
    if method == "eth_chainId":
        check(result == "0x89", "Expected Polygon PoS chain ID")
    elif method == "eth_getBlockByNumber":
        check(isinstance(result, dict) and result["hash"] == candidate["blockHash"]
              and result["number"] == hex(candidate["block"]), "Incorrect fork header")
    elif method == "eth_getCode":
        check(re.fullmatch("0x(?:[0-9a-fA-F]{2})*", result), "Invalid account code")
    elif method == "eth_getStorageAt":
        check(re.fullmatch("0x[0-9a-fA-F]{64}", result), "Invalid storage value")
    else:
        check(re.fullmatch("0x[0-9a-fA-F]+", result), "Invalid account quantity")


def read_results(evidence, url, calls, candidate):
    requests = [{"id": i, "jsonrpc": "2.0", "method": m, "params": p}
                for i, (m, p) in enumerate(calls, 1)]
    replies, _ = evidence.request(url, requests)
    check(isinstance(replies, list) and len(replies) == len(requests), "Wrong size of RPC batch")
    indexed = {r["id"]: r for r in replies if type(r.get("id")) is int}
    check(set(indexed) == set(range(1, len(requests) + 1)), "Wrong or duplicate RPC ID")
    results = []
    for req in requests:
        reply = indexed[req["id"]]
        if "error" in reply:
            raise ValueError(f'{req["method"]} failed: {reply["error"]}')
        result = reply["result"]
        validate_result(req, result, candidate)
        results.append(result)
    return results


class ForkReads:
    def __init__(self, directory, url, candidate):
        self.evidence = Evidence(directory / "requests")
        self.url = url
        self.candidate = candidate
        self.values = {}
        self.batches = []

    def read(self, method, params):
        if method == "eth_blockNumber" and not params:
            return hex(self.candidate["block"])
        method, params = pin(method, params, self.candidate)
        key = canonical((method, params))
        if key not in self.values:
            # Foundry looks up nonce, bytecode and balance together for each
            # new account. A storage slot can depend on the preceding EVM step.
            calls = [(m, params) for m in ACCOUNT] if method in ACCOUNT else [(method, params)]
            results = read_results(self.evidence, self.url, calls, self.candidate)
            self.batches.append({"calls": calls, "sha256": digest(canonical(results))})
            for call, result in zip(calls, results):
                self.values[canonical(call)] = result
        return self.values[key]


def serve(reads):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            def answer(call):
                try:
                    method = call["method"]
                    # Forge also probes optional methods such as eth_getAccountInfo.
                    supported = {*ACCOUNT, "eth_getStorageAt", "eth_chainId", "eth_blockNumber",
                                 "eth_getBlockByNumber", "eth_getBlockByHash"}
                    if method not in supported:
                        return {"jsonrpc": "2.0", "id": call["id"],
                                "error": {"code": -32601, "message": "Unknown read method"}}
                    result = reads.read(method, call.get("params") or [])
                    return {"jsonrpc": "2.0", "id": call["id"], "result": result}
                except (KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
                    print(error, file=sys.stderr, flush=True)
                    return {"jsonrpc": "2.0", "id": call["id"],
                            "error": {"code": -32000, "message": str(error)}}

            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = [answer(r) for r in request] if isinstance(request, list) else answer(request)
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Foundry can cancel a redundant read.

        def log_message(self, *_):
            pass

    return HTTPServer(("127.0.0.1", 0), Handler)


def run_forge(directory, candidate_bytes, url):
    candidate = json.loads(candidate_bytes)
    reads = ForkReads(directory, url, candidate)
    # Verify chain identity even in versions where Forge assumes it.
    reads.read("eth_chainId", [])
    reads.read("eth_getBlockByNumber", [hex(candidate["block"]), False])
    forge = shutil.which("forge") or Path.home() / ".foundry" / "bin" / "forge"
    args = ["test", "--offline", "--no-storage-caching", "--fork-state-by-number",
            "--match-contract", "NegRiskTest", "-j", "1", "-vvvv", "--json"]
    with tempfile.TemporaryDirectory() as temporary, serve(reads) as server:
        # Each invocation supplies the exact saved candidate to the unmodified
        # Solidity test and uses a fresh project with identical source paths.
        project = Path(temporary)
        (project / "test").mkdir()
        (project / "data").mkdir()
        shutil.copyfile(ROOT / "foundry.toml", project / "foundry.toml")
        shutil.copyfile(ROOT / "test/NegRisk.t.sol", project / "test/NegRisk.t.sol")
        (project / "data/candidates.json").write_bytes(candidate_bytes)
        env = {"PATH": os.environ.get("PATH", os.defpath),
               "HOME": str(Path.home()), "RPC_URL": f"http://127.0.0.1:{server.server_port}"}
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            process = subprocess.run([forge, *args], cwd=project, env=env, stdout=subprocess.PIPE)
        finally:
            server.shutdown()
            thread.join()
    # Forge stdout is the original machine-readable result, including traces.
    output = process.stdout
    if process.returncode:
        (directory / "failed-forge.json.gz").write_bytes(gzip.compress(output, mtime=0))
        raise RuntimeError("Fork tests failed; see failed-forge.json.gz")
    atomic_write(directory / "forge.json.gz", gzip.compress(output, mtime=0))
    manifest = {"provider": url, "candidateSha256": digest(candidate_bytes),
                "forgeSha256": digest(output), "block": candidate["block"],
                "blockHash": candidate["blockHash"], "batches": reads.batches,
                "forgeVersion": subprocess.check_output([forge, "--version"], text=True).strip(),
                "forgeArgs": args}
    atomic_write(directory / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())


def direct_calls(test, phase):
    matches = [trace["arena"] for name, trace in test["traces"] if name == phase]
    check(len(matches) == 1, f"Missing {phase} trace")
    return [node["trace"] for node in matches[0] if node["parent"] == 0]


def calldata(selector, *arguments):
    return selector + "".join(f"{value:064x}" for value in arguments)


def uint_returns(calls, address, selector, *arguments):
    data = calldata(selector, *arguments)
    return [int(t["output"], 16) for t in calls if t["success"] and t["address"].lower() == address
            and t["data"].lower() == data and re.fullmatch(r"0x[0-9a-fA-F]{64}", t["output"])]


def check_setup(calls, candidate):
    market = int(candidate["marketId"], 16)
    count = len(candidate["questions"])
    check(count == candidate["questionCount"] and 3 <= count <= 8, "Invalid question count")
    check(uint_returns(calls, LEGACY, "0xb7f75d2c", market) == [count], "Wrong question count")
    check(uint_returns(calls, LEGACY, "0x7ae2e67b", market) == [0], "Event already determined")
    fees = uint_returns(calls, LEGACY, "0x2582cb5e", market)
    check(len(fees) == 1 and 0 <= fees[0] <= 10_000, "Wrong fee")
    check(uint_returns(calls, PUSD, "0x70a08231", ACTOR) == [2 * UNIT], "Wrong starting pUSD")
    for i, question in enumerate(candidate["questions"]):
        qid = int(question["questionId"], 16)
        cid = int(question["conditionId"], 16)
        check(qid == market + i and uint_returns(calls, LEGACY, "0x04329c03", qid) == [cid],
              f"Different condition for question {i}")
        check(uint_returns(calls, CTF, "0xdd34de67", cid) == [0], f"Resolved condition {i}")
        for flag, token in ((1, "yesToken"), (0, "noToken")):
            token_id = int(question[token])
            check(uint_returns(calls, LEGACY, "0x752b5ba5", qid, flag) == [token_id],
                  f"Different {token} for question {i}")
            check(uint_returns(calls, CTF, "0x00fdd58e", ACTOR, token_id) == [0], "Wrong starting shares")
    return fees[0]


def report(output, candidate):
    suites = json.loads(output)
    tests = suites["test/NegRisk.t.sol:NegRiskTest"]["test_results"]
    runs = []
    for n, name in enumerate(("test_OneNo()", "test_TwoNos()"), 1):
        test = tests[name]
        check(test["status"] == "Success", f"{name} did not pass")
        fee = check_setup(direct_calls(test, "Setup"), candidate)
        net = UNIT - UNIT * fee // 10_000
        calls = direct_calls(test, "Execution")
        splits = [calldata("0x72ce4275", int(PUSD, 16), 0, int(q["conditionId"], 16),
                          160, UNIT, 2, 1, 2) for q in candidate["questions"][:n]]
        convert = calldata("0xc64748c4", int(candidate["marketId"], 16), (1 << n) - 1, UNIT)
        adapter_calls = [t["data"].lower() for t in calls if t["success"] and t["address"].lower() == ADAPTER]
        check(adapter_calls == [*splits, convert], "Wrong split conditions, amount or conversion mask")
        balances = uint_returns(calls, PUSD, "0x70a08231", ACTOR)
        unspent = (2 - n) * UNIT
        returned = (n - 1) * net
        check(balances == [unspent, unspent + returned], "Wrong pUSD balances")
        yes = []
        no = []
        for i, q in enumerate(candidate["questions"]):
            for token, expected, final in (("yesToken", UNIT if i < n else net, yes), ("noToken", 0, no)):
                measured = uint_returns(calls, CTF, "0x00fdd58e", ACTOR, int(q[token]))
                check(measured == ([UNIT] if i < n else []) + [expected], f"Wrong {token} balance for question {i}")
                final.append(measured[-1])
        pairs = [line.rsplit(": ", 1) for line in test["decoded_logs"]]
        logged = {label: int(value) for label, value in pairs}
        expected = {"Polygon block": candidate["block"], "questions": candidate["questionCount"],
                    "conversion fee (bps)": fee, "NO positions converted": n,
                    "each complementary YES (base units)": net, "pUSD returned (base units)": returned}
        check(len(pairs) == len(logged) == 9 and all(logged[k] == v for k, v in expected.items()),
              f"Unexpected {name} logs")
        split, convert, total = (logged[k] for k in ("split gas", "convert gas", "split plus convert gas"))
        check(split > 0 and convert > 0 and split + convert == total, "Inconsistent gas totals")
        runs.append({"splitCount": n, "splitPusd": 2 * UNIT - balances[0], "unspentPusd": balances[0],
                     "returnedPusd": balances[-1] - balances[0], "finalYes": yes, "finalNo": no,
                     "splitGas": split, "convertGas": convert, "totalGas": total})
    return {"eventId": candidate["eventId"], "block": candidate["block"], "blockHash": candidate["blockHash"],
            "questionCount": candidate["questionCount"], "feeBips": fee, "runs": runs}


def replay(directory, candidate_bytes):
    candidate = json.loads(candidate_bytes)
    manifest = json.loads((directory / "manifest.json").read_bytes())
    check(manifest["candidateSha256"] == digest(candidate_bytes), "Candidate differs from the Forge input")
    check((manifest["block"], manifest["blockHash"]) == (candidate["block"], candidate["blockHash"]),
          "Different manifest block")
    evidence = Evidence(directory / "requests", offline=True)
    methods = set()
    for batch in manifest["batches"]:
        results = read_results(evidence, manifest["provider"], batch["calls"], candidate)
        check(digest(canonical(results)) == batch["sha256"], "Saved fork reads differ from Forge inputs")
        methods.update(m for m, _ in batch["calls"])
    check(methods == {"eth_chainId", "eth_getBlockByNumber", *ACCOUNT, "eth_getStorageAt"},
          "Missing fork reads")
    output = gzip.decompress((directory / "forge.json.gz").read_bytes())
    check(digest(output) == manifest["forgeSha256"], "Forge output checksum differs")
    return report(output, candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, default=DATA / "candidates.json")
    parser.add_argument("--data-dir", type=Path, default=DATA / "fork")
    parser.add_argument("--rpc-url", choices=PROVIDERS, default=PROVIDERS[0])
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    candidate = args.candidate.read_bytes()
    if not args.offline:
        args.data_dir.mkdir(parents=True, exist_ok=True)
        run_forge(args.data_dir, candidate, args.rpc_url)
    print(json.dumps(replay(args.data_dir, candidate), indent=2))


if __name__ == "__main__":
    main()
