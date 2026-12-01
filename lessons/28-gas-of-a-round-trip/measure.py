"""Measure five transactions on a private Anvil fork. Run from any directory."""

import argparse
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from ipaddress import ip_address
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

from abi import calldata, decode_reserves, reserve_calldata
from breakdown import analyze, calldata_tokens, read_receipt
from evidence import record, replay
from fork_cache import BLOCK, BLOCK_HASH, fork_cache

ROOT = Path(__file__).resolve().parent
# Token address (PF-1), pair addresses (PF-103) and reserve order (PF-3).
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
UNI = "0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc"
SUSHI = "0x397FF1542f962076d0BFE58eA045FfA2d347ACa0"
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
WAD = 10**18
NAMES = ("TwoPoolArb", "PrefundedArb", "QuotedArb", "PackedArb", "AssemblyArb")


def binary(name):
    return shutil.which(name) or str(Path.home() / ".foundry" / "bin" / name)


def ipc_request(path, method, params):
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(120)
        conn.connect(str(path))
        conn.sendall(json.dumps(request).encode() + b"\n")
        with conn.makefile("rb") as stream:
            response = json.loads(stream.readline())
    if "error" in response:
        raise RuntimeError(f"{method}: {response['error']}")
    return response["result"]


def send_local(url, instance_id, params):
    # Match the loopback listener to the child on its private socket before each send.
    # HTTPConnection connects directly and never follows a redirect or a proxy.
    endpoint = urlsplit(url)
    if endpoint.scheme != "http" or not ip_address(endpoint.hostname).is_loopback:
        raise ValueError("sending requires a loopback HTTP address")
    with closing(HTTPConnection(endpoint.hostname, endpoint.port, timeout=120)) as conn:
        conn.connect()
        conn.auto_open = False  # Never reconnect between the identity check and the send.

        def request(method, args):
            body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": args})
            conn.request("POST", "/", body, {"Content-Type": "application/json"})
            response = json.load(conn.getresponse())
            if "error" in response:
                raise RuntimeError(f"{method}: {response['error']}")
            return response["result"]

        if request("anvil_metadata", [])["instanceId"] != instance_id:
            raise ValueError("loopback listener is not the Anvil child")
        return request("eth_sendTransaction", params)


@contextmanager
def local_fork(upstream):
    # The IPC path identifies our child even if another process takes the port.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "anvil.ipc"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        local_url = f"http://127.0.0.1:{port}"
        command = [
            binary("anvil"), "--quiet", "--accounts", "2", "--balance", "30",
            "--derivation-path", "m/44'/60'/28'/0/", "--host", "127.0.0.1", "--port", str(port),
            "--ipc", str(path),
            "--fork-url", upstream, "--fork-block-number", str(BLOCK), "--chain-id", "31337",
            "--hardfork", "osaka", "--steps-tracing", "--no-fork-node-info", "--no-bal",
            "--fork-state-by-number", "--no-storage-caching", "--disable-default-create2-deployer",
        ]
        with subprocess.Popen(command, stdout=subprocess.DEVNULL) as node:
            try:
                deadline = time.monotonic() + 120
                while not path.exists():
                    if node.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Anvil did not start the pinned fork")
                    time.sleep(0.1)
                instance_id = ipc_request(path, "anvil_metadata", [])["instanceId"]

                def local_rpc(method, params):
                    if method == "eth_sendTransaction":
                        return send_local(local_url, instance_id, params)
                    return ipc_request(path, method, params)

                yield local_rpc
            finally:
                node.terminate()


def amount_out(amount, reserve_in, reserve_out):
    adjusted = amount * 997
    return adjusted * reserve_out // (reserve_in * 1000 + adjusted)  # PF-4


def reserves(rpc, block):
    # PF-22: one call returns both reserve triples at this specific local block.
    output = rpc("eth_call", [{"to": MULTICALL, "data": reserve_calldata(UNI, SUSHI)}, block])
    return decode_reserves(output)


def weth_balance(rpc, holder, block):
    data = calldata("balanceOf(address)", holder)
    return int(rpc("eth_call", [{"to": WETH, "data": data}, block]), 16)


def gas_savings(previous, gas, baseline, base_fee):
    step = previous - gas
    return {
        "saved_step": step, "saved_total": baseline - gas,
        "step_value_wei": step * base_fee, "step_value_10x_wei": step * base_fee * 10,
    }


