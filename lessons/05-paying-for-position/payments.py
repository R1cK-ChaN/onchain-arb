#!/usr/bin/env python3
"""Lesson 5: compare fee recipient balances, priority fees and transaction position.

Reconcile the balance change at each fee recipient with the block and its
receipts. Count zero-priority-fee transactions by position within each block.

Read-only: eth_blockNumber, eth_getBlockByNumber, eth_getBlockReceipts, eth_call.
Protocol facts are in docs/protocol-facts.md.
"""

import argparse
import gzip
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
TOP_POSITIONS = 3  # "top of the block" means the first three transactions
WEI = 10**18
DATA = Path(__file__).resolve().parent / "data"
MULTICALL3 = "0xca11bde05977b3631167028862be2a173976ca11"  # PF-22


def retry_delay(header, attempt):
    delay = 2 ** (attempt + 1)
    if not header:
        return delay
    try:
        seconds = int(header)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return delay
    return max(delay, seconds)


class Rpc:
    def __init__(self, url):
        self.url = url
        self.next_id = 1

    def call(self, method, params):
        request_id = self.next_id
        body = json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        ).encode()
        self.next_id += 1
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        for attempt in range(4):
            retry_after = None
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    reply = json.load(response)
            except urllib.error.HTTPError as error:
                with error:
                    detail = error.read(300).decode(errors="replace")
                reason = f"HTTP {error.code} {detail}"
                if error.headers:
                    retry_after = error.headers.get("Retry-After")
            else:
                reply_id = reply.get("id") if isinstance(reply, dict) else None
                if type(reply_id) is not int or reply_id != request_id:
                    raise RuntimeError(f"{method} failed: response ID does not match request {request_id}")
                if "error" not in reply:
                    return reply["result"]
                reason = reply["error"]
                message = str(reason).lower()
                if not any(marker in message for marker in ("too many requests", "rate limit", "429")):
                    raise RuntimeError(f"{method} failed: {reason}")
            if attempt == 3:
                raise RuntimeError(f"{method} failed: {reason}")
            time.sleep(retry_delay(retry_after, attempt))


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


def read_window(rpc, first, last, directory=DATA):
    """Cache the inputs so the same blocks can be recomputed without an archive node."""
    path = directory / f"blocks-{first}-{last}.json.gz"
    if path.exists():
        with gzip.open(path, "rt", encoding="utf-8") as cached:
            return json.load(cached)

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
    balances = {state: balances_at(rpc, state, addresses) for state, addresses in recipients.items()}

    inputs = []
    for block in blocks:
        receipts = rpc.call("eth_getBlockReceipts", [block["number"]])
        if receipts is None or any(r["blockHash"] != block["hash"] for r in receipts):
            raise ValueError(f"receipts do not match block {int(block['number'], 16)}")
        # RPC servers need not return the receipts in transaction order.
        tx_hashes = sorted(tx["hash"] for tx in block["transactions"])
        if sorted(r["transactionHash"] for r in receipts) != tx_hashes:
            raise ValueError(f"incomplete receipts for block {int(block['number'], 16)}")
        address = block["miner"].lower()
        before = balances[block["parentHash"]][address]
        after = balances[block["hash"]][address]
        inputs.append([block, receipts, before, after])

    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        temporary = Path(staging) / path.name
        with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=1) as cache:
            json.dump(inputs, cache, separators=(",", ":"))
        temporary.replace(path)
    return inputs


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
    for tx in block["transactions"]:
        receipt = receipt_by_hash[tx["hash"]]
        gas_used = int(receipt["gasUsed"], 16)
        price = int(receipt["effectiveGasPrice"], 16)
        if price < base_fee:
            raise ValueError("effective gas price below base fee")
        priority = gas_used * (price - base_fee)
        blob_fee = 0
        if tx.get("type") == "0x3" or receipt.get("blobGasUsed") is not None:
            blob_fee = int(receipt["blobGasUsed"], 16) * int(receipt["blobGasPrice"], 16)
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


def position_stats(blocks):
    """Compare the first TOP_POSITIONS transactions of each block with the rest."""
    top = {"count": 0, "zero": 0}
    rest = {"count": 0, "zero": 0}
    in_fee_order = pairs = 0
    top_zero_senders = Counter()
    for block in blocks:
        txs = block["transactions"]
        for index, tx in enumerate(txs):
            group = top if index < TOP_POSITIONS else rest
            group["count"] += 1
            if tx["priority_per_gas"] == 0:
                group["zero"] += 1
                if index < TOP_POSITIONS:
                    top_zero_senders[tx["from"]] += 1
        for earlier, later in zip(txs, txs[1:]):
            pairs += 1
            if earlier["priority_per_gas"] >= later["priority_per_gas"]:
                in_fee_order += 1
    return top, rest, in_fee_order, pairs, top_zero_senders


