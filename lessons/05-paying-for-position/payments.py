#!/usr/bin/env python3
"""Lesson 5: compare fee recipient balances, priority fees and transaction position.

Reconcile the balance change at each fee recipient with the block and its
receipts. Count zero-priority-fee transactions by position within each block.

Read-only: eth_blockNumber, eth_getBlockByNumber, eth_getBlockReceipts, eth_call.
Protocol facts are in docs/protocol-facts.md.
"""

import argparse
import os
from collections import Counter
from pathlib import Path

from report import TOP_POSITIONS, WEI, eth, position_stats, print_report, share
from rpc_evidence import Rpc

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
DEFAULT_STATE_RPC_URL = "https://rpc.mevblocker.io/archive"
DATA = Path(__file__).resolve().parent / "data"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22


def balances_at(rpc, block_hash, addresses):
    """Read adjacent blocks' recipients together at their shared state (PF-22)."""
    addresses = sorted(addresses)
    # aggregate3 wraps each getEthBalance(address) call. Its arguments take
    # six ABI words per call, including the padded 36 bytes of calldata.
    def word(number):
        return f"{number:064x}"

    offsets = []
    calls = []
    for address in addresses:
        offsets.append(word(32 * len(addresses) + 192 * len(calls)))
        payload = "4d2301cc" + word(int(address, 16))
        call = word(int(MULTICALL3, 16)) + word(0) + word(96) + word(36)
        calls.append(call + payload.ljust(128, "0"))
    data = "0x82ad56cb" + word(32) + word(len(calls)) + "".join(offsets + calls)
    reply = rpc.call("eth_call", [{"to": MULTICALL3, "data": data}, {"blockHash": block_hash}])
    # With allowFailure=false every result must be (true, one uint256).
    raw = bytes.fromhex(reply[2:])
    words = [int.from_bytes(raw[i : i + 32], "big") for i in range(0, len(raw), 32)]
    if words[:2] != [32, len(calls)] or len(raw) != 32 * (2 + 5 * len(calls)):
        raise ValueError(f"incomplete balance batch at {block_hash}")
    balances = {}
    for index, address in enumerate(addresses):
        start = 2 + len(calls) + 4 * index
        if words[2 + index] != (start - 2) * 32 or words[start : start + 3] != [1, 64, 32]:
            raise ValueError(f"invalid balance result at {block_hash}")
        balances[address] = words[start + 3]
    return balances


def read_window(rpc, first, last, *, state_rpc=None):
    """Recheck every header, balance batch and receipt from the selected provider(s)."""
    if state_rpc is None:
        state_rpc = rpc
    blocks = []
    recipients = {}
    for number in range(first, last + 1):
        block = rpc.call("eth_getBlockByNumber", [hex(number), True])
        if not block or int(block["number"], 16) != number:
            raise ValueError(f"missing block {number}")
        if blocks and block["parentHash"] != blocks[-1]["hash"]:
            raise ValueError(f"block {number} does not follow the previous block")
        blocks.append(block)
        for state in (block["parentHash"], block["hash"]):
            recipients.setdefault(state, set()).add(block["miner"].lower())
    balances = {state: balances_at(state_rpc, state, addresses) for state, addresses in recipients.items()}

    for block in blocks:
        receipts = rpc.call("eth_getBlockReceipts", [block["number"]])
        check_receipts(block, receipts)
        address = block["miner"].lower()
        before = balances[block["parentHash"]][address]
        after = balances[block["hash"]][address]
        yield block, receipts, before, after


def check_receipts(block, receipts):
    """Match each receipt to the transaction at its position in the block."""
    transactions = block["transactions"]
    number = int(block["number"], 16)
    if receipts is None or len(receipts) != len(transactions):
        raise ValueError(f"incomplete receipts for block {number}")
    # RPC servers need not return the receipts in transaction order.
    ordered = sorted(receipts, key=lambda receipt: int(receipt["transactionIndex"], 16))
    for index, (tx, receipt) in enumerate(zip(transactions, ordered)):
        if (int(tx["transactionIndex"], 16) != index or int(receipt["transactionIndex"], 16) != index
                or tx["blockHash"] != block["hash"] or receipt["blockHash"] != block["hash"]
                or tx["hash"] != receipt["transactionHash"] or tx["from"].lower() != receipt["from"].lower()):
            raise ValueError(f"transaction or receipt does not match position {index} in block {number}")