def measure(rpc, bytecodes, *, sleep=time.sleep):
    fork = rpc("eth_getBlockByNumber", [hex(BLOCK), False])
    if (fork["hash"] != BLOCK_HASH or int(fork["number"], 16) != BLOCK
            or int(rpc("eth_blockNumber", []), 16) != BLOCK or rpc("eth_chainId", []) != hex(31337)):
        raise ValueError("unexpected fork origin")
    base_fee = int(fork["baseFeePerGas"], 16)
    start_time = int(fork["timestamp"], 16)

    trader, whale = rpc("eth_accounts", [])
    parent_hash = fork["hash"]

    def transact(data, to=None, sender=trader, value=0):
        nonlocal parent_hash
        height = int(rpc("eth_blockNumber", []), 16) + 1
        # Snapshots restore the parent. Pin the same timestamp and base fee on each trial.
        rpc("evm_setNextBlockTimestamp", [start_time + 12 * (height - BLOCK)])
        rpc("anvil_setNextBlockBaseFeePerGas", [hex(base_fee)])
        tx = {
            "from": sender, "data": data, "value": hex(value), "gas": hex(3_000_000),
            "maxFeePerGas": hex(base_fee), "maxPriorityFeePerGas": "0x0", "accessList": [],
        }
        if to is not None:
            tx["to"] = to
        tx_hash = rpc("eth_sendTransaction", [tx])
        deadline = time.monotonic() + 120
        receipt = read_receipt(rpc, tx_hash)
        while receipt is None:
            if time.monotonic() > deadline:
                raise TimeoutError(f"local transaction not mined: {tx_hash}")
            sleep(0.1)
            receipt = read_receipt(rpc, tx_hash)
        if (receipt["status"] != "0x1" or int(receipt["blockNumber"], 16) != height
                or int(receipt["effectiveGasPrice"], 16) != base_fee):
            raise ValueError(f"unexpected local receipt for {tx_hash}: {receipt}")
        header = rpc("eth_getBlockByHash", [receipt["blockHash"], False])
        if (header["hash"] != receipt["blockHash"] or header["parentHash"] != parent_hash
                or header["number"] != receipt["blockNumber"] or header["transactions"] != [tx_hash]
                or int(header["timestamp"], 16) != start_time + 12 * (height - BLOCK)
                or int(header["baseFeePerGas"], 16) != base_fee or header["gasUsed"] != receipt["gasUsed"]):
            raise ValueError(f"unexpected local block for transaction {tx_hash}")
        parent_hash = header["hash"]
        return receipt

    runners = [transact(bytecodes[name])["contractAddress"] for name in NAMES]

    # Leave every holder with positive WETH both before and after its input transfer.
    transact("0xd0e30db0", WETH, value=10 * WAD)
    for runner in runners[1:]:
        transact(calldata("transfer(address,uint256)", runner, 2 * WAD), WETH)
    transact(calldata("approve(address,uint256)", runners[0], 2**256 - 1), WETH)
    transact("0xd0e30db0", WETH, sender=whale, value=5 * WAD)
    _, _, usdc, weth = reserves(rpc, rpc("eth_blockNumber", []))
    whale_out = amount_out(5 * WAD, weth, usdc)
    transact(calldata("transfer(address,uint256)", SUSHI, 5 * WAD), WETH, sender=whale)
    sale = transact(calldata("swap(uint256,uint256,address,bytes)", whale_out, 0, whale, "0x"),
                    SUSHI, sender=whale)
    parent = sale["blockNumber"]
    sale_hash = sale["blockHash"]
    u0, u1, s0, s1 = reserves(rpc, parent)
    middle = amount_out(WAD, u1, u0)
    back = amount_out(middle, s0, s1)
    if back <= WAD:
        raise ValueError("the local sale did not open the expected gap")
    fields = (WAD, middle, back, u0, u1, s0, s1)
    standard = calldata("roundTrip(address,address,address,uint256)", UNI, SUSHI, WETH, WAD)
    quoted = calldata("roundTrip(uint112,uint112,uint112,uint112,uint112,uint112,uint112)", *fields)
    packed = "0x" + b"".join(x.to_bytes(14, "big") for x in fields).hex()
    report = {
        "block": BLOCK, "block_hash": BLOCK_HASH, "base_fee_wei": base_fee,
        "local_parent": int(parent, 16), "whale_usdc_out": whale_out, "reserves": [u0, u1, s0, s1],
        "weth_in": WAD, "usdc_out": middle, "weth_back": back, "variants": [],
    }
    previous = baseline = None
    for name, runner, data in zip(NAMES, runners, (standard, standard, quoted, packed, packed)):
        snapshot = rpc("evm_snapshot", [])
        holder = trader if name == NAMES[0] else runner
        initial = weth_balance(rpc, holder, parent)
        if initial != 2 * WAD:
            raise ValueError(f"{name}: expected the holder to start with 2 WETH")
        receipt = transact(data, runner)
        height = receipt["blockNumber"]
        profit = weth_balance(rpc, holder, height) - initial
        final = reserves(rpc, height)
        if profit != back - WAD or final != [u0 - middle, u1 + WAD, s0 + middle, s1 - back]:
            raise ValueError(f"{name}: WETH received or final pool reserves differ from quote")
        gas = int(receipt["gasUsed"], 16)
        wire = bytes.fromhex(data[2:])
        if name == NAMES[0]:
            baseline = previous = gas
            report["breakdown"] = analyze(rpc, receipt["transactionHash"], receipt)
        report["variants"].append({
            "name": name, "gas": gas, "bytes": len(wire), "calldata_gas": 4 * calldata_tokens(wire),
            "profit_wei": profit, **gas_savings(previous, gas, baseline, base_fee),
        })
        previous = gas
        if not rpc("evm_revert", [snapshot]):
            raise ValueError("failed to restore the post-sale state")
        parent_hash = sale_hash
    return report


def run(offline=False):
    evidence = ROOT / "data" / f"local-{BLOCK}.jsonl.gz"
    if offline:
        with replay(evidence) as (rpc, bytecodes):
            # Pending receipt replies are already recorded. No mining time elapses on replay.
            return measure(rpc, bytecodes, sleep=lambda _: None)

    command = [binary("forge"), "build", "--root", str(ROOT)]
    if os.environ.get("FORK_CACHE_ONLY") == "1":
        command.append("--offline")
    subprocess.run(command, check=True, stdout=sys.stderr)
    bytecodes = {}
    for name in NAMES:
        source = "TwoPoolArb.sol" if name == NAMES[0] else "Variants.sol"
        artifact = json.loads((ROOT / "out" / source / f"{name}.json").read_text())
        bytecodes[name] = artifact["bytecode"]["object"]

    with fork_cache() as upstream, local_fork(upstream) as local:
        with record(evidence, bytecodes, local) as rpc:
            return measure(rpc, bytecodes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="replay saved local RPC evidence using Python alone")
    args = parser.parse_args()
    report = json.dumps(run(args.offline), indent=2) + "\n"
    if not args.offline:
        (ROOT / "data" / "measurement.json").write_text(report)
    print(report, end="")
