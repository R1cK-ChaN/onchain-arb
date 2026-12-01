"""Read transaction costs, fee-recipient transfers and funding/swap evidence."""

import re
from collections import Counter

from state import POOL, transaction_hashes

BALANCER_VAULT = "0xba12222222228d8ba445958a75a0704d566bf2c8"
MORPHO = "0xbbbbbbbbbb9cc5e90e3b3af64bdaf62c37eeffcb"

AAVE_FLASH = "0xefefaba5e921573100900a3ad9cf29f222d995fb3b6045797eaea7521bd8d6f0"
BALANCER_FLASH = "0x0d7d75e01ab95780d3cd1c8ec0dd6c2ce19e3a20427eec8bf53283b6fb8e95f0"
MORPHO_FLASH = "0xc76f1b4fe4396ac07a9fa55a415d4ca430e72651d37d3401f3bed7cb13fc4f12"
V3_FLASH = "0xbdbdb71d7860376ba52b25a5028beea23581364a40522f6bcfb86bb1f2dca633"
V2_SWAP = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
V3_SWAP = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
PANCAKE_V3_SWAP = "0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83"
BALANCER_SWAP = "0x2170c741c41531aec20e7c107c24eecfdd15e69c9bb0a8dd37b1840b9e0b207b"
V3_SWAP_CALL = "0x128acb08"
V3_SWAP_CALLBACK = "0xfa461e33"
PANCAKE_V3_SWAP_CALLBACK = "0x23a69e75"
LIQUIDATION_CALL = "0x00a718a9"

# A fixed emitter identifies that deployment. A "style" label identifies
# an event signature and layout shared by many pools.
# Entries give the label, emitter (if checked), topic count and data words.
FLASH_EVENTS = {
    AAVE_FLASH: ("Aave V3 Core", POOL, 4, 4),
    BALANCER_FLASH: ("Balancer V2", BALANCER_VAULT, 3, 2),
    MORPHO_FLASH: ("Morpho Blue", MORPHO, 3, 1),
    V3_FLASH: ("V3-style Flash", None, 3, 4),
}
SWAP_EVENTS = {
    V2_SWAP: ("V2-style Swap", None, 3, 4),
    V3_SWAP: ("V3-style Swap", None, 3, 5),
    PANCAKE_V3_SWAP: ("V3-style Swap", None, 3, 7),
    BALANCER_SWAP: ("Balancer V2", BALANCER_VAULT, 4, 2),
}


def quantity(value):
    return value if isinstance(value, int) else int(value, 16)


def receipt_logs(receipt, first_index=None):
    logs = receipt.get("logs")
    if not isinstance(logs, list) or bool(quantity(receipt["logsBloom"])) != bool(logs):
        raise ValueError("Receipt bloom disagrees with logs")
    for log in logs:
        if log.get("removed"):
            raise ValueError("Receipt contains a removed log")
        index = quantity(log["logIndex"])
        if index < 0 or (first_index is not None and index != first_index):
            raise ValueError("Nonconsecutive receipt log index")
        if (any(log[key].lower() != receipt[key].lower() for key in ("blockHash", "transactionHash"))
                or any(quantity(log[key]) != quantity(receipt[key]) for key in ("blockNumber", "transactionIndex"))):
            raise ValueError("Log block or transaction index/hash disagrees with its receipt")
        first_index = index + 1
    return logs


def compare_receipts(receipt, reference):
    """Compare the ordered logs and the fields used for attribution on every replay."""
    def payloads(row):
        return [(quantity(log["logIndex"]), log["address"].lower(),
                 tuple(topic.lower() for topic in log["topics"]), log["data"].lower())
                for log in receipt_logs(row)]

    if payloads(receipt) != payloads(reference):
        raise ValueError("Receipt logs disagree between endpoints")
    for key in ("from", "to"):
        if (receipt[key] or "").lower() != (reference[key] or "").lower():
            raise ValueError(f"Receipt {key} disagrees between endpoints")
    for key in ("status", "gasUsed", "cumulativeGasUsed", "effectiveGasPrice", "type", "blobGasUsed", "blobGasPrice"):
        if quantity(receipt.get(key) or 0) != quantity(reference.get(key) or 0):
            raise ValueError(f"Receipt gas or status disagrees between endpoints ({key})")


