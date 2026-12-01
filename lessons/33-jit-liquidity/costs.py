"""Historical receipt fees, fee-recipient ETH flows, and V3 swap call inputs."""

from collections import Counter
from dataclasses import dataclass

from chain import CacheMiss, canonical, log_identity


def quantity(value):
    return int(value, 16) if isinstance(value, str) else int(value)


def receipt_fees(receipt, base_fee):
    """PF-6. Execution fees already include priority fees."""
    gas_used = quantity(receipt["gasUsed"])
    price = quantity(receipt["effectiveGasPrice"])
    if price < base_fee:
        raise ValueError("receipt gas price below block base fee")
    blob_fee = 0
    if (quantity(receipt.get("type", 0)) == 3 or receipt.get("blobGasUsed") is not None
            or receipt.get("blobGasPrice") is not None):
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
    withdrawals = block["withdrawals"] if block.get("withdrawalsRoot") is not None else block.get("withdrawals", [])
    for withdrawal in withdrawals:
        if withdrawal["address"].lower() == recipient:
            residual -= quantity(withdrawal["amount"]) * 10**9
    return residual


def check_block_receipts(block, ordered):
    number = quantity(block["number"])
    next_log = gas = blob_gas = block_bloom = 0
    for index, receipt in enumerate(ordered):
        logs = receipt["logs"]
        if not isinstance(logs, list) or (logs and quantity(receipt["status"]) != 1):
            raise ValueError(f"invalid logs in receipt at {number}, index {index}")
        bloom = quantity(receipt["logsBloom"])
        if bool(logs) != bool(bloom):
            raise ValueError(f"receipt bloom disagrees with logs at {number}, index {index}")
        block_bloom |= bloom
        for log in logs:
            if (log.get("removed") or quantity(log["logIndex"]) != next_log
                    or log["transactionHash"].lower() != receipt["transactionHash"].lower()
                    or quantity(log["transactionIndex"]) != index
                    or quantity(log["blockNumber"]) != number or log["blockHash"].lower() != block["hash"].lower()):
                raise ValueError(f"log does not match block {number}, index {index}")
            next_log += 1
        gas += quantity(receipt["gasUsed"])
        if gas != quantity(receipt["cumulativeGasUsed"]):
            raise ValueError(f"wrong cumulative gas at {number}, index {index}")
        receipt_fees(receipt, quantity(block.get("baseFeePerGas", 0)))
        blob_gas += quantity(receipt.get("blobGasUsed") or 0)
    if gas != quantity(block["gasUsed"]) or blob_gas != quantity(block.get("blobGasUsed") or 0):
        raise ValueError(f"execution or blob gas total disagrees with block {number}")
    if block_bloom != quantity(block["logsBloom"]):
        raise ValueError(f"receipt blooms disagree with block {number}")


def check_final_log(rpc, block, indexed):
    """Walk back from the header's last transaction, independently of the bulk logs (PF-179)."""
    if not quantity(block["logsBloom"]):
        return
    for tx_hash in reversed(block["transactions"]):
        receipt = indexed[tx_hash.lower()]
        reference = rpc.call("eth_getTransactionReceipt", [tx_hash], independent=True)
        if (any(reference[key].lower() != receipt[key].lower() for key in ("blockHash", "transactionHash"))
                or any(quantity(reference[key]) != quantity(receipt[key])
                       for key in ("blockNumber", "transactionIndex", "status"))):
            raise ValueError("separate receipt for final log belongs to another block or slot")
        if list(map(log_identity, reference["logs"])) != list(map(log_identity, receipt["logs"])):
            raise ValueError(f"final log list disagrees at {tx_hash}")
        if reference["logs"]:
            return


