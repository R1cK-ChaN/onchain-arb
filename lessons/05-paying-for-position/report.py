"""Print the balance and position measurements for a single window."""

from collections import Counter
from datetime import datetime, timezone

from figures import render

TOP_POSITIONS = 3  # "top of the block" means the first three transactions
WEI = 10**18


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


def print_report(blocks, figure_path=None):
    """Report the checked block accounts and optionally draw the same measurements."""
    first_block, last_block = blocks[0]["number"], blocks[-1]["number"]
    tx_count = sum(len(b["transactions"]) for b in blocks)
    burned = sum(b["burned"] for b in blocks)
    priority = sum(b["priority"] for b in blocks)
    residual = sum(b["residual"] for b in blocks)
    passed_on = sum(b["passed_on"] for b in blocks)
    total = priority + residual
    change = sum(b["balance_change"] for b in blocks)
    withdrawals = sum(b["withdrawn"] for b in blocks)
    own_fees = sum(b["recipient_fees"] for b in blocks)
    if change - priority - withdrawals + own_fees + passed_on != residual:
        raise ValueError("balance components do not add up to the residual")

    print(f"blocks {first_block}..{last_block} ({len(blocks)} blocks, {tx_count:,} transactions)")
    start = datetime.fromtimestamp(blocks[0]["timestamp"], timezone.utc)
    end = datetime.fromtimestamp(blocks[-1]["timestamp"], timezone.utc)
    print(f"  first and last block times: {start.isoformat()} to {end.isoformat()}")
    print()
    print("fees and fee recipient balances")
    print(f"  execution and blob base fees burned   {eth(burned):>10} ETH")
    print(f"    of which blob fees: {sum(b['blob_burned'] for b in blocks):,} wei")
    blobs = sum(b["blob_count"] for b in blocks)
    own_blobs = sum(b["recipient_blob_count"] for b in blocks)
    print(f"    blob transactions: {blobs:,}, signed by the fee recipient: {own_blobs:,}")
    print(f"  priority fees                         {eth(priority):>10} ETH")
    print(f"  balance residual                      {eth(residual):>10} ETH")
    print(f"  priority fees + residual              {eth(total):>10} ETH")
    print(f"  residual / (priority fees + residual): {share(residual, total)}")
    positive = sum(b["residual"] > 0 for b in blocks)
    zero = sum(b["residual"] == 0 for b in blocks)
    negative = len(blocks) - positive - zero
    print(f"  residual by block: {positive} positive, {zero} zero, {negative} negative")
    print()
    print("balance calculation in wei")
    print(f"  balance change: {change:,} wei")
    print(f"  less priority fees: {-priority:,} wei")
    print(f"  less withdrawals: {-withdrawals:,} wei")
    print(f"  own fees: {own_fees:,} wei")
    print(f"  outgoing value: {passed_on:,} wei")
    print(f"  residual: {residual:,} wei")
    print(f"  balance change minus priority fees: {eth(change - priority)} ETH")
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
    print(f"  senders paying zero priority fee in the first {TOP_POSITIONS} positions: {len(top_zero_senders)}")
    for sender, count in top_zero_senders.most_common(3):
        print(f"    {count:3d}  {sender}")
    others = len(top_zero_senders) - 3
    if others > 0:
        print(f"    and {others} more sender(s)")

    if figure_path is not None:
        svg = render(first_block, last_block, priority, residual,
                     (top["zero"], top["count"]), (rest["zero"], rest["count"]))
        figure_path.write_text(svg, encoding="utf-8", newline="\n")