def receipt_evidence(logs):
    """Return distinct labels for matching flash-loan and swap logs in this receipt."""
    flash, swaps = set(), set()
    for log in logs:
        if log.get("removed"):
            raise ValueError("Receipt contains a removed log")
        topics = log["topics"]
        if not topics:
            continue
        topic = topics[0].lower()
        rule = FLASH_EVENTS.get(topic) or SWAP_EVENTS.get(topic)
        if not rule:
            continue
        label, emitter, topic_count, word_count = rule
        data = log["data"]
        if ((emitter and log["address"].lower() != emitter) or len(topics) != topic_count
                or len(data) != 2 + 64 * word_count or not re.fullmatch(r"0x[0-9a-fA-F]+", data)
                or not all(re.fullmatch(r"0x[0-9a-fA-F]{64}", t) for t in topics[1:])):
            continue
        words = [int(data[offset:offset + 64], 16) for offset in range(2, len(data), 64)]
        if topic in SWAP_EVENTS:
            if any(int(item, 16) >= 1 << 160 for item in topics[-2:]):
                continue
            if topic in (V3_SWAP, PANCAKE_V3_SWAP):
                tick = words[4] - (1 << 256) if words[4] >= 1 << 255 else words[4]
                if (words[2] >= 1 << 160 or words[3] >= 1 << 128 or not -(1 << 23) <= tick < 1 << 23
                        or any(fee >= 1 << 128 for fee in words[5:])):
                    continue
            swaps.add(label)
            continue
        if topic == AAVE_FLASH:
            # Mode zero repays the loan in this transaction. Other modes open debt.
            borrowed = words[1] if words[2] == 0 else 0
        elif topic == V3_FLASH:
            borrowed = words[0] or words[1]
        else:
            borrowed = words[0]
        if borrowed:
            flash.add(label)
    return sorted(flash), sorted(swaps)


def committed_frames(receipt, frames):
    """Validate a Parity trace and keep frames outside reverted subtrees."""
    if not frames:
        return None
    committed = {}
    by_path = {tuple(frame["traceAddress"]): frame for frame in frames}
    children = Counter(path[:-1] for path in by_path if path)
    if () not in by_path or len(by_path) != len(frames):
        raise ValueError("Incomplete transaction trace")
    failed = {path for path, frame in by_path.items() if frame.get("error")}
    root = by_path[()]
    if () in failed or root["action"]["from"].lower() != receipt["from"].lower():
        raise ValueError("Root trace disagrees with successful receipt")
    if receipt["to"] and root["action"]["to"].lower() != receipt["to"].lower():
        raise ValueError("Root trace recipient disagrees with receipt")
    for path, frame in by_path.items():
        if (path and path[:-1] not in by_path) or children[path] != frame["subtraces"]:
            raise ValueError("Incomplete transaction trace")
        for field in ("transactionHash", "blockHash"):
            if field in frame and frame[field].lower() != receipt[field].lower():
                raise ValueError(f"Trace disagrees with receipt {field}")
        if not any(path[:i] in failed for i in range(len(path) + 1)):
            committed[path] = frame
    return committed


