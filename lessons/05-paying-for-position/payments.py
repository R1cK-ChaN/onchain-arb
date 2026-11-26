#!/usr/bin/env python3
"""Lesson 5: what transactions pay for their place in a block, and to whom.

For each of the latest blocks it reads the block, its receipts, and the fee
recipient's balance before and after, and splits what the fee recipient
received into

- priority fees, which every receipt shows, and
- direct payments, which no receipt shows: ETH that reached the fee
  recipient some other way during the block.

It then looks at where in a block the transactions that pay no priority fee
sit, and at how much of its income the fee recipient passes on.

Read-only: `eth_getBlockByNumber`, `eth_getBlockReceipts`, `eth_getBalance`.
Protocol facts are cited by id from docs/protocol-facts.md.
"""

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from collections import Counter

DEFAULT_RPC_URL = "https://ethereum-rpc.publicnode.com"
TOP_POSITIONS = 3  # "top of the block" means the first three transactions
WEI = 10**18


class Rpc:
    def __init__(self, url):
        self.url = url
        self.next_id = 1

    def call(self, method, params):
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        ).encode()
        self.next_id += 1
        request = urllib.request.Request(
            self.url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "onchain-arb-lesson"},
        )
        # The public endpoint refuses some requests at random; a retry usually works.
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    reply = json.load(response)
                break
            except urllib.error.HTTPError as error:
                detail = error.read()[:300].decode(errors="replace")
                if attempt == 3:
                    raise RuntimeError(f"{method} failed: HTTP {error.code} {detail}") from None
                time.sleep(1 + attempt)
        if "error" in reply:
            raise RuntimeError(f"{method} failed: {reply['error']}")
        return reply["result"]


