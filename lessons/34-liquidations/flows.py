"""Observable changes in token units for the sender and event liquidator addresses."""

import re
from collections import Counter

from receipts import gas_fees, gas_paid, native_transfers, quantity, receipt_logs
from state import WETH


TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
DEPOSIT = "0xe1fffcc4923d04b559f4d29a8bfc6cda04eb5b0d3c460751c2402c5c5cc9109c"
WITHDRAWAL = "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65"
ADDRESS_TOPIC = re.compile(r"0x0{24}[0-9a-fA-F]{40}")
WORD = re.compile(r"0x[0-9a-fA-F]{64}")


def actor_flows(receipt, trace, liquidators, block=None):
    """Aggregate signed flows, cancelling transfers between observed addresses.

    Amounts are raw units. ETH includes sender gas and is unknown (None) when
    no trace is available. Pass the block to credit tips if its fee recipient
    is an observed address. Token deltas cover ERC-20-style Transfer logs
    and WETH9 wrapping, so balances that change silently are outside scope.
    """
    if quantity(receipt["status"]) != 1:
        raise ValueError("Expected a successful liquidation receipt")
    actors = {a.lower() for a in liquidators} | {receipt["from"].lower()}
    actor_topics = {"0x" + address[2:].zfill(64) for address in actors}
    delta = Counter()
    for log in receipt_logs(receipt):
        topics = log["topics"]
        if not topics or not WORD.fullmatch(log["data"]):
            continue
        topic = topics[0].lower()
        token = log["address"].lower()
        if topic == TRANSFER and len(topics) == 3:
            if not all(ADDRESS_TOPIC.fullmatch(item) for item in topics[1:]):
                continue
            src, dst = (item.lower() for item in topics[1:])
            direction = (dst in actor_topics) - (src in actor_topics)
        elif token == WETH and topic in (DEPOSIT, WITHDRAWAL) and len(topics) == 2:
            if topics[1].lower() not in actor_topics:
                continue
            direction = 1 if topic == DEPOSIT else -1
        else:
            continue
        delta[token] += direction * quantity(log["data"])
    flows = {asset: amount for asset, amount in delta.items() if amount}
    flows["ETH"] = None
    transfers = native_transfers(receipt, trace)
    if transfers is not None:
        net = sum(wei * ((dst in actors) - (src in actors)) for src, dst, wei in transfers)
        flows["ETH"] = net - gas_paid(receipt)
        if block is not None and block["miner"].lower() in actors:
            flows["ETH"] += gas_fees(receipt, block)["tip_wei"]
    return flows
