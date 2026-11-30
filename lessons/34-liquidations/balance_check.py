"""Apply lesson 27's fee-recipient balance check to a single transaction."""

from receipts import native_transfers, quantity


def change(delta):
    """Signed integer change in a Parity stateDiff balance or nonce."""
    if delta == "=":
        return 0
    if isinstance(delta, dict) and len(delta) == 1:
        if "*" in delta:
            return quantity(delta["*"]["to"]) - quantity(delta["*"]["from"])
        if "+" in delta:
            return quantity(delta["+"])
        if "-" in delta:
            return -quantity(delta["-"])
    raise ValueError(f"Unknown stateDiff change {delta!r}")


def check_payment(receipt, block, trace, state_diff, summary):
    """Require recipient balance gain less the priority fee to match ETH calls."""
    tx_hash = receipt["transactionHash"].lower()
    if state_diff.get("transactionHash", tx_hash).lower() != tx_hash:
        raise ValueError("Balance replay belongs to a different transaction")
    sender, recipient = receipt["from"].lower(), block["miner"].lower()
    if sender == recipient:
        raise ValueError("Fee recipient paid this transaction's gas")
    changes = state_diff.get("stateDiff")
    if not isinstance(changes, dict):
        raise ValueError("Replay returned no stateDiff")
    accounts = {address.lower(): account for address, account in changes.items()}
    # Every included transaction increments its sender's nonce. An empty
    # replay cannot establish zero incoming ETH at an omitted recipient.
    if change(accounts.get(sender, {}).get("nonce")) < 1:
        raise ValueError("Replay is missing the sender's nonce increase")
    transfers = native_transfers(receipt, trace)
    if transfers is None:
        raise ValueError("A call trace is required to check outgoing ETH")
    if any(src == recipient and src != dst and wei for src, dst, wei in transfers):
        raise ValueError("Fee recipient sent ETH during this transaction")
    gain = change(accounts[recipient]["balance"]) if recipient in accounts else 0
    direct = gain - summary["tip_wei"]
    if direct != summary["direct_wei"]:
        raise ValueError(f"Fee recipient balance and call transfers disagree for {tx_hash}")
    return direct
