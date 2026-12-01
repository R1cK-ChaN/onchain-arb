"""Reproduce the three-pool control receipt on a private Anvil fork."""
import argparse
from contextlib import closing, suppress
from http.client import HTTPConnection
from ipaddress import ip_address
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import time
from urllib.parse import urlsplit

from cycles import (CYCLE_GAS, GET_PAIR, GET_RESERVES, PAUSE, Rpc, UNISWAP_FACTORY, USDC, WETH,
                    amount_out, decode_address, decode_reserves, word)

ROOT = Path(__file__).resolve().parent
BLOCK = 26_503_367
BLOCK_HASH = "0x645db2f63ac2eff460c3311b63a6f354e93b93858b885bb76f99dc0f2c359591"
DAI = "0x6b175474e89094c44da98b954eedeac495271d0f"  # PF-25
WAD = 10**18
EVIDENCE = ROOT / "data" / f"control-{BLOCK}.json"


def binary(name):
    return shutil.which(name) or str(Path.home() / ".foundry" / "bin" / name)


def upstream_reads(db, block=BLOCK, block_hash=BLOCK_HASH, refresh_origin=False):
    """Serve only the state reads this fork needs. Serialize and cache them."""
    public = Rpc(os.environ.get("RPC_URL", "https://eth.drpc.org"))
    db.execute("CREATE TABLE IF NOT EXISTS reads (request TEXT PRIMARY KEY, result TEXT NOT NULL)")

    def read(method, params, refresh=False):
        if method == "eth_chainId":
            return "0x1"
        if method == "eth_blockNumber":
            return hex(block)
        if method == "eth_getBlockByNumber" and params[0] in ("latest", hex(block)):
            params = [hex(block), params[1]]
        elif method == "eth_getBlockByHash" and params[0] == block_hash:
            method, params = "eth_getBlockByNumber", [hex(block), params[1]]
        elif (method not in ("eth_getBalance", "eth_getTransactionCount", "eth_getCode", "eth_getStorageAt")
              or params[-1] != hex(block)):
            raise ValueError(f"unsupported method or state: {method}")
        key = json.dumps([method, params], separators=(",", ":"))
        row = db.execute("SELECT result FROM reads WHERE request = ?", (key,)).fetchone()
        if row and not refresh:
            result = json.loads(row[0])
        elif os.environ.get("FORK_CACHE_ONLY") == "1":
            raise ValueError(f"missing cached read: {key}")
        else:
            result = public.call(method, params)
        if result is None or (method == "eth_getBlockByNumber" and (
            result["hash"] != block_hash or int(result["number"], 16) != block
        )):
            raise ValueError(f"missing or incorrect state at block {block}")
        if not row or refresh:
            with db:
                db.execute("INSERT OR REPLACE INTO reads VALUES (?, ?)", (key, json.dumps(result)))
            time.sleep(PAUSE)
        return result

    def respond(query):
        envelope = {"jsonrpc": "2.0", "id": query["id"]}
        try:
            return {**envelope, "result": read(query["method"], query.get("params", []))}
        except (IndexError, KeyError, OSError, RuntimeError, ValueError) as exc:
            return {**envelope, "error": {"code": -32000, "message": str(exc)}}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            query = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            reply = [respond(q) for q in query] if isinstance(query, list) else respond(query)
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            # Anvil can cancel a duplicate read after the first reply arrives.
            with suppress(BrokenPipeError, ConnectionResetError):
                self.wfile.write(body)

        def log_message(self, *args):
            pass

    if refresh_origin and os.environ.get("FORK_CACHE_ONLY") != "1":
        read("eth_getBlockByNumber", [hex(block), False], refresh=True)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.public_rpc = public
    return server


