"""Mine sibling blocks on a private Anvil fork and account for their fee recipient."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from fork_cache import BLOCK, BLOCK_HASH, DATA, cached_endpoint

ROOT = Path(__file__).resolve().parent
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
# PF-103 identifies the two USDC/WETH pairs.
UNI = "0xB4e16d0168e52d35CaCD2c6185b44281Ec28C9Dc"
SUSHI = "0x397FF1542f962076d0BFE58eA045FfA2d347ACa0"
MULTICALL = "0xcA11bde05977b3631167028862bE2a173976CA11"
ALICE, BOB, RECIPIENT = (f"0x{number:040x}" for number in (0x270001, 0x270002, 0xFEE27))
ETH = 10**18
INPUT = 44 * ETH // 10
SHOCK = 5 * ETH
GWEI = 10**9


def binary(name):
    return shutil.which(name) or str(Path.home() / ".foundry/bin" / name)


def cast(*args):
    return subprocess.check_output([binary("cast"), *args], cwd=ROOT, text=True).strip()


def reserves_at_fork(endpoint):
    reads = f"[({UNI},false,0x0902f1ac),({SUSHI},false,0x0902f1ac)]"
    (results,) = json.loads(cast(
        "call", "--json", "--rpc-url", endpoint, "--block", str(BLOCK), MULTICALL,
        "aggregate3((address,bool,bytes)[])((bool,bytes)[])", reads,
    ))
    return [(int(data[2:66], 16), int(data[66:130], 16)) for success, data in results if success]


def quote_after_sale(reserves):
    def out(amount, reserve_in, reserve_out):
        return amount * 997 * reserve_out // (reserve_in * 1000 + amount * 997)

    (uni_usdc, uni_weth), (sushi_usdc, sushi_weth) = reserves
    sold = out(SHOCK, sushi_weth, sushi_usdc)
    middle = out(INPUT, uni_weth, uni_usdc)
    return out(middle, sushi_usdc - sold, sushi_weth + SHOCK) - INPUT


@contextmanager
def local_anvil(endpoint):
    with tempfile.TemporaryDirectory() as directory:
        ipc = Path(directory) / "lesson.ipc"
        command = [
            binary("anvil"), "--quiet", "--ipc", str(ipc), "--host", "127.0.0.1", "--port", "0",
            "--accounts", "0", "--chain-id", "31337", "--hardfork", "prague", "--order", "fifo", "--no-mining",
            "--fork-url", endpoint, "--fork-block-number", str(BLOCK), "--no-storage-caching",
            "--no-fork-node-info", "--no-bal",
        ]
        process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 60
            while not ipc.exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Anvil did not open its local socket")
                time.sleep(0.1)

            def rpc(method, *params):
                return json.loads(cast("rpc", "--rpc-url", str(ipc), "--raw", method, json.dumps(params)))

            if rpc("eth_chainId") != hex(31337) or rpc("eth_blockNumber") != hex(BLOCK):
                raise RuntimeError("Unexpected local chain or fork height")
            if rpc("eth_getBlockByNumber", hex(BLOCK), False)["hash"] != BLOCK_HASH:
                raise RuntimeError("The fork header differs from the pinned mainnet block")
            yield rpc
        finally:
            process.terminate()
            process.wait(timeout=15)


def send(rpc, sender, data, to=None, value=0):
    transaction = {
        "from": sender, "data": data, "value": hex(value), "gas": hex(2_000_000),
        "maxFeePerGas": hex(10 * GWEI), "maxPriorityFeePerGas": hex(GWEI),
    }
    if to:
        transaction["to"] = to
    return rpc("eth_sendTransaction", transaction)


def prepare_market(rpc):
    def confirmed(*args, **kwargs):
        tx_hash = send(rpc, *args, **kwargs)
        rpc("evm_mine")
        receipt = rpc("eth_getTransactionReceipt", tx_hash)
        if not receipt or receipt["status"] != "0x1":
            raise RuntimeError(f"Local market setup transaction failed: {tx_hash}")
        if receipt.get("transactionHash", "").lower() != tx_hash.lower():
            raise RuntimeError(f"Local market setup receipt hash differs from the requested hash: {tx_hash}")
        return receipt

    def bytecode(source, contract):
        return json.loads((ROOT / "out" / source / f"{contract}.json").read_text())["bytecode"]["object"]

    rpc("anvil_setBlockTimestampInterval", 12)
    rpc("anvil_setCoinbase", RECIPIENT)
    rpc("anvil_setBalance", RECIPIENT, "0x1")
    for trader in (ALICE, BOB):
        rpc("anvil_setBalance", trader, hex(20 * ETH))
        rpc("anvil_impersonateAccount", trader)
    arb = confirmed(ALICE, bytecode("ProfitBid.sol", "ProfitBid"))["contractAddress"]
    for trader in (ALICE, BOB):
        confirmed(trader, cast("calldata", "deposit()"), WETH, SHOCK)
        confirmed(trader, cast("calldata", "approve(address,uint256)", arb, str(INPUT)), WETH)
    confirmed(ALICE, bytecode("ProfitBid.t.sol", "OpenGap"), value=SHOCK)
    return arb


def account_block(block, receipts, before, after):
    """Recover the direct payment for a block with no recipient debit or withdrawal."""
    base = int(block["baseFeePerGas"], 16)
    recipient = block["miner"].lower()
    priority = sum(
        int(receipt["gasUsed"], 16) * (int(receipt["effectiveGasPrice"], 16) - base)
        for receipt in receipts
    )
    if any(item["from"].lower() == recipient for item in receipts):
        raise ValueError("The recipient sent a transaction in the measured block")
    if any(item["address"].lower() == recipient for item in block.get("withdrawals", [])):
        raise ValueError("The recipient received a withdrawal in the measured block")
    delta = after - before
    return priority, delta - priority


def measure(rpc, arb, parent, bids, floor, expected_statuses, expected_payment):
    snapshot = rpc("evm_snapshot")
    parent_tag = parent["number"]
    child_tag = hex(int(parent_tag, 16) + 1)
    before = int(rpc("eth_getBalance", RECIPIENT, parent_tag), 16)
    assert before > 0
    rpc("evm_setNextBlockTimestamp", int(parent["timestamp"], 16) + 12)
    rpc("anvil_setNextBlockBaseFeePerGas", hex(GWEI))
    hashes = []
    for trader, share in bids:
        data = cast("calldata", "roundTrip(uint256,uint256,uint256)", str(INPUT), str(share), str(floor))
        hashes.append(send(rpc, trader, data, arb))
    rpc("evm_mine")
    block = rpc("eth_getBlockByNumber", child_tag, True)
    receipts = sorted(rpc("eth_getBlockReceipts", child_tag), key=lambda item: int(item["transactionIndex"], 16))
    after = int(rpc("eth_getBalance", RECIPIENT, child_tag), 16)

    assert block["parentHash"] == parent["hash"] and block["miner"].lower() == RECIPIENT
    assert int(block["baseFeePerGas"], 16) == GWEI
    assert int(block["timestamp"], 16) == int(parent["timestamp"], 16) + 12
    assert [tx["hash"] for tx in block["transactions"]] == hashes == [item["transactionHash"] for item in receipts]
    assert [item["status"] for item in receipts] == expected_statuses
    assert all(item["blockHash"] == block["hash"] for item in receipts)
    assert all(int(item["effectiveGasPrice"], 16) - int(block["baseFeePerGas"], 16) == GWEI for item in receipts)
    priority, remainder = account_block(block, receipts, before, after)
    assert remainder == expected_payment
    gas = [int(item["gasUsed"], 16) for item in receipts]
    if len(receipts) == 2:
        print(f"{bids[0][1]:5} bps | {gas[0]:6} | {gas[1]:6} | {after - before:18} | {priority:15} | {remainder:18}")
    else:
        print(f"Bob alone, floor {floor}: status {receipts[0]['status']}, {gas[0]} gas, "
              f"{priority} wei in tips, {remainder} wei paid directly")
    if not rpc("evm_revert", snapshot):
        raise RuntimeError("Failed to restore the common parent")
    return {"block": block, "receipts": receipts, "balanceBefore": before, "balanceAfter": after}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="use only the saved public reads and installed compiler")
    args = parser.parse_args()
    with cached_endpoint(args.offline) as endpoint:
        test_command = [binary("forge"), "test", "-j1", "-vv", "--no-storage-caching"]
        if args.offline:
            test_command.append("--offline")
        subprocess.run(test_command, cwd=ROOT, env={**os.environ, "FORK_RPC_URL": endpoint}, check=True)
        gross = quote_after_sale(reserves_at_fork(endpoint))
        with local_anvil(endpoint) as rpc:
            arb = prepare_market(rpc)
            parent = rpc("eth_getBlockByNumber", rpc("eth_blockNumber"), False)
            assert rpc("eth_getCode", RECIPIENT, parent["number"]) == "0x"
            print(f"Fork {BLOCK}, local parent {int(parent['number'], 16)}, gross {gross} WETH wei")
            print("first bid | win gas | lose gas |  balance delta wei |    priority wei |      remainder wei")
            records = []
            orders = (
                ((BOB, 0), (ALICE, 2500)),
                ((ALICE, 2500), (BOB, 7500)),
                ((BOB, 7500), (ALICE, 2500)),
            )
            for bids in orders:
                payment = gross * bids[0][1] // 10_000
                records.append(measure(rpc, arb, parent, bids, 0, ["0x1", "0x0"], payment))
            gas = [int(record["receipts"][0]["gasUsed"], 16) for record in records]
            assert gas[2] > gas[0]
            print(f"Added gas, 7500 vs 0 bps, same sender: {gas[2] - gas[0]}")
            (DATA / "local-blocks.json").write_text(json.dumps(records, indent=2) + "\n")

            paid = gross * 7500 // 10_000
            kept = gross - paid
            floor_records = []
            for floor, status, payment in ((kept, "0x1", paid), (kept + 1, "0x0", 0)):
                floor_records.append(measure(rpc, arb, parent, ((BOB, 7500),), floor, [status], payment))
            (DATA / "floor-blocks.json").write_text(json.dumps(floor_records, indent=2) + "\n")


if __name__ == "__main__":
    main()