def transfer_values(frames):
    """Yield (from, to, wei) for committed native transfers."""
    for frame in frames.values():
        action = frame["action"]
        kind = frame["type"].lower()
        if kind == "call":
            call_type = action["callType"].lower()
            if call_type in ("delegatecall", "callcode", "staticcall"):
                continue
            if call_type != "call":
                raise ValueError(f"Unknown trace call type {call_type}")
            src, dst, value = action["from"], action["to"], action["value"]
        elif kind in ("suicide", "selfdestruct"):
            src, dst, value = action["address"], action["refundAddress"], action["balance"]
        elif kind == "create":
            src, dst, value = action["from"], frame["result"]["address"], action["value"]
        else:
            raise ValueError(f"Unknown transaction trace type {kind}")
        yield src.lower(), dst.lower(), quantity(value)


def native_transfers(receipt, frames):
    committed = committed_frames(receipt, frames)
    return list(transfer_values(committed)) if committed is not None else None


def v3_callback_liquidation(frames):
    """Look for a Core liquidation inside a V3-style pool's call back to its caller."""
    calls = {path: frame["action"] for path, frame in frames.items()
             if frame["type"].lower() == "call" and frame["action"]["callType"].lower() == "call"}
    callbacks = set()
    liquidations = []
    for path, action in calls.items():
        selector = action.get("input", "")[:10].lower()
        if selector == LIQUIDATION_CALL and action["to"].lower() == POOL:
            liquidations.append(path)
        if selector in (V3_SWAP_CALLBACK, PANCAKE_V3_SWAP_CALLBACK) and path:
            swap = calls.get(path[:-1])
            if (swap and swap.get("input", "")[:10].lower() == V3_SWAP_CALL
                    and swap["to"].lower() == action["from"].lower()
                    and swap["from"].lower() == action["to"].lower()):
                callbacks.add(path)
    return any(path[:i] in callbacks for path in liquidations for i in range(1, len(path)))


def receipt_position(receipt, block, hashes=None):
    index = quantity(receipt["transactionIndex"])
    if hashes is None:
        hashes = transaction_hashes(block)
    if not 0 <= index < len(hashes):
        raise ValueError("Receipt index is outside the block")
    if (hashes[index] != receipt["transactionHash"].lower()
            or receipt["blockHash"].lower() != block["hash"].lower()
            or quantity(receipt["blockNumber"]) != quantity(block["number"])):
        raise ValueError("Receipt disagrees with block or transaction position")
    return index


def gas_paid(receipt):
    gas = quantity(receipt["gasUsed"])
    if gas <= 0:
        raise ValueError("Expected positive receipt gas usage")
    execution = gas * quantity(receipt["effectiveGasPrice"])
    if (quantity(receipt.get("type", 0)) == 3 or receipt.get("blobGasUsed") is not None
            or receipt.get("blobGasPrice") is not None):
        return execution + quantity(receipt["blobGasUsed"]) * quantity(receipt["blobGasPrice"])
    return execution


def gas_fees(receipt, block):
    gas = quantity(receipt["gasUsed"])
    price = quantity(receipt["effectiveGasPrice"])
    base = quantity(block["baseFeePerGas"])
    if price < base:
        raise ValueError("Effective gas price is below the block base fee")
    total = gas_paid(receipt)
    tip = gas * (price - base)
    return {
        "gas_used": gas,
        "gas_fee_wei": total,
        "burn_wei": total - tip,
        "tip_wei": tip,
    }


def receipt_summary(receipt, block, trace=None):
    index = receipt_position(receipt, block)
    if quantity(receipt["status"]) != 1:
        raise ValueError("Expected a successful liquidation receipt")
    recipient = block["miner"].lower()
    direct = None
    callback = None
    frames = committed_frames(receipt, trace)
    if frames is not None:
        direct = sum(wei for src, dst, wei in transfer_values(frames) if dst == recipient and src != recipient)
        callback = v3_callback_liquidation(frames)
    flash, swaps = receipt_evidence(receipt_logs(receipt))
    return {
        "tx_index": index, "block_tx_count": len(block["transactions"]),
        **gas_fees(receipt, block), "direct_wei": direct,
        "flash_evidence": flash, "swap_evidence": swaps,
        "v3_swap_callback_liquidation": callback,
    }