def account_block(block, receipts, balance_before, balance_after):
    """Split one block's payments. All amounts are integers in wei.

    PF-6: a transaction pays gasUsed * effectiveGasPrice, of which
    gasUsed * baseFee is burned and the rest, the priority fee, is credited to
    the block's fee recipient.

    The fee recipient's balance therefore changes over the block by

        priority fees + withdrawals + direct payments - what it sent itself

    and everything but the direct payments can be read from the block and
    its receipts. "What it sent itself" is the value and the full gas cost of
    the transactions it signed.
    """
    recipient = block["miner"].lower()
    base_fee = int(block["baseFeePerGas"], 16)
    receipt_by_hash = {receipt["transactionHash"]: receipt for receipt in receipts}

    transactions = []
    sent_to = Counter()
    burned = priority_total = sent_by_recipient = passed_on = 0
    for tx in block["transactions"]:
        receipt = receipt_by_hash[tx["hash"]]
        gas_used = int(receipt["gasUsed"], 16)
        price = int(receipt["effectiveGasPrice"], 16)
        priority = gas_used * (price - base_fee)
        burned += gas_used * base_fee
        priority_total += priority
        if tx["from"].lower() == recipient:
            value = int(tx["value"], 16)
            sent_by_recipient += value + gas_used * price
            passed_on += value
            if value:
                sent_to[(tx["to"] or "contract creation").lower()] += value
        transactions.append(
            {
                "from": tx["from"].lower(),
                "gas_used": gas_used,
                "priority": priority,
                "priority_per_gas": price - base_fee,
            }
        )

    # PF-10: a withdrawal amount is in gwei.
    withdrawn = sum(
        int(w["amount"], 16) * 10**9
        for w in block.get("withdrawals", [])
        if w["address"].lower() == recipient
    )
    direct = (balance_after - balance_before) - priority_total - withdrawn + sent_by_recipient

    return {
        "number": int(block["number"], 16),
        "recipient": recipient,
        "label": printable(bytes.fromhex(block["extraData"][2:])),
        "transactions": transactions,
        "burned": burned,
        "priority": priority_total,
        "direct": direct,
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
    return f"{part / whole:.1%}" if whole else "n/a"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=60, help="window length (default: 60)")
    parser.add_argument("--to-block", type=int, help="last block (default: latest minus 2)")
    args = parser.parse_args()

    rpc = Rpc(os.environ.get("RPC_URL", DEFAULT_RPC_URL))
    last_block = args.to_block
    if last_block is None:
        last_block = int(rpc.call("eth_blockNumber", []), 16) - 2
    first_block = last_block - args.blocks + 1

    # Newest first: the endpoint keeps balances for recent blocks only, so the
    # oldest blocks of the window are the ones it may refuse.
    blocks = []
    for number in range(last_block, first_block - 1, -1):
        block = rpc.call("eth_getBlockByNumber", [hex(number), True])
        receipts = rpc.call("eth_getBlockReceipts", [hex(number)])
        try:
            before = int(rpc.call("eth_getBalance", [block["miner"], hex(number - 1)]), 16)
            after = int(rpc.call("eth_getBalance", [block["miner"], hex(number)]), 16)
        except RuntimeError as error:
            if not blocks:
                raise
            print(f"stopping at block {number}: balance not available ({str(error)[:60]}...)")
            first_block = number + 1
            break
        blocks.append(account_block(block, receipts, before, after))
    blocks.reverse()

    tx_count = sum(len(b["transactions"]) for b in blocks)
    burned = sum(b["burned"] for b in blocks)
    priority = sum(b["priority"] for b in blocks)
    direct = sum(b["direct"] for b in blocks)
    passed_on = sum(b["passed_on"] for b in blocks)
    income = priority + direct

    print(f"blocks {first_block}..{last_block} ({len(blocks)} blocks, {tx_count:,} transactions)")
    print()
    print("what the transactions paid (ETH)")
    print(f"  burned as base fee                     {eth(burned):>10}")
    print(f"  priority fees to the fee recipient     {eth(priority):>10}   visible in receipts")
    print(f"  direct payments to the fee recipient   {eth(direct):>10}   not visible in receipts")
    print(f"  direct payments as a share of what fee recipients received: {share(direct, income)}")
    negative = [b for b in blocks if b["direct"] < 0]
    if negative:
        numbers = ", ".join(str(b["number"]) for b in negative[:5])
        print(f"  {len(negative)} block(s) with a negative remainder, not explained here: {numbers}")
    with_direct = sum(1 for b in blocks if b["direct"] > 0)
    exactly_zero = sum(1 for b in blocks if b["direct"] == 0)
    print(f"  blocks with a direct payment: {with_direct} of {len(blocks)}")
    print(f"  blocks where the balance is explained to the last wei without one: {exactly_zero}")
    print()

    print("what the fee recipients did with it (ETH)")
    print(f"  received (priority + direct)           {eth(income):>10}")
    print(
        f"  sent on in their own transactions      {eth(passed_on):>10}"
        f"   {share(passed_on, income)} of what they received"
    )
    paying = sum(1 for b in blocks if b["passed_on"] > 0)
    print(f"  blocks in which the fee recipient sent ETH on: {paying} of {len(blocks)}")
    destinations = Counter()
    for block in blocks:
        destinations.update(block["sent_to"])
    for destination, amount in destinations.most_common(3):
        print(f"    to {destination}  {eth(amount):>10}   {share(amount, passed_on)}")
    if len(destinations) > 3:
        print(f"    and {len(destinations) - 3} more destination(s)")
    print()

    print("fee recipients, by number of blocks")
    by_recipient = {}
    for block in blocks:
        entry = by_recipient.setdefault(
            block["recipient"], {"label": block["label"], "blocks": 0, "income": 0, "passed": 0}
        )
        entry["blocks"] += 1
        entry["income"] += block["priority"] + block["direct"]
        entry["passed"] += block["passed_on"]
    ranked = sorted(by_recipient.items(), key=lambda item: -item[1]["blocks"])
    for recipient, entry in ranked[:6]:
        print(
            f"  {entry['blocks']:3d} blocks  {recipient}  received {eth(entry['income'])}"
            f"  sent on {eth(entry['passed'])}  extraData \"{entry['label']}\""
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
        f" per gas: {share(in_fee_order, pairs)}"
    )
    if top_zero_senders:
        print(f"  senders of the zero-fee transactions in the first {TOP_POSITIONS} positions:")
        for sender, count in top_zero_senders.most_common(3):
            print(f"    {count:3d}  {sender}")
        others = len(top_zero_senders) - 3
        if others > 0:
            print(f"    and {others} more sender(s)")


if __name__ == "__main__":
    main()