def local_rpc(url, method, params):
    # HTTPConnection talks directly to this IP. It uses no proxy and follows no redirects.
    address = urlsplit(url)
    if address.scheme != "http" or not ip_address(address.hostname).is_loopback:
        raise ValueError("local RPC URL must use a loopback address")
    with closing(HTTPConnection(address.hostname, address.port, timeout=120)) as client:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        client.request("POST", "/", body, {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"{method}: local RPC returned HTTP {response.status}")
        reply = json.load(response)
    if type(reply.get("id")) is not int or reply["id"] != 1 or "error" in reply:
        raise RuntimeError(f"{method}: unexpected local RPC response: {reply}")
    return reply["result"]


def measure(rpc, bytecode, offline=False):
    """Execute the control, or repeat its RPC requests against the saved responses."""
    origin = rpc("eth_getBlockByNumber", hex(BLOCK), False)
    if (origin["hash"] != BLOCK_HASH or int(origin["number"], 16) != BLOCK
            or int(rpc("eth_blockNumber"), 16) != BLOCK or rpc("eth_chainId") != hex(31337)):
        raise ValueError("unexpected fork origin or chain ID")
    parent = origin
    fee = int(origin["baseFeePerGas"], 16)
    start_time = int(origin["timestamp"], 16)
    trader, seller = rpc("eth_accounts")
    if trader == seller:
        raise ValueError("the control needs two distinct Anvil accounts")

    def send(sender, data, to=None, value=0):
        nonlocal parent
        height = int(parent["number"], 16) + 1
        timestamp = start_time + 12 * (height - BLOCK)
        rpc("evm_setNextBlockTimestamp", timestamp)
        rpc("anvil_setNextBlockBaseFeePerGas", hex(fee))
        tx = {"from": sender, "data": data, "value": hex(value), "gas": hex(3_000_000),
              "maxFeePerGas": hex(fee), "maxPriorityFeePerGas": "0x0"}
        if to is not None:
            tx["to"] = to
        tx_hash = rpc("eth_sendTransaction", tx)
        deadline = None if offline else time.monotonic() + 120
        receipt = rpc("eth_getTransactionReceipt", tx_hash)
        while receipt is None:
            if deadline is not None:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"local transaction was not mined: {tx_hash}")
                time.sleep(0.1)
            receipt = rpc("eth_getTransactionReceipt", tx_hash)
        if receipt["transactionHash"].lower() != tx_hash.lower():
            raise ValueError(f"local receipt hash does not match the requested transaction {tx_hash}")
        if int(receipt["status"], 16) != 1 or int(receipt["blockNumber"], 16) != height:
            raise ValueError(f"unexpected local receipt for {tx_hash}")
        header = rpc("eth_getBlockByNumber", hex(height), False)
        if (int(header["number"], 16) != height or header["hash"] != receipt["blockHash"]
                or header["parentHash"] != parent["hash"] or header["transactions"] != [tx_hash]
                or int(header["gasUsed"], 16) != int(receipt["gasUsed"], 16)
                or int(header["timestamp"], 16) != timestamp or int(header["baseFeePerGas"], 16) != fee):
            raise ValueError(f"local block header does not match the transaction and its parent: {tx_hash}")
        parent = header
        return receipt

    def call(to, data):
        return rpc("eth_call", {"to": to, "data": data}, parent["number"])

    runner = send(trader, bytecode)["contractAddress"]
    send(trader, "0xd0e30db0", WETH, 2 * WAD)  # deposit()
    send(trader, "0x095ea7b3" + word(runner) + word(2**256 - 1), WETH)  # approve(address,uint256)
    send(seller, "0xd0e30db0", WETH, 50 * WAD)
    tokens = [WETH, USDC, DAI, WETH]
    pools = [decode_address(call(UNISWAP_FACTORY, GET_PAIR + word(a) + word(b)))
             for a, b in zip(tokens, tokens[1:])]
    dai_reserve, weth_reserve, _ = decode_reserves(call(pools[2], GET_RESERVES))
    dai_out = amount_out(50 * WAD, weth_reserve, dai_reserve)
    send(seller, "0xa9059cbb" + word(pools[2]) + word(50 * WAD), WETH)  # transfer(address,uint256)
    # swap(uint256,uint256,address,bytes) with an empty bytes argument.
    send(seller, "0x022c0d9f" + word(dai_out) + word(0) + word(seller) + word(128) + word(0), pools[2])

    balance_of = "0x70a08231" + word(trader)
    before = int(call(WETH, balance_of), 16)
    # run(address[],address,uint256) with the three pools in the dynamic array.
    data = "0x863307db" + word(96) + word(WETH) + word(WAD) + word(len(pools)) + "".join(map(word, pools))
    receipt = send(trader, data, runner)
    after = int(call(WETH, balance_of), 16)
    payload = bytes.fromhex(data[2:])
    zeros = payload.count(0)
    return {
        "block": int(receipt["blockNumber"], 16), "hash": receipt["transactionHash"],
        "gas": int(receipt["gasUsed"], 16), "gain": after - before,
        "bytes": len(payload), "zero": zeros, "nonzero": len(payload) - zeros,
        "calldata_gas": zeros * 4 + (len(payload) - zeros) * 16,  # PF-113
    }


