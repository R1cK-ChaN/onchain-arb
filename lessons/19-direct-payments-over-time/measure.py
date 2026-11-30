"""Measure execution blocks with the balance method from lesson 5."""

import re


MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22
AGGREGATE3 = "0x82ad56cb"
GET_ETH_BALANCE = "4d2301cc"  # getEthBalance(address)


def printable(extra_data):
    raw = bytes.fromhex(extra_data.removeprefix("0x"))
    text = raw.decode("utf-8", errors="replace")
    return "".join(ch if ch.isprintable() and ch != "\ufffd" else "?" for ch in text).strip()


def account_block(block, receipts, before, after):
    """Reconcile the recipient's two balances. All amounts are integer wei."""
    number = int(block["number"], 16)
    recipient = block["miner"].lower()
    base_fee = int(block["baseFeePerGas"], 16)
    transactions = block["transactions"]
    by_hash = {receipt["transactionHash"]: receipt for receipt in receipts}
    if (len(by_hash) != len(receipts) or len(by_hash) != len(transactions)
            or by_hash.keys() != {tx["hash"] for tx in transactions}):
        raise ValueError("receipt set does not match the block transactions")

    gas_total = blob_gas_total = 0
    blob_burned = priority = recipient_spent = 0
    for tx in transactions:
        receipt = by_hash[tx["hash"]]
        if receipt["blockHash"] != block["hash"] or int(receipt["blockNumber"], 16) != number:
            raise ValueError("receipt belongs to another block")
        gas = int(receipt["gasUsed"], 16)
        price = int(receipt["effectiveGasPrice"], 16)
        if price < base_fee:
            raise ValueError("effective gas price below base fee")
        gas_total += gas
        priority += gas * (price - base_fee)  # PF-6
        blob_fee = 0
        if tx.get("type") == "0x3" or receipt.get("blobGasUsed") is not None:
            blob_gas = int(receipt["blobGasUsed"], 16)
            blob_gas_total += blob_gas
            blob_fee = blob_gas * int(receipt["blobGasPrice"], 16)
            blob_burned += blob_fee
        if tx["from"].lower() == recipient:
            recipient_spent += gas * price + blob_fee
            status = int(receipt["status"], 16)
            if status not in (0, 1):
                raise ValueError("unknown receipt status")
            if status == 1 and (tx["to"] or "").lower() != recipient:  # PF-123
                recipient_spent += int(tx["value"], 16)
    if gas_total != int(block["gasUsed"], 16):
        raise ValueError("receipt gas total does not match the block")
    header_blob_gas = block.get("blobGasUsed")
    if blob_gas_total != (0 if header_blob_gas is None else int(header_blob_gas, 16)):
        raise ValueError("receipt blob gas total does not match the block")

    withdrawn = sum(
        int(w["amount"], 16) * 10**9
        for w in block["withdrawals"] if w["address"].lower() == recipient
    )  # PF-10
    return {
        "status": "ok",
        "number": number,
        "hash": block["hash"],
        "parent_hash": block["parentHash"],
        "timestamp": int(block["timestamp"], 16),
        "recipient": recipient,
        "label": printable(block["extraData"]),
        "extra_data": block["extraData"],
        "transactions": len(transactions),
        "balance_before": before,
        "balance_after": after,
        "withdrawn": withdrawn,
        "recipient_spent": recipient_spent,
        "burned": gas_total * base_fee + blob_burned,
        "blob_burned": blob_burned,
        "priority": priority,
        "direct": after - before - priority - withdrawn + recipient_spent,
    }


def measure(rpc, number):
    """Pin receipts and both balances to hashes from the same numbered block."""
    block = rpc.call("eth_getBlockByNumber", [hex(number), True])
    try:
        if not block or int(block["number"], 16) != number:
            raise ValueError("requested block unavailable")
        recipient = block["miner"]
        parent = {"blockHash": block["parentHash"], "requireCanonical": True}
        current = {"blockHash": block["hash"], "requireCanonical": True}
        # PF-22 groups calls at one state. These balances need different states.
        receipts, before, after = rpc.batch([
            ("eth_getBlockReceipts", [block["hash"]]),
            ("eth_getBalance", [recipient, parent]),
            ("eth_getBalance", [recipient, current]),
        ])
        return account_block(block, receipts, int(before, 16), int(after, 16))
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"invalid data for block {number}: {error}") from None


def encode_balances(first, second):
    """ABI for two getEthBalance calls to Multicall3 through aggregate3."""
    def word(number):
        return f"{number:064x}"

    heads, tails = [], []
    offset = 2 * 32
    for address in (first, second):
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", address):
            raise ValueError("invalid fee recipient address")
        data = GET_ETH_BALANCE + word(int(address, 16))
        # Each tuple contains target, allowFailure=false and dynamic calldata.
        item = word(int(MULTICALL3, 16)) + word(0) + word(96) + word(36) + data.ljust(128, "0")
        heads.append(word(offset))
        tails.append(item)
        offset += len(item) // 2
    return AGGREGATE3 + word(32) + word(2) + "".join(heads) + "".join(tails)


def decode_balances(result):
    """Validate the two (success, bytes) entries, each holding one uint256."""
    if not isinstance(result, str) or not re.fullmatch(r"0x[0-9a-fA-F]{768}", result):
        raise ValueError("invalid Multicall3 balance reply")
    words = [int(result[i:i + 64], 16) for i in range(2, len(result), 64)]
    # The array has two tuple offsets. Each tuple has a success flag, an
    # offset to its bytes, a length of 32 and one balance word.
    if words[:4] != [32, 2, 64, 192] or words[4:7] != [1, 64, 32] or words[8:11] != [1, 64, 32]:
        raise ValueError("unexpected Multicall3 balance layout or failed subcall")
    return words[7], words[11]


def measure_pair(rpc, number):
    """Measure adjacent blocks together. Their end and start share one state."""
    try:
        first, second = rpc.batch([
            ("eth_getBlockByNumber", [hex(n), True]) for n in (number, number + 1)
        ])
        if int(first["number"], 16) != number or int(second["number"], 16) != number + 1:
            raise ValueError("requested block pair unavailable")
        if first["hash"] != second["parentHash"]:
            raise ValueError("block pair does not share a parent link")
        earlier, later = first["miner"].lower(), second["miner"].lower()
        parent = {"blockHash": first["parentHash"], "requireCanonical": True}
        shared = {"blockHash": first["hash"], "requireCanonical": True}
        current = {"blockHash": second["hash"], "requireCanonical": True}
        if earlier == later:
            middle_call = ("eth_getBalance", [earlier, shared])
        else:
            call = {"to": MULTICALL3, "data": encode_balances(earlier, later)}
            middle_call = ("eth_call", [call, shared])

        receipts1, receipts2, before, middle, after = rpc.batch([
            ("eth_getBlockReceipts", [first["hash"]]),
            ("eth_getBlockReceipts", [second["hash"]]),
            ("eth_getBalance", [earlier, parent]),
            middle_call,
            ("eth_getBalance", [later, current]),
        ])
        if earlier == later:
            end_first = start_second = int(middle, 16)
        else:
            end_first, start_second = decode_balances(middle)
        return [
            account_block(first, receipts1, int(before, 16), end_first),
            account_block(second, receipts2, start_second, int(after, 16)),
        ]
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise RuntimeError(f"invalid data for blocks {number}..{number + 1}: {error}") from None
