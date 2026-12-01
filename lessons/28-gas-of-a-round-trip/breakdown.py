"""Attribute a successful local baseline transaction to its EVM call frames."""

from collections import Counter
from dataclasses import dataclass


# PF-103 identifies the pairs, PF-1 identifies the tokens, and PF-3 gives their order.
UNI = 0xB4E16D0168E52D35CACD2C6185B44281EC28C9DC
SUSHI = 0x397FF1542F962076D0BFE58EA045FFA2D347ACA0
USDC = 0xA0B86991C6218B36C1D19D4A2E9EB0CE3606EB48
WETH = 0xC02AAA39B223FE8D0A0E5C4F27EAD9083C756CC2
PAIR_NAMES = {UNI: "Uniswap swap", SUSHI: "SushiSwap swap"}
CALL_OPS = {"CALL", "STATICCALL", "DELEGATECALL", "CALLCODE"}
ACCOUNT_OPS = {"BALANCE", "EXTCODESIZE", "EXTCODEHASH", "EXTCODECOPY"}
ADDRESS_MASK = (1 << 160) - 1


def number(value):
    return value if isinstance(value, int) else int(value, 0)


def calldata_tokens(data):
    """PF-113 counts a zero byte once and a nonzero byte four times."""
    zeros = data.count(0)
    return zeros + 4 * (len(data) - zeros)


def bucket(parent, op, target):
    if parent == "Runner":
        if op == "CALL" and target == WETH:
            return "WETH transferFrom"
        if target in PAIR_NAMES:
            if op == "STATICCALL":
                return "Pair reserve and token reads"
            if op == "CALL":
                return PAIR_NAMES[target]
        raise ValueError("unexpected call from baseline runner")
    if op == "CALL" and parent == PAIR_NAMES[UNI] and target == USDC:
        return "USDC transfer"
    if op == "CALL" and parent == PAIR_NAMES[SUSHI] and target == WETH:
        return "WETH transfer"
    # Token balance reads belong to the swap. Proxy delegation belongs to
    # the operation that entered the proxy (transfer or balance read).
    return parent


@dataclass
class Frame:
    name: str
    storage_account: int
    entry_gas: int
    child_gas: int = 0


def summarize(tx, receipt, miner, steps):
    """Use entry/exit gas to count the instructions in each frame exactly once."""
    if number(receipt["status"]) != 1 or not steps or not tx["to"]:
        raise ValueError("expected a successful traced call")
    if tx.get("accessList") or tx.get("authorizationList") or number(tx["value"]):
        raise ValueError("expected a zero-value call with empty access and authorization lists")

    data = bytes.fromhex(tx["input"][2:])
    zeros = data.count(0)
    tokens = calldata_tokens(data)
    base, calldata = 21_000, 4 * tokens
    if number(tx["gas"]) - number(steps[0]["gas"]) != base + calldata:
        raise ValueError("trace entry gas disagrees with the transaction bytes")

    runner = int(tx["to"], 16)
    warm_accounts = {runner, int(tx["from"], 16), int(miner, 16)}
    warm_slots = set()
    cold = {"account": 0, "SLOAD": 0, "SSTORE": 0}
    execution = Counter()
    frames = []
    previous_op, target = None, None
    gross = 0
    for step in steps:
        op = step["op"]
        gas = number(step["gas"])
        depth = step["depth"] - steps[0]["depth"] + 1
        if depth == len(frames) + 1:
            if not frames:
                frames.append(Frame("Runner", runner, gas))
            else:
                if previous_op not in CALL_OPS:
                    raise ValueError("expected a call at frame entry")
                parent = frames[-1]
                context = parent.storage_account if previous_op in {"DELEGATECALL", "CALLCODE"} else target
                frames.append(Frame(bucket(parent.name, previous_op, target), context, gas))
        if depth != len(frames) or step.get("error") or op in {"REVERT", "INVALID", "CREATE", "CREATE2", "SELFDESTRUCT"}:
            raise ValueError("expected a complete, successful baseline call tree")

        frame = frames[-1]
        if op in CALL_OPS or op in ACCOUNT_OPS:
            operand = -2 if op in CALL_OPS else -1
            target = int(step["stack"][operand], 16) & ADDRESS_MASK
            if target not in warm_accounts:
                if target < 0x10000:
                    raise ValueError("this route does not use precompiles")
                cold["account"] += 1
                warm_accounts.add(target)
        elif op in {"SLOAD", "SSTORE"}:
            slot = (frame.storage_account, int(step["stack"][-1], 16))
            if slot not in warm_slots:
                cold[op] += 1
                warm_slots.add(slot)

        if op in {"STOP", "RETURN"}:
            span = frame.entry_gas - gas + number(step["gasCost"])
            execution[frame.name] += span - frame.child_gas
            frames.pop()
            if frames:
                frames[-1].child_gas += span
            else:
                gross = base + calldata + span
        previous_op = op

    charged = number(receipt["gasUsed"])
    if charged <= base + 10 * tokens:
        raise ValueError("calldata floor could obscure the applied refund")
    refund = gross - charged
    if frames or gross != base + calldata + sum(execution.values()) or min(execution.values()) < 0:
        raise ValueError("call frames do not reconcile")
    if not 0 <= refund <= gross // 5:
        raise ValueError("trace and receipt disagree on the applied refund")
    if "refund" in steps[-1] and min(number(steps[-1]["refund"]), gross // 5) != refund:
        raise ValueError("final opcode refund counter disagrees with the receipt")

    premium = 2_500 * cold["account"] + 2_000 * cold["SLOAD"] + 2_100 * cold["SSTORE"]
    return {
        "base": base, "calldata": calldata, "zero_bytes": zeros,
        "nonzero_bytes": len(data) - zeros, "execution": dict(execution),
        "gross": gross, "refund": refund, "gas_used": charged,
        "cold_accesses": cold, "cold_premium": premium,
    }


def read_receipt(rpc, tx_hash):
    receipt = rpc("eth_getTransactionReceipt", [tx_hash])
    if receipt is not None and receipt["transactionHash"].lower() != tx_hash.lower():
        raise ValueError("receipt hash disagrees with the requested transaction hash")
    return receipt


def analyze(rpc, tx_hash, confirmed_receipt=None):
    """Read the locally mined baseline transaction before reverting its snapshot."""
    tx = rpc("eth_getTransactionByHash", [tx_hash])
    receipt = read_receipt(rpc, tx_hash)
    if receipt is None or tx["hash"].lower() != tx_hash.lower():
        raise ValueError("missing baseline receipt or wrong transaction hash")
    if confirmed_receipt is not None and receipt != confirmed_receipt:
        raise ValueError("baseline receipt changed between confirmation and breakdown")
    block = rpc("eth_getBlockByHash", [receipt["blockHash"], False])
    if block["hash"] != receipt["blockHash"] or tx_hash not in block["transactions"]:
        raise ValueError("baseline block does not contain the confirmed transaction")
    trace = rpc("debug_traceTransaction", [tx_hash, {"disableStorage": True}])
    return summarize(tx, receipt, block["miner"], trace["structLogs"])
