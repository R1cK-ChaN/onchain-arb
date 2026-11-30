"""Historical receipt fees, fee-recipient ETH flows, and V3 swap call inputs."""

from collections import Counter
from dataclasses import dataclass


def quantity(value):
    return int(value, 16) if isinstance(value, str) else int(value)


def receipt_fees(receipt, base_fee):
    """PF-6. Execution fees already include priority fees."""
    gas_used = quantity(receipt["gasUsed"])
    price = quantity(receipt["effectiveGasPrice"])
    if price < base_fee:
        raise ValueError("receipt gas price below block base fee")
    blob_fee = 0
    if quantity(receipt.get("type", 0)) == 3 or receipt.get("blobGasUsed") is not None:
        blob_fee = quantity(receipt["blobGasUsed"]) * quantity(receipt["blobGasPrice"])
    execution_fee = gas_used * price
    return {
        "gas_used": gas_used,
        "execution_gas_wei": execution_fee,
        "blob_gas_wei": blob_fee,
        "gas_wei": execution_fee + blob_fee,
        "priority_wei": gas_used * (price - base_fee),
    }


def block_residual(block, receipts, balance_before, balance_after):
    """Lesson 27 over the whole PoS block, adjusted for withdrawals and sender gas.

    Result is net ETH flow over all transactions. The two balances must belong
    to the same fee recipient at the parent and end of this block.
    """
    if quantity(block["difficulty"]) != 0:
        return None  # PoW issuance also changed the miner's balance.
    recipient = block["miner"].lower()
    base = quantity(block["baseFeePerGas"])
    receipts = list(receipts.values() if isinstance(receipts, dict) else receipts)
    expected = [tx["hash"] if isinstance(tx, dict) else tx for tx in block["transactions"]]
    if Counter(h.lower() for h in expected) != Counter(r["transactionHash"].lower() for r in receipts):
        raise ValueError("the block residual needs the complete set of receipts")
    residual = quantity(balance_after) - quantity(balance_before)
    for receipt in receipts:
        if receipt["blockHash"].lower() != block["hash"].lower():
            raise ValueError("receipt belongs to a different block")
        fees = receipt_fees(receipt, base)
        residual -= fees["priority_wei"]
        if receipt["from"].lower() == recipient:
            residual += fees["gas_wei"]
    for withdrawal in block.get("withdrawals", []):
        if withdrawal["address"].lower() == recipient:
            residual -= quantity(withdrawal["amount"]) * 10**9
    return residual


def fetch_cost_block(rpc, number, required_hashes=()):
    """Read receipts for every transaction in the pinned block."""
    tag = hex(number)
    block = rpc.call("eth_getBlockByNumber", [tag, False])
    if quantity(block["number"]) != number:
        raise ValueError("unexpected block number")
    expected = [h.lower() for h in block["transactions"]]
    required = {h.lower() for h in required_hashes}
    if not required.issubset(expected):
        raise ValueError("candidate transaction absent from block")
    try:
        rows = rpc.call("eth_getBlockReceipts", [tag])
    except RuntimeError:
        rows = []
    indexed = {}

    def add_receipt(r):
        tx_hash = r["transactionHash"].lower()
        index = quantity(r["transactionIndex"])
        if (r["blockHash"].lower() != block["hash"].lower() or quantity(r["blockNumber"]) != number
                or not 0 <= index < len(expected) or expected[index] != tx_hash):
            raise ValueError("receipt does not match pinned block and transaction index")
        if tx_hash in indexed:
            raise ValueError("duplicate receipt")
        indexed[tx_hash] = r

    for r in rows:
        add_receipt(r)
    # A transaction omitted by the pool log filter must still be checked.
    for h in sorted(set(expected) - indexed.keys()):
        r = rpc.call("eth_getTransactionReceipt", [h])
        if r["transactionHash"].lower() != h:
            raise ValueError("unexpected receipt transaction hash")
        add_receipt(r)

    residual = None
    if len(indexed) == len(expected) and quantity(block["difficulty"]) == 0:
        if sum(quantity(r["gasUsed"]) for r in indexed.values()) != quantity(block["gasUsed"]):
            raise ValueError("receipt gas does not sum to the pinned block's gas used")
        try:
            before = rpc.call("eth_getBalance", [block["miner"], hex(number - 1)])
            after = rpc.call("eth_getBalance", [block["miner"], tag])
        except RuntimeError:
            pass  # Receipt and transaction trace accounting can still proceed.
        else:
            residual = block_residual(block, indexed, before, after)
    return block, indexed, residual


@dataclass(frozen=True)
class Frame:
    kind: str
    sender: str
    to: str
    value: int
    data: str


def frame(kind, sender, to, value, data="0x"):
    if kind in {"DELEGATECALL", "CALLCODE", "STATICCALL"}:
        value = 0
    elif kind not in {"CALL", "CREATE", "CREATE2", "SELFDESTRUCT"}:
        raise ValueError("unrecognized trace action " + kind)
    return Frame(kind, sender.lower(), to.lower(), quantity(value), data.lower())