def account_block(block, receipts, balance_before, balance_after):
    """Reconcile the fee recipient's balance across one block, in integer wei.

    Remove priority fees and withdrawals from the balance change. Add back
    the recipient's transaction fees (PF-6) and successful top-level value
    sent to other addresses (PF-123). The residual is net unclassified flow.
    """
    recipient = block["miner"].lower()
    base_fee = int(block["baseFeePerGas"], 16)
    receipt_by_hash = {receipt["transactionHash"]: receipt for receipt in receipts}

    transactions = []
    sent_to = Counter()
    gas_total = blob_burned = priority_total = recipient_fees = 0
    blob_count = recipient_blob_count = 0
    for tx in block["transactions"]:
        receipt = receipt_by_hash[tx["hash"]]
        gas_used = int(receipt["gasUsed"], 16)
        price = int(receipt["effectiveGasPrice"], 16)
        if price < base_fee:
            raise ValueError("effective gas price below base fee")
        priority = gas_used * (price - base_fee)
        blob_fee = 0
        if tx.get("type") == "0x3" or receipt.get("blobGasUsed") is not None:
            blob_gas = int(receipt["blobGasUsed"], 16)
            blob_fee = blob_gas * int(receipt["blobGasPrice"], 16)
            if blob_gas > 0:
                blob_count += 1
                recipient_blob_count += tx["from"].lower() == recipient
        gas_total += gas_used
        blob_burned += blob_fee
        priority_total += priority
        if tx["from"].lower() == recipient:
            recipient_fees += gas_used * price + blob_fee
            value = int(tx["value"], 16)
            if value and int(receipt["status"], 16) == 1:
                destination = (tx["to"] or receipt["contractAddress"]).lower()
                if destination != recipient:
                    sent_to[destination] += value
        transactions.append(
            {
                "from": tx["from"].lower(),
                "gas_used": gas_used,
                "priority": priority,
                "priority_per_gas": price - base_fee,
            }
        )

    if gas_total != int(block["gasUsed"], 16):
        raise ValueError("receipt gas total does not match the block")

    # PF-10: a withdrawal amount is in gwei.
    withdrawn = sum(
        int(w["amount"], 16) * 10**9
        for w in block.get("withdrawals", [])
        if w["address"].lower() == recipient
    )
    passed_on = sum(sent_to.values())
    residual = balance_after - balance_before - priority_total - withdrawn + recipient_fees + passed_on

    return {
        "number": int(block["number"], 16),
        "recipient": recipient,
        "timestamp": int(block["timestamp"], 16),
        "balance_change": balance_after - balance_before,
        "withdrawn": withdrawn,
        "recipient_fees": recipient_fees,
        "blob_count": blob_count,
        "recipient_blob_count": recipient_blob_count,
        "label": printable(bytes.fromhex(block["extraData"][2:])),
        "transactions": transactions,
        "burned": gas_total * base_fee + blob_burned,
        "blob_burned": blob_burned,
        "priority": priority_total,
        "residual": residual,
        "direct": residual,  # Original account_block key for the same net residual.
        "passed_on": passed_on,
        "sent_to": sent_to,
    }


def printable(raw):
    """The block's extraData as text, with anything unprintable replaced."""
    text = raw.decode("utf-8", errors="replace")
    return "".join(ch if ch.isprintable() and ch != "\ufffd" else "?" for ch in text).strip()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=60, help="window length (default: 60)")
    parser.add_argument("--to-block", type=int, help="last block (default: latest minus 2)")
    parser.add_argument("--offline", action="store_true", help="read recorded RPC responses only")
    parser.add_argument("--check-finalized", action="store_true", help="require a finalized head covering the window")
    parser.add_argument("--figure", type=Path, help="write the SVG computed from this window")
    args = parser.parse_args(argv)
    if args.blocks < 1:
        parser.error("--blocks must be positive")

    url = os.environ.get("RPC_URL", DEFAULT_RPC_URL)
    last = args.to_block
    if last is None:
        head_rpc = Rpc(url, DATA / "head-rpc", offline=args.offline)
        last = int(head_rpc.call("eth_blockNumber", []), 16) - 2
    first = last - args.blocks + 1
    if first < 0:
        parser.error("the window starts before block zero")

    directory = DATA / f"{first}-{last}" / "rpc"
    rpc = Rpc(url, directory, offline=args.offline)
    state_url = os.environ.get("STATE_RPC_URL", os.environ.get("RPC_URL", DEFAULT_STATE_RPC_URL))
    state_rpc = Rpc(state_url, directory, offline=args.offline)
    blocks = [account_block(*row) for row in read_window(rpc, first, last, state_rpc=state_rpc)]
    if args.check_finalized:
        finalized = rpc.call("eth_getBlockByNumber", ["finalized", False])
        if not finalized or int(finalized["number"], 16) < last:
            raise ValueError(f"finalized head does not cover block {last}")
    print_report(blocks, args.figure)


if __name__ == "__main__":
    main()