def fetch_cost_block(rpc, number, required_hashes=()):
    """Read receipts for every transaction in the pinned block."""
    tag = hex(number)
    block = rpc.call("eth_getBlockByNumber", [tag, False])
    if quantity(block["number"]) != number:
        raise ValueError("unexpected block number")
    expected = [h.lower() for h in block["transactions"]]
    if len(set(expected)) != len(expected):
        raise ValueError(f"duplicate transaction in block {number}")
    required = {h.lower() for h in required_hashes}
    if not required.issubset(expected):
        raise ValueError("candidate transaction absent from block")
    try:
        rows = rpc.call("eth_getBlockReceipts", [block["hash"]])
    except (RuntimeError, CacheMiss):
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

    check_block_receipts(block, (indexed[tx_hash] for tx_hash in expected))
    check_final_log(rpc, block, indexed)
    residual = None
    if quantity(block["difficulty"]) == 0:
        try:
            before = rpc.call("eth_getBalance", [block["miner"], canonical(block["parentHash"])])
            after = rpc.call("eth_getBalance", [block["miner"], canonical(block["hash"])])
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


class TraceMismatch(ValueError):
    """Trace evidence contradicts the receipt requested by the caller."""


def check_trace_identity(node, receipt):
    for field in ("transactionHash", "blockHash"):
        if field in node and node[field].lower() != receipt[field].lower():
            raise TraceMismatch(f"trace disagrees with receipt {field}")


def check_root(root, receipt):
    target = receipt["to"] or receipt.get("contractAddress")
    kinds = {"CREATE", "CREATE2"} if receipt["to"] is None else {"CALL"}
    if (root.sender != receipt["from"].lower() or root.kind not in kinds
            or (target is not None and root.to != target.lower())):
        raise TraceMismatch("root trace disagrees with successful receipt")


def flat_frames(entries, receipt):
    """Parity/Erigon trace addresses identify descendants of reverted frames."""
    nodes = {}
    children = Counter()
    for entry in entries:
        if entry["type"] == "reward":
            continue
        check_trace_identity(entry, receipt)
        path = tuple(entry["traceAddress"])
        if path in nodes:
            raise ValueError("duplicate trace address")
        nodes[path] = entry
        if path:
            children[path[:-1]] += 1
    if () not in nodes:
        raise ValueError("missing top-level trace")
    if nodes[()].get("error"):
        raise TraceMismatch("reverted root trace for successful receipt")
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
            result = frame(action["callType"].upper(), action["from"], action["to"],
                           action.get("value"), action["input"])
        elif kind == "create":
            result = frame("CREATE", action["from"], node["result"]["address"], action["value"])
        elif kind in {"suicide", "selfdestruct"}:
            result = frame("SELFDESTRUCT", action["address"], action["refundAddress"], action["balance"])
        else:
            raise ValueError("unrecognized trace type " + kind)
        if not path:
            check_root(result, receipt)
        yield result


def nested_frames(node, receipt, *, root=True):
    """Geth callTracer. A failed call rolls back its entire subtree."""
    check_trace_identity(node, receipt)
    if node.get("error"):
        if root:
            raise TraceMismatch("reverted root trace for successful receipt")
        return
    result = frame(node["type"].upper(), node["from"], node["to"], node.get("value"), node.get("input", "0x"))
    if root:
        check_root(result, receipt)
    yield result
    for child in node.get("calls", []):
        yield from nested_frames(child, receipt, root=False)


def trace_frames(rpc, receipt):
    """Try both read-only transaction trace formats. Keep unavailable distinct from zero."""
    tx_hash = receipt["transactionHash"]
    try:
        entries = rpc.call("trace_transaction", [tx_hash])
        return list(flat_frames(entries, receipt)), "trace_transaction"
    except TraceMismatch:
        raise
    except (CacheMiss, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        root = rpc.call("debug_traceTransaction", [tx_hash, {"tracer": "callTracer"}])
        return list(nested_frames(root, receipt)), "callTracer"
    except TraceMismatch:
        raise
    except (CacheMiss, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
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
            frames, source = trace_frames(rpc, r)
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


def swap_call(rpc, receipt, pool, occurrence=0, expected_count=1):
    """Read successful calls to this pool in execution order (a V3 pool locks during swap)."""
    frames, _ = trace_frames(rpc, receipt)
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