def flat_frames(entries, tx_hash):
    """Parity/Erigon trace addresses identify descendants of reverted frames."""
    nodes = {}
    children = Counter()
    for entry in entries:
        if entry["type"] == "reward":
            continue
        if entry.get("transactionHash", tx_hash).lower() != tx_hash.lower():
            raise ValueError("mixed transactions in trace")
        path = tuple(entry["traceAddress"])
        if path in nodes:
            raise ValueError("duplicate trace address")
        nodes[path] = entry
        if path:
            children[path[:-1]] += 1
    if () not in nodes:
        raise ValueError("missing top-level trace")
    reverted = set()
    for path, node in sorted(nodes.items()):
        if path and path[:-1] not in nodes:
            raise ValueError("missing parent trace")
        if children[path] != quantity(node["subtraces"]):
            raise ValueError("incomplete transaction trace")
        if node.get("error") or (path and path[:-1] in reverted):
            reverted.add(path)
            continue
        action = node["action"]
        kind = node["type"]
        if kind == "call":
            yield frame(action["callType"].upper(), action["from"], action["to"],
                        action.get("value"), action["input"])
        elif kind == "create":
            yield frame("CREATE", action["from"], node["result"]["address"], action["value"])
        elif kind in {"suicide", "selfdestruct"}:
            yield frame("SELFDESTRUCT", action["address"], action["refundAddress"], action["balance"])
        else:
            raise ValueError("unrecognized trace type " + kind)


def nested_frames(node):
    """Geth callTracer. A failed call rolls back its entire subtree."""
    if node.get("error"):
        return
    yield frame(node["type"].upper(), node["from"], node["to"], node.get("value"),
                node.get("input", "0x"))
    for child in node.get("calls", []):
        yield from nested_frames(child)


def trace_frames(rpc, tx_hash):
    """Try both read-only transaction trace formats. Keep unavailable distinct from zero."""
    try:
        entries = rpc.call("trace_transaction", [tx_hash])
        return list(flat_frames(entries, tx_hash)), "trace_transaction"
    except (RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        root = rpc.call("debug_traceTransaction", [tx_hash, {"tracer": "callTracer"}])
        return list(nested_frames(root)), "callTracer"
    except (RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        return None, None


def recipient_flows(frames, recipient):
    """Sum successful ETH transfers across the fee recipient's account boundary."""
    recipient = recipient.lower()
    incoming = outgoing = 0
    for f in frames:
        if f.to == recipient and f.sender != recipient:
            incoming += f.value
        elif f.sender == recipient and f.to != recipient:
            outgoing += f.value
    return incoming, outgoing


def transaction_costs(rpc, block, receipts, tx_hashes, shared_hashes=()):
    """Charge each distinct transaction once. Expose costs shared across episodes."""
    tx_hashes = list(dict.fromkeys(h.lower() for h in tx_hashes))
    if not tx_hashes:
        raise ValueError("no position transactions")
    values = receipts.values() if isinstance(receipts, dict) else receipts
    indexed = {r["transactionHash"].lower(): r for r in values}
    txs = []
    for tx_hash in tx_hashes:
        r = indexed[tx_hash]
        if r["blockHash"].lower() != block["hash"].lower():
            raise ValueError("position receipt belongs to a different block")
        fees = receipt_fees(r, quantity(block.get("baseFeePerGas", 0)))
        if quantity(r["status"]) == 0:
            frames, source = [], "reverted receipt"
        else:
            frames, source = trace_frames(rpc, tx_hash)
            if not frames:
                frames, source = None, None
        incoming = outgoing = direct = None
        if frames is not None:
            incoming, outgoing = recipient_flows(frames, block["miner"])
            direct = incoming - outgoing
        txs.append(dict(hash=tx_hash, sender=r["from"].lower(), direct_wei=direct,
                        incoming_wei=incoming, outgoing_wei=outgoing,
                        trace_method=source, **fees))
    total = {k: sum(tx[k] for tx in txs) for k in fees}
    missing = [tx["hash"] for tx in txs if tx["direct_wei"] is None]
    shared = sorted(set(tx_hashes).intersection(h.lower() for h in shared_hashes))
    direct = None if missing else sum(tx["direct_wei"] for tx in txs)
    reasons = []
    if missing:
        reasons.append("complete transaction trace unavailable")
    if shared:
        reasons.append("position transactions shared across episodes")
    return dict(**total, txs=txs, missing_trace_hashes=missing, shared_hashes=shared,
                direct_wei=direct, cost_wei=None if reasons else total["gas_wei"] + direct,
                reason=", ".join(reasons) or None)


def swap_call(rpc, tx_hash, pool, occurrence=0, expected_count=1):
    """Read successful calls to this pool in execution order (a V3 pool locks during swap)."""
    frames, _ = trace_frames(rpc, tx_hash)
    if frames is None:
        return None
    calls = [f.data for f in frames if f.kind == "CALL" and f.to == pool.lower()
             and f.data.startswith("0x128acb08")]
    if len(calls) != expected_count or not 0 <= occurrence < len(calls):
        return None
    args = bytes.fromhex(calls[occurrence][10:])
    if len(args) < 5 * 32:
        return None
    direction = int.from_bytes(args[32:64], "big")
    amount = int.from_bytes(args[64:96], "big", signed=True)
    limit = int.from_bytes(args[96:128], "big")
    if direction not in {0, 1} or amount == 0 or not 0 < limit < 2**160:
        return None
    return bool(direction), amount, limit
