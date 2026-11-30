"""Measure five transactions on a private Anvil fork. Run from any directory."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time

from breakdown import analyze, calldata_tokens
from fork_cache import BLOCK, BLOCK_HASH, fork_cache

ROOT = Path(__file__).resolve().parent
# Token address (PF-1), pair addresses (PF-103) and reserve order (PF-3).
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
UNI = "0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc"
SUSHI = "0x397FF1542f962076d0BFE58eA045FfA2d347ACa0"
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
TRADER = "0x00000000000000000000000000000000000a11ce"
WHALE = "0x000000000000000000000000000000000000cafe"
WAD = 10**18
NAMES = ("TwoPoolArb", "PrefundedArb", "QuotedArb", "PackedArb", "AssemblyArb")


def binary(name):
    return shutil.which(name) or str(Path.home() / ".foundry" / "bin" / name)


def cast(*args):
    return subprocess.check_output([binary("cast"), *map(str, args)], text=True).strip()


def calldata(signature, *args):
    return cast("calldata", signature, *args)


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


@contextmanager
def local_fork(upstream):
    # Mutating requests go only to this child process's private Unix socket.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "anvil.ipc"
        command = [
            binary("anvil"), "--quiet", "--accounts", "0", "--port", "0", "--ipc", str(path),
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
                yield lambda method, params: ipc_request(path, method, params)
            finally:
                node.terminate()


def amount_out(amount, reserve_in, reserve_out):
    adjusted = amount * 997
    return adjusted * reserve_out // (reserve_in * 1000 + adjusted)  # PF-4


def reserves(rpc, block):
    # PF-22: one call returns both reserve triples at this specific local block.
    calls = f"[({UNI},false,0x0902f1ac),({SUSHI},false,0x0902f1ac)]"
    data = calldata("aggregate3((address,bool,bytes)[])", calls)
    output = rpc("eth_call", [{"to": MULTICALL, "data": data}, block])
    decoded = json.loads(cast("decode-abi", "--json", "f()((bool,bytes)[])", output))
    pairs = decoded["data"][0] if isinstance(decoded, dict) else decoded[0]
    amounts = []
    for ok, encoded in pairs:
        if not ok or len(encoded) != 2 + 3 * 64:
            raise ValueError("invalid getReserves result")
        amounts.extend((int(encoded[2:66], 16), int(encoded[66:130], 16)))
    return amounts


def weth_balance(rpc, holder, block):
    data = calldata("balanceOf(address)", holder)
    return int(rpc("eth_call", [{"to": WETH, "data": data}, block]), 16)


def gas_savings(previous, gas, baseline, base_fee):
    step = previous - gas
    return {
        "saved_step": step, "saved_total": baseline - gas,
        "step_value_wei": step * base_fee, "step_value_10x_wei": step * base_fee * 10,
    }


def measure(rpc):
    fork = rpc("eth_getBlockByNumber", [hex(BLOCK), False])
    if fork["hash"] != BLOCK_HASH or int(rpc("eth_blockNumber", []), 16) != BLOCK:
        raise ValueError("unexpected fork origin")
    base_fee = int(fork["baseFeePerGas"], 16)
    start_time = int(fork["timestamp"], 16)

    def transact(data, to=None, sender=TRADER, value=0):
        height = int(rpc("eth_blockNumber", []), 16) + 1
        # Snapshots restore the parent. Pin the same timestamp and base fee on each trial.
        rpc("evm_setNextBlockTimestamp", [start_time + 12 * (height - BLOCK)])
        rpc("anvil_setNextBlockBaseFeePerGas", [hex(base_fee)])
        tx = {
            "from": sender, "data": data, "value": hex(value), "gas": hex(3_000_000),
            "maxFeePerGas": hex(base_fee), "maxPriorityFeePerGas": "0x0",
        }
        if to is not None:
            tx["to"] = to
        tx_hash = rpc("eth_sendTransaction", [tx])
        deadline = time.monotonic() + 120
        receipt = rpc("eth_getTransactionReceipt", [tx_hash])
        while receipt is None:
            if time.monotonic() > deadline:
                raise TimeoutError(f"local transaction not mined: {tx_hash}")
            time.sleep(0.1)
            receipt = rpc("eth_getTransactionReceipt", [tx_hash])
        if (receipt["status"] != "0x1" or int(receipt["blockNumber"], 16) != height
                or int(receipt["effectiveGasPrice"], 16) != base_fee):
            raise ValueError(f"unexpected local receipt for {tx_hash}: {receipt}")
        return receipt

    for sender in (TRADER, WHALE):
        rpc("anvil_impersonateAccount", [sender])
        rpc("anvil_setBalance", [sender, hex(30 * WAD)])
    runners = []
    for name in NAMES:
        source = "TwoPoolArb.sol" if name == NAMES[0] else "Variants.sol"
        artifact = json.loads((ROOT / "out" / source / f"{name}.json").read_text())
        runners.append(transact(artifact["bytecode"]["object"])["contractAddress"])

    # Leave every holder with positive WETH both before and after its input transfer.
    transact("0xd0e30db0", WETH, value=10 * WAD)
    for runner in runners[1:]:
        transact(calldata("transfer(address,uint256)", runner, 2 * WAD), WETH)
    transact(calldata("approve(address,uint256)", runners[0], 2**256 - 1), WETH)
    transact("0xd0e30db0", WETH, sender=WHALE, value=5 * WAD)
    _, _, usdc, weth = reserves(rpc, rpc("eth_blockNumber", []))
    whale_out = amount_out(5 * WAD, weth, usdc)
    transact(calldata("transfer(address,uint256)", SUSHI, 5 * WAD), WETH, sender=WHALE)
    sale = transact(calldata("swap(uint256,uint256,address,bytes)", whale_out, 0, WHALE, "0x"),
                    SUSHI, sender=WHALE)
    parent = sale["blockNumber"]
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
        holder = TRADER if name == NAMES[0] else runner
        initial = weth_balance(rpc, holder, parent)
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
            report["breakdown"] = analyze(rpc, receipt["transactionHash"])
        report["variants"].append({
            "name": name, "gas": gas, "bytes": len(wire), "calldata_gas": 4 * calldata_tokens(wire),
            "profit_wei": profit, **gas_savings(previous, gas, baseline, base_fee),
        })
        previous = gas
        if not rpc("evm_revert", [snapshot]):
            raise ValueError("failed to restore the post-sale state")
    return report


if __name__ == "__main__":
    command = [binary("forge"), "build", "--root", str(ROOT)]
    if os.environ.get("FORK_CACHE_ONLY") == "1":
        command.append("--offline")
    subprocess.run(command, check=True)
    with fork_cache() as upstream, local_fork(upstream) as local:
        result = measure(local)
    output = ROOT / "data" / "measurement.json"
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(output.read_text(), end="")