def eth(wei, places=4):
    return f"{wei / WEI:,.{places}f}"


def share(part, whole):
    if not whole:
        return "n/a"
    if 0 < part * 1000 < whole:
        return "<0.1%"
    return f"{part / whole:.1%}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=60, help="window length (default: 60)")
    parser.add_argument("--to-block", type=int, help="last block (default: latest minus 2)")
    args = parser.parse_args()
    if args.blocks < 1:
        parser.error("--blocks must be positive")

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    last_block = args.to_block
    if last_block is None:
        last_block = int(rpc.call("eth_blockNumber", []), 16) - 2
    first_block = last_block - args.blocks + 1

    blocks = [account_block(*inputs) for inputs in read_window(rpc, first_block, last_block)]

    tx_count = sum(len(b["transactions"]) for b in blocks)
    burned = sum(b["burned"] for b in blocks)
    priority = sum(b["priority"] for b in blocks)
    residual = sum(b["residual"] for b in blocks)
    passed_on = sum(b["passed_on"] for b in blocks)
    total = priority + residual

    print(f"blocks {first_block}..{last_block} ({len(blocks)} blocks, {tx_count:,} transactions)")
    print()
    print("fees and fee recipient balances")
    print(f"  execution and blob base fees burned   {eth(burned):>10} ETH")
    print(f"    of which blob fees: {sum(b['blob_burned'] for b in blocks):,} wei")
    print(f"  priority fees                         {eth(priority):>10} ETH")
    print(f"  balance residual                      {eth(residual):>10} ETH")
    print(f"  priority fees + residual              {eth(total):>10} ETH")
    print(f"  residual / (priority fees + residual): {share(residual, total)}")
    positive = sum(b["residual"] > 0 for b in blocks)
    zero = sum(b["residual"] == 0 for b in blocks)
    negative = len(blocks) - positive - zero
    print(f"  residual by block: {positive} positive, {zero} zero, {negative} negative")
    print()

    print("top-level ETH transfers signed by fee recipients")
    print(f"  sent to other addresses               {eth(passed_on):>10} ETH")
    print(f"  sent / (priority fees + residual): {share(passed_on, total)}")
    paying = sum(1 for b in blocks if b["passed_on"] > 0)
    print(f"  blocks with a transfer to another address: {paying} of {len(blocks)}")
    destinations = Counter()
    for block in blocks:
        destinations.update(block["sent_to"])
    for destination, amount in destinations.most_common(3):
        print(f"    to {destination}  {eth(amount):>10} ETH   {share(amount, passed_on)}")
    if len(destinations) > 3:
        print(f"    and {len(destinations) - 3} more destination(s)")
    print()

    print("fee recipients, by number of blocks")
    by_recipient = {}
    for block in blocks:
        entry = by_recipient.setdefault(
            block["recipient"], {"first": block, "blocks": 0, "total": 0, "passed": 0}
        )
        entry["blocks"] += 1
        entry["total"] += block["priority"] + block["residual"]
        entry["passed"] += block["passed_on"]
    ranked = sorted(by_recipient.items(), key=lambda item: -item[1]["blocks"])
    for recipient, entry in ranked[:6]:
        first = entry["first"]
        print(
            f"  {entry['blocks']:3d} blocks  {recipient}  priority + residual {eth(entry['total'])}"
            f" ETH  sent {eth(entry['passed'])} ETH"
            f"  extraData at {first['number']}: \"{first['label']}\""
        )
    if len(ranked) > 6:
        print(f"  and {len(ranked) - 6} more")
    print()

    top, rest, in_fee_order, pairs, top_zero_senders = position_stats(blocks)
    print("position in the block and priority fee")
    print(
        f"  first {TOP_POSITIONS} transactions of each block: {top['zero']} of {top['count']}"
        f" pay no priority fee ({share(top['zero'], top['count'])})"
    )
    print(
        f"  all later transactions:           {rest['zero']:,} of {rest['count']:,}"
        f" pay no priority fee ({share(rest['zero'], rest['count'])})"
    )
    print(
        f"  neighbouring transactions where the earlier one pays at least as much"
        f" in priority fee per gas: {in_fee_order:,} of {pairs:,} ({share(in_fee_order, pairs)})"
    )
    if top_zero_senders:
        print(f"  senders paying zero priority fee in the first {TOP_POSITIONS} positions:")
        for sender, count in top_zero_senders.most_common(3):
            print(f"    {count:3d}  {sender}")
        others = len(top_zero_senders) - 3
        if others > 0:
            print(f"    and {others} more sender(s)")


if __name__ == "__main__":
    main()