def record(rpc, bytecode, path):
    entries = []

    def recording_rpc(method, *args):
        result = rpc(method, list(args))
        entries.append({"method": method, "params": list(args), "result": result})
        return result

    try:
        report = measure(recording_rpc, bytecode)
    except Exception:
        if entries:
            save_entries(path.with_suffix(".partial.json"), entries)
        raise
    save_entries(path, entries)
    return report


def save_entries(path, entries):
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        temporary = Path(folder) / "evidence.json"
        temporary.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)


def replay(path):
    entries = json.loads(path.read_text(encoding="utf-8"))
    deployment = next((e for e in entries if e["method"] == "eth_sendTransaction"), None)
    if deployment is None:
        raise ValueError("missing deployment in control evidence")
    pending = iter(entries)

    def saved_rpc(method, *args):
        entry = next(pending, None)
        if entry is None or entry["method"] != method or entry["params"] != list(args):
            raise ValueError(f"missing or mismatched saved request: {method}")
        return entry["result"]

    report = measure(saved_rpc, deployment["params"][0]["data"], offline=True)
    if next(pending, None) is not None:
        raise ValueError("unexpected trailing RPC evidence")
    return report


def run_fork():
    subprocess.run([binary("forge"), "build", "--offline", "--root", ROOT], check=True, stdout=sys.stderr)
    data = EVIDENCE.parent
    data.mkdir(exist_ok=True)
    artifact = json.loads((ROOT / "out/CycleRunner.sol/CycleRunner.json").read_text())
    cache = data / f"control-{BLOCK}.sqlite3"
    if not cache.exists() and (data / f"forge-reads-{BLOCK}.sqlite3").exists():
        cache = data / f"forge-reads-{BLOCK}.sqlite3"
    with closing(sqlite3.connect(cache, check_same_thread=False)) as db:
        with upstream_reads(db, refresh_origin=True) as server, tempfile.TemporaryDirectory() as directory:
            Thread(target=server.serve_forever, daemon=True).start()
            ipc = Path(directory) / "anvil.ipc"
            with closing(socket.socket()) as port_probe:
                port_probe.bind(("127.0.0.1", 0))
                port = port_probe.getsockname()[1]
            url = f"http://127.0.0.1:{port}"
            command = [binary("anvil"), "--quiet", "--accounts", "2", "--balance", "200",
                       "--host", "127.0.0.1", "--port", str(port), "--ipc", str(ipc),
                       "--fork-url", f"http://127.0.0.1:{server.server_port}", "--fork-block-number", str(BLOCK),
                       "--chain-id", "31337", "--hardfork", "osaka", "--no-fork-node-info", "--no-bal",
                       "--fork-state-by-number", "--no-storage-caching", "--disable-default-create2-deployer"]
            with subprocess.Popen(command, stdout=subprocess.DEVNULL) as node:
                try:
                    deadline = time.monotonic() + 120
                    while not ipc.exists():
                        if node.poll() is not None or time.monotonic() > deadline:
                            raise RuntimeError("Anvil did not start")
                        time.sleep(0.1)
                    # The private IPC socket identifies the process that owns the HTTP endpoint.
                    metadata = json.loads(subprocess.check_output(
                        [binary("cast"), "rpc", "--rpc-url", str(ipc), "anvil_metadata"], text=True))
                    if local_rpc(url, "anvil_metadata", [])["instanceId"] != metadata["instanceId"]:
                        raise RuntimeError("loopback endpoint belongs to another Anvil instance")
                    return record(lambda method, params: local_rpc(url, method, params),
                                  artifact["bytecode"]["object"], EVIDENCE)
                finally:
                    node.terminate()
                    server.shutdown()
                    print(f"Public HTTP requests: {server.public_rpc.network_requests}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="verify and replay the saved local RPC evidence")
    args = parser.parse_args(argv)
    report = replay(EVIDENCE) if args.offline else run_fork()
    print(f"Fork of {BLOCK} ({BLOCK_HASH}), local block {report['block']}: "
          f"{report['gas']} gas, {report['gain']} wei gained.")
    print(f"Seven sends matched their receipts and blocks. Measured transaction: {report['hash']}.")
    print(f"Calldata: {report['bytes']} bytes, {report['zero']} zero and {report['nonzero']} nonzero, "
          f"{report['calldata_gas']} gas.")
    if report["gas"] != CYCLE_GAS[3] or report["gain"] != 39_354_433_997_748_821:
        raise ValueError("control receipt or WETH balance change differs from the observation")


if __name__ == "__main__":
    main()
