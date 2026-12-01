"""Mine the lesson's sibling blocks on Anvil, or replay the saved evidence."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile, mkdtemp

from fork_cache import BLOCK, DATA, cached_endpoint, matches_pinned_header
# PF-103 identifies the two USDC/WETH pairs in the reserve read.
from fork_results import (
    INPUT, MULTICALL, SHOCK, SUSHI, UNI, cached_reserves, check_forge, decode_reserves,
    market_quotes, reserve_calldata,
)
from local_fork import binary, local_anvil, local_request

ROOT = Path(__file__).resolve().parent
WETH = "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2"
RECIPIENT = f"0x{0xFEE27:040x}"
GWEI = 10**9


def save_json(path, value):
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
    Path(stream.name).replace(path)


def send(rpc, sender, data, to=None, value=0):
    transaction = {
        "from": sender, "data": data, "value": hex(value), "gas": hex(2_000_000),
        "maxFeePerGas": hex(10 * GWEI), "maxPriorityFeePerGas": hex(GWEI),
    }
    if to:
        transaction["to"] = to
    return rpc("eth_sendTransaction", transaction)


def approve(arb):
    return f"0x095ea7b3{int(arb, 16):064x}{INPUT:064x}"


def round_trip(share, floor):
    return f"0xe3541a83{INPUT:064x}{share:064x}{floor:064x}"


def check_inclusion(record, parent, statuses):
    """Join independent send results, transactions and receipts to one child."""
    block, hashes, receipts = record["block"], record["sentHashes"], record["receipts"]
    if (block["parentHash"] != parent["hash"]
            or int(block["number"], 16) != int(parent["number"], 16) + 1):
        raise ValueError("Local block does not extend the expected parent")
    if (len(hashes) != len(statuses) or len(set(hashes)) != len(hashes)
            or len(block["transactions"]) != len(hashes) or len(receipts) != len(hashes)):
        raise ValueError("Unexpected number of local transactions or receipts")
    for index, (tx_hash, tx, receipt, status) in enumerate(zip(hashes, block["transactions"], receipts, statuses)):
        if not receipt or receipt["transactionHash"].lower() != tx_hash.lower() or tx["hash"].lower() != tx_hash.lower():
            raise ValueError(f"Receipt or block transaction hash differs from send hash {tx_hash}")
        location = (block["hash"], block["number"], index)
        if any((item["blockHash"], item["blockNumber"], int(item["transactionIndex"], 16)) != location
               for item in (tx, receipt)):
            raise ValueError(f"Transaction or receipt has the wrong block or index for {tx_hash}")
        if (receipt["from"].lower() != tx["from"].lower()
                or (receipt["to"] or "").lower() != (tx["to"] or "").lower() or receipt["status"] != status):
            raise ValueError(f"Unexpected receipt sender, destination or status for {tx_hash}")


def prepare_market(rpc, traders, fork_header, directory):
    records = []

    def confirmed(*args, **kwargs):
        tx_hash = send(rpc, *args, **kwargs)
        rpc("evm_mine")
        parent = records[-1]["block"] if records else fork_header
        height = hex(int(parent["number"], 16) + 1)
        receipt = rpc("eth_getTransactionReceipt", tx_hash)
        record = {"sentHashes": [tx_hash], "receipts": [receipt], "block": rpc("eth_getBlockByNumber", height, True)}
        records.append(record)
        save_json(directory / "setup-blocks.json", records)
        check_inclusion(record, parent, ["0x1"])
        return receipt

    def bytecode(source, contract):
        return json.loads((ROOT / "out" / source / f"{contract}.json").read_text())["bytecode"]["object"]

    alice, bob = traders
    rpc("anvil_setBlockTimestampInterval", 12)
    rpc("anvil_setCoinbase", RECIPIENT)
    rpc("anvil_setBalance", RECIPIENT, "0x1")
    arb = confirmed(alice, bytecode("ProfitBid.sol", "ProfitBid"))["contractAddress"]
    for trader in (alice, bob):
        confirmed(trader, "0xd0e30db0", WETH, SHOCK)
        confirmed(trader, approve(arb), WETH)
    confirmed(alice, bytecode("ProfitBid.t.sol", "OpenGap"), value=SHOCK)
    return records


def check_setup(records, fork_header):
    if not matches_pinned_header(fork_header) or len(records) != 6:
        raise ValueError("Expected six setup blocks on the pinned fork")
    parent = fork_header
    for record in records:
        check_inclusion(record, parent, ["0x1"])
        parent = record["block"]
    arb = records[0]["receipts"][0]["contractAddress"]
    alice, bob = (records[i]["receipts"][0]["from"].lower() for i in (0, 3))
    if alice == bob or not arb or not records[5]["receipts"][0]["contractAddress"]:
        raise ValueError("Missing a setup actor or deployment")
    expected = (
        (alice, None, None, 0), (alice, WETH, "0xd0e30db0", SHOCK), (alice, WETH, approve(arb), 0),
        (bob, WETH, "0xd0e30db0", SHOCK), (bob, WETH, approve(arb), 0), (alice, None, None, SHOCK),
    )
    for record, (sender, to, data, value) in zip(records, expected):
        tx, = record["block"]["transactions"]
        if (tx["from"].lower() != sender or (tx["to"] or "").lower() != (to or "").lower()
                or int(tx["value"], 16) != value or tx["input"] == "0x"
                or (data is not None and tx["input"].lower() != data)):
            raise ValueError("Setup transaction differs from the prescribed market setup")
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
    return priority, after - before - priority


def collect_child(rpc, arb, parent, bids, floor):
    snapshot = rpc("evm_snapshot")
    try:
        before = int(rpc("eth_getBalance", RECIPIENT, parent["number"]), 16)
        rpc("evm_setNextBlockTimestamp", int(parent["timestamp"], 16) + 12)
        rpc("anvil_setNextBlockBaseFeePerGas", hex(GWEI))
        hashes = [send(rpc, trader, round_trip(share, floor), arb) for trader, share in bids]
        rpc("evm_mine")
        child = hex(int(parent["number"], 16) + 1)
        block = rpc("eth_getBlockByNumber", child, True)
        receipts = sorted(rpc("eth_getBlockReceipts", child), key=lambda item: int(item["transactionIndex"], 16))
        after = int(rpc("eth_getBalance", RECIPIENT, child), 16)
        return {"sentHashes": hashes, "block": block, "receipts": receipts, "balanceBefore": before, "balanceAfter": after}
    finally:
        if not rpc("evm_revert", snapshot):
            raise RuntimeError("Failed to restore the common parent")


def check_child(record, parent, bids, floor, expected_statuses, expected_payment, arb):
    check_inclusion(record, parent, expected_statuses)
    block, receipts = record["block"], record["receipts"]
    if (record["balanceBefore"] <= 0 or block["miner"].lower() != RECIPIENT
            or int(block["baseFeePerGas"], 16) != GWEI
            or int(block["timestamp"], 16) != int(parent["timestamp"], 16) + 12):
        raise ValueError("Unexpected measured block conditions")
    for tx, receipt, (sender, share) in zip(block["transactions"], receipts, bids, strict=True):
        if (tx["from"].lower() != sender.lower() or tx["to"].lower() != arb.lower()
                or tx["input"].lower() != round_trip(share, floor) or int(tx["value"], 16) != 0
                or int(receipt["effectiveGasPrice"], 16) != 2 * GWEI):
            raise ValueError("Unexpected trade, floor, sender or tip in measured child")
    priority, remainder = account_block(block, receipts, record["balanceBefore"], record["balanceAfter"])
    if remainder != expected_payment:
        raise ValueError(f"Expected {expected_payment} wei paid directly, measured {remainder}")
    return [int(receipt["gasUsed"], 16) for receipt in receipts], priority, remainder


def scenarios(setup, gross):
    alice, bob = (setup[i]["receipts"][0]["from"] for i in (0, 3))
    for bids in (((bob, 0), (alice, 2500)), ((alice, 2500), (bob, 7500)), ((bob, 7500), (alice, 2500))):
        yield bids, 0, ["0x1", "0x0"], gross * bids[0][1] // 10_000
    paid = gross * 7500 // 10_000
    kept = gross - paid
    yield ((bob, 7500),), kept, ["0x1"], paid
    yield ((bob, 7500),), kept + 1, ["0x0"], 0


def report(fork, setup, orders, floors, reserves, forge_output):
    arb = check_setup(setup, fork)
    parent = setup[-1]["block"]
    if (fork["recipientCode"] != "0x" or len(orders) != 3 or len(floors) != 2
            or len({record["balanceBefore"] for record in orders + floors}) != 1):
        raise ValueError("Expected five sibling measurements with the same funded recipient")
    quotes = market_quotes(reserves)
    check_forge(forge_output, quotes)
    gross = quotes["gross"]
    print(f"Fork {BLOCK} {fork['hash']}, local parent {int(parent['number'], 16)}, gross {gross} WETH wei")
    print(f"Return on {INPUT} WETH wei: untouched {quotes['untouched']}, after winner {quotes['second']}")
    print("first bid | win gas | lose gas |  balance delta wei |    priority wei |      remainder wei | kept WETH wei")
    winning_gas = []
    for record, (bids, floor, statuses, payment) in zip(orders + floors, scenarios(setup, gross), strict=True):
        gas, priority, remainder = check_child(record, parent, bids, floor, statuses, payment, arb)
        if len(bids) == 2:
            winning_gas.append(gas[0])
            delta = record["balanceAfter"] - record["balanceBefore"]
            print(f"{bids[0][1]:5} bps | {gas[0]:6} | {gas[1]:6} | {delta:18} | {priority:15} | "
                  f"{remainder:18} | {gross - remainder}")
        else:
            print(f"Bob alone, floor {floor}: status {statuses[0]}, {gas[0]} gas, "
                  f"{priority} wei in tips, {remainder} wei paid directly")
    if winning_gas[2] <= winning_gas[0]:
        raise ValueError("Expected higher gas for Bob's paying bid")
    print(f"Added gas, 7500 vs 0 bps, same sender: {winning_gas[2] - winning_gas[0]}")
    print(f"Break-even input {quotes['break_even_input']} and one wei less: "
          f"{quotes['break_even_middle']} micro-USDC, {quotes['break_even_return']} WETH wei returned")
    print("Forge: seven passed, including Alice's floor rollback and the break-even / one-wei cases.")


def replay(directory):
    def read(name):
        return json.loads((directory / name).read_text())
    report(read("fork.json"), read("setup-blocks.json"), read("local-blocks.json"), read("floor-blocks.json"),
           cached_reserves(directory / f"mainnet-{BLOCK}.json"), (directory / "forge.txt").read_text())


def run_online():
    DATA.mkdir(exist_ok=True)
    directory = Path(mkdtemp(prefix="capture-", dir=DATA))
    requests = Counter()
    try:
        with cached_endpoint(False, requests=requests) as endpoint:
            command = [binary("forge"), "test", "--offline", "--color", "never", "-j1", "-vv", "--no-storage-caching"]
            with (directory / "forge.txt").open("w") as output:
                result = subprocess.run(command, cwd=ROOT, env={**os.environ, "FORK_RPC_URL": endpoint}, stdout=output)
            if result.returncode:
                raise RuntimeError(f"Forge tests failed. See {directory / 'forge.txt'}")
            forge_output = (directory / "forge.txt").read_text()
            query = {"to": MULTICALL, "data": reserve_calldata()}
            reserves = decode_reserves(local_request(endpoint, (), "eth_call", query, hex(BLOCK)))
            with local_anvil(endpoint) as rpc:
                origin = rpc("eth_getBlockByNumber", hex(BLOCK), False)
                fork = {key: origin[key] for key in ("number", "hash")}
                setup = prepare_market(rpc, rpc("eth_accounts"), fork, directory)
                arb = check_setup(setup, fork)
                parent = setup[-1]["block"]
                fork["recipientCode"] = rpc("eth_getCode", RECIPIENT, parent["number"])
                save_json(directory / "fork.json", fork)
                orders, floors = [], []
                for bids, floor, _, _ in scenarios(setup, market_quotes(reserves)["gross"]):
                    record = collect_child(rpc, arb, parent, bids, floor)
                    group, name = (orders, "local-blocks.json") if len(bids) == 2 else (floors, "floor-blocks.json")
                    group.append(record)
                    save_json(directory / name, group)
        if cached_reserves(DATA / f"mainnet-{BLOCK}.json") != reserves:
            raise ValueError("Saved Multicall3 results differ from the online reserve read")
        report(fork, setup, orders, floors, reserves, forge_output)
    except Exception:
        print(f"Evidence from this attempt: {directory}", file=sys.stderr)
        raise
    finally:
        print(f"Public HTTP requests (including retries): {requests.total()}", file=sys.stderr)
    # Keep a previous capture readable until this run has passed its checks.
    # A stopped publication leaves a marker that the file-only replay rejects.
    save_json(DATA / "fork.json", {"publishing": directory.name})
    for name in ("setup-blocks.json", "local-blocks.json", "floor-blocks.json", "forge.txt", "fork.json"):
        (directory / name).replace(DATA / name)
    directory.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="rebuild results from data/ with Python alone")
    if parser.parse_args().offline:
        replay(DATA)
    else:
        run_online()


if __name__ == "__main__":
    main()
