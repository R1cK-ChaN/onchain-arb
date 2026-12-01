"""Reproduce the three-pool control receipt on a private Anvil fork."""
from contextlib import closing, suppress
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
from threading import Thread
import time

from cycles import CYCLE_GAS, PAUSE, Rpc, UNISWAP_FACTORY, USDC, WETH, amount_out

ROOT = Path(__file__).resolve().parent
BLOCK = 26_503_367
BLOCK_HASH = "0x645db2f63ac2eff460c3311b63a6f354e93b93858b885bb76f99dc0f2c359591"
DAI = "0x6b175474e89094c44da98b954eedeac495271d0f"  # PF-25
TRADER = "0x00000000000000000000000000000000000a11ce"
SELLER = "0x000000000000000000000000000000000000cafe"
WAD = 10**18


def binary(name):
    return shutil.which(name) or str(Path.home() / ".foundry" / "bin" / name)


def upstream_reads(db):
    """Serve only the state reads this fork needs. Serialize and cache them."""
    public = Rpc("https://eth.drpc.org")
    db.execute("CREATE TABLE IF NOT EXISTS reads (request TEXT PRIMARY KEY, result TEXT NOT NULL)")

    def read(method, params):
        if method == "eth_chainId":
            return "0x1"
        if method == "eth_blockNumber":
            return hex(BLOCK)
        if method == "eth_getBlockByNumber" and params[0] in ("latest", hex(BLOCK)):
            params = [hex(BLOCK), params[1]]
        elif method == "eth_getBlockByHash" and params[0] == BLOCK_HASH:
            method, params = "eth_getBlockByNumber", [hex(BLOCK), params[1]]
        elif (method not in ("eth_getBalance", "eth_getTransactionCount", "eth_getCode", "eth_getStorageAt")
              or params[-1] != hex(BLOCK)):
            raise ValueError(f"unsupported method or state: {method}")
        key = json.dumps([method, params], separators=(",", ":"))
        row = db.execute("SELECT result FROM reads WHERE request = ?", (key,)).fetchone()
        if row:
            return json.loads(row[0])
        if os.environ.get("FORK_CACHE_ONLY") == "1":
            raise ValueError(f"missing cached read: {key}")
        result = public.call(method, params)
        if result is None or (method == "eth_getBlockByNumber" and result["hash"] != BLOCK_HASH):
            raise ValueError(f"missing or incorrect state at block {BLOCK}")
        with db:
            db.execute("INSERT OR IGNORE INTO reads VALUES (?, ?)", (key, json.dumps(result)))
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

    return HTTPServer(("127.0.0.1", 0), Handler)


def measure(ipc):
    def cast(*args):
        return subprocess.check_output([binary("cast"), *map(str, args)], text=True).strip()

    def rpc(method, *params):
        return json.loads(cast("rpc", "--rpc-url", ipc, "--raw", method, json.dumps(params)))

    origin = rpc("eth_getBlockByNumber", hex(BLOCK), False)
    if origin["hash"] != BLOCK_HASH or rpc("eth_chainId") != hex(31337):
        raise ValueError("unexpected fork origin or chain ID")
    fee = int(origin["baseFeePerGas"], 16)
    start_time = int(origin["timestamp"], 16)

    def send(sender, data, to=None, value=0):
        height = int(rpc("eth_blockNumber"), 16) + 1
        rpc("evm_setNextBlockTimestamp", start_time + 12 * (height - BLOCK))
        rpc("anvil_setNextBlockBaseFeePerGas", hex(fee))
        tx = {"from": sender, "data": data, "value": hex(value), "gas": hex(3_000_000),
              "maxFeePerGas": hex(fee), "maxPriorityFeePerGas": "0x0"}
        if to is not None:
            tx["to"] = to
        tx_hash = rpc("eth_sendTransaction", tx)
        deadline = time.monotonic() + 120
        receipt = rpc("eth_getTransactionReceipt", tx_hash)
        while receipt is None:
            if time.monotonic() > deadline:
                raise TimeoutError(f"local transaction was not mined: {tx_hash}")
            time.sleep(0.1)
            receipt = rpc("eth_getTransactionReceipt", tx_hash)
        if receipt["transactionHash"].lower() != tx_hash.lower():
            raise ValueError(f"local receipt hash does not match the requested transaction {tx_hash}")
        if int(receipt["status"], 16) != 1 or int(receipt["blockNumber"], 16) != height:
            raise ValueError(f"unexpected local receipt: {receipt['transactionHash']}")
        return receipt

    def transact(sender, to, signature, *args, value=0):
        return send(sender, cast("calldata", signature, *args), to, value)

    def call(to, signature, *args):
        block = rpc("eth_blockNumber")
        data = cast("calldata", signature, *args)
        return rpc("eth_call", {"to": to, "data": data}, block)

    for sender in (TRADER, SELLER):
        rpc("anvil_impersonateAccount", sender)
        rpc("anvil_setBalance", sender, hex(200 * WAD))
    artifact = json.loads((ROOT / "out/CycleRunner.sol/CycleRunner.json").read_text())
    runner = send(TRADER, artifact["bytecode"]["object"])["contractAddress"]
    transact(TRADER, WETH, "deposit()", value=2 * WAD)
    transact(TRADER, WETH, "approve(address,uint256)", runner, 2**256 - 1)
    transact(SELLER, WETH, "deposit()", value=50 * WAD)
    tokens = [WETH, USDC, DAI, WETH]
    pools = ["0x" + call(UNISWAP_FACTORY, "getPair(address,address)", a, b)[-40:]
             for a, b in zip(tokens, tokens[1:])]
    reserves = call(pools[2], "getReserves()")
    dai_out = amount_out(50 * WAD, int(reserves[66:130], 16), int(reserves[2:66], 16))
    transact(SELLER, WETH, "transfer(address,uint256)", pools[2], 50 * WAD)
    transact(SELLER, pools[2], "swap(uint256,uint256,address,bytes)", dai_out, 0, SELLER, "0x")

    before = int(call(WETH, "balanceOf(address)", TRADER), 16)
    receipt = transact(TRADER, runner, "run(address[],address,uint256)", "[" + ",".join(pools) + "]", WETH, WAD)
    profit = int(call(WETH, "balanceOf(address)", TRADER), 16) - before
    gas = int(receipt["gasUsed"], 16)
    print(f"Fork of {BLOCK}, local block {int(receipt['blockNumber'], 16)}: {gas} gas, {profit} wei gained.")
    if gas != CYCLE_GAS[3] or profit != 39_354_433_997_748_821:
        raise ValueError("control receipt or WETH balance change differs from the observation")


def main():
    subprocess.run([binary("forge"), "build", "--offline", "--root", ROOT], check=True)
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    with closing(sqlite3.connect(data / f"control-{BLOCK}.sqlite3", check_same_thread=False)) as db:
        with upstream_reads(db) as server, tempfile.TemporaryDirectory() as directory:
            Thread(target=server.serve_forever, daemon=True).start()
            ipc = Path(directory) / "anvil.ipc"
            command = [binary("anvil"), "--quiet", "--accounts", "0", "--port", "0", "--ipc", str(ipc),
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
                    measure(ipc)
                finally:
                    node.terminate()
                    server.shutdown()


if __name__ == "__main__":
    main()
