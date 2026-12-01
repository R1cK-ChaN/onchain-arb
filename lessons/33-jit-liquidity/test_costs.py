import unittest

from costs import (
    block_residual, fetch_cost_block, flat_frames, recipient_flows, swap_call, transaction_costs,
)
from events import BURN, MINT, SWAP, decode_log, find_candidates
from scan import analyze_block
from test_events import raw


MINER = "0x" + "11" * 20
LP = "0x" + "22" * 20
POOL = "0x" + "33" * 20
TX = "0x" + "44" * 32
BLOCK = "0x" + "55" * 32


class FakeRpc:
    def __init__(self, **replies):
        self.replies = replies
        self.calls = []

    def call(self, method, params, *, independent=False, anchor=None):
        self.calls.append((method, params))
        if method not in self.replies:
            raise RuntimeError("trace method unavailable")
        reply = self.replies[method]
        return reply(params) if callable(reply) else reply


def receipt():
    return dict(transactionHash=TX, blockHash=BLOCK, status="0x1", gasUsed=hex(32),
                effectiveGasPrice=hex(17), to=MINER, logs=[], logsBloom="0x0",
                cumulativeGasUsed=hex(32), **{"from": LP})


def block():
    return dict(hash=BLOCK, difficulty="0x0", miner=MINER, transactions=[TX],
                parentHash="0x" + "66" * 32, logsBloom="0x0", baseFeePerGas=hex(13), withdrawals=[])


def call(path, sender, to, value=0, children=0, kind="call", data="0x"):
    return {
        "type": "call", "traceAddress": path, "transactionHash": TX, "subtraces": children,
        "action": {"callType": kind, "from": sender, "to": to, "value": hex(value), "input": data},
    }


def swap_data(direction, amount, limit):
    words = [int(LP, 16), int(direction), amount % (1 << 256), limit, 160, 0]
    return "0x128acb08" + "".join(f"{w:064x}" for w in words)


class CostsTest(unittest.TestCase):
    def test_cross_account_eth_transfers_and_rolled_back_subtree(self):
        entries = [
            call([], LP, POOL, children=7),
            call([0], POOL, MINER, 45),
            call([1], MINER, LP, 3),
            dict(call([2], POOL, MINER, 50, children=1), error="Reverted"),
            call([2, 0], LP, MINER, 90),
            call([3], LP, MINER, 45, kind="delegatecall"),
            call([4], LP, MINER, 45, kind="callcode"),
            {"type": "suicide", "traceAddress": [5], "subtraces": 0,
             "action": {"address": LP, "refundAddress": MINER, "balance": "0x8"}},
            {"type": "create", "traceAddress": [6], "subtraces": 0,
             "action": {"from": LP, "value": "0x2"}, "result": {"address": MINER}},
            {"type": "reward", "action": {"author": MINER, "value": "0x100"}},
        ]
        self.assertEqual(recipient_flows(flat_frames(reversed(entries), dict(receipt(), to=POOL)), MINER), (55, 3))

    def test_missing_trace_children_are_unknown(self):
        rpc = FakeRpc(trace_transaction=[call([], LP, MINER, 13, children=1)])
        result = transaction_costs(rpc, block(), [receipt()], [TX])
        self.assertIsNone(result["direct_wei"])
        self.assertIsNone(result["cost_wei"])
        self.assertEqual(result["gas_wei"], 32 * 17)
        self.assertEqual(result["missing_trace_hashes"], [TX])

    def test_deduplicate_repeated_transaction_and_handle_blob_fees(self):
        rpc = FakeRpc(trace_transaction=[call([], LP, MINER, 13)])
        r = dict(receipt(), type="0x3", blobGasUsed="0x4", blobGasPrice="0x5")
        result = transaction_costs(rpc, block(), {TX: r}, [TX, TX])
        self.assertEqual(len(rpc.calls), 1)
        self.assertEqual(result["gas_used"], 32)
        self.assertEqual(result["execution_gas_wei"], 544)
        self.assertEqual(result["blob_gas_wei"], 20)
        self.assertEqual(result["priority_wei"], 128)
        self.assertEqual(result["gas_wei"], 564)
        self.assertEqual(result["direct_wei"], 13)
        self.assertEqual(result["cost_wei"], 577)

    def test_shared_transaction_exposes_whole_cost_and_leaves_allocation_open(self):
        rpc = FakeRpc(trace_transaction=[call([], LP, MINER, 13)])
        result = transaction_costs(rpc, block(), [receipt()], [TX], [TX])
        self.assertEqual(result["direct_wei"], 13)
        self.assertEqual(result["shared_hashes"], [TX])
        self.assertIsNone(result["cost_wei"])

    def test_geth_fallback_and_reverted_receipt(self):
        call_tree = {
            "from": LP, "to": POOL, "type": "CALL", "value": "0x0", "calls": [
                {"from": POOL, "to": MINER, "type": "CALL", "value": "0x8", "error": "Reverted",
                 "calls": [{"from": LP, "to": MINER, "type": "CALL", "value": "0x40"}]},
                {"from": POOL, "to": MINER, "type": "STATICCALL"},
                {"from": POOL, "to": MINER, "type": "SELFDESTRUCT", "value": "0x17"},
            ],
        }
        rpc = FakeRpc(debug_traceTransaction=call_tree)
        result = transaction_costs(rpc, block(), [dict(receipt(), to=POOL)], [TX])
        self.assertEqual(result["direct_wei"], 23)
        self.assertEqual(result["txs"][0]["trace_method"], "callTracer")
        rpc = FakeRpc()
        result = transaction_costs(rpc, block(), [dict(receipt(), status="0x0")], [TX])
        self.assertEqual(result["direct_wei"], 0)
        self.assertEqual(result["cost_wei"], 544)
        self.assertEqual(rpc.calls, [])

    def test_proof_of_stake_balance_residual(self):
        b = block()
        b["withdrawals"] = [{"address": MINER, "amount": "0x1"}, {"address": LP, "amount": "0x2"}]
        r = dict(receipt(), **{"from": MINER})
        before = 123456
        after = before + 10**9 + 128 - 544 + 81
        self.assertEqual(block_residual(b, [r], before, after), 81)
        with self.assertRaisesRegex(ValueError, "complete"):
            block_residual(b, [], before, after)
        with self.assertRaisesRegex(ValueError, "different block"):
            block_residual(b, [dict(r, blockHash="0x99")], before, after)
        self.assertIsNone(block_residual(dict(b, difficulty="0x1"), [r], before, after))

    def test_fetch_complete_block_with_pinned_balance_reads(self):
        b = dict(block(), number="0x40", gasUsed="0x20")
        r = dict(receipt(), blockNumber="0x40", transactionIndex="0x0")
        balances = {b["parentHash"]: "0x0", b["hash"]: hex(128 + 23)}
        rpc = FakeRpc(eth_getBlockByNumber=b, eth_getBlockReceipts=[r],
                      eth_getBalance=lambda params: balances[params[1]["blockHash"]])
        self.assertEqual(fetch_cost_block(rpc, 64, [TX]), (b, {TX: r}, 23))
        self.assertEqual(rpc.calls, [
            ("eth_getBlockByNumber", ["0x40", False]), ("eth_getBlockReceipts", [BLOCK]),
            ("eth_getBalance", [MINER, {"blockHash": b["parentHash"], "requireCanonical": True}]),
            ("eth_getBalance", [MINER, {"blockHash": BLOCK, "requireCanonical": True}]),
        ])

    def test_receipt_fallback_detects_omitted_swap_transaction(self):
        number = 20_001_540
        ticks = [1, -120, 60]
        mint = raw(MINT, 14, ticks, [2, 100, 20, 200])
        swaps = [raw(SWAP, i, [2, 3], [-11, 41, 1 << 96, 1000, -5]) for i in (31, 37, 42)]
        burn = raw(BURN, 69, ticks, [100, 10, 230])
        logs = [dict(log, blockNumber=hex(number), blockHash=BLOCK) for log in [mint, *swaps, burn]]
        receipts = {}
        next_log = 0
        for slot, log in enumerate(logs):
            log["transactionIndex"] = hex(slot)
            index = int(log["logIndex"], 16)
            padding = [dict(log, address=MINER, logIndex=hex(offset), topics=[], data="0x")
                       for offset in range(next_log, index)]
            receipts[log["transactionHash"]] = dict(receipt(), transactionHash=log["transactionHash"],
                blockNumber=hex(number), transactionIndex=hex(slot), cumulativeGasUsed=hex(32 * (slot + 1)),
                logsBloom="0x1", logs=[*padding, log])
            next_log = index + 1
        for swap in swaps:
            receipts[swap["transactionHash"]]["from"] = "0x" + "66" * 20
        header = dict(block(), number=hex(number), transactions=list(receipts), gasUsed=hex(32 * len(logs)),
                      logsBloom="0x1")
        filtered = [log for log in logs if log["logIndex"] != hex(42)]
        candidates = find_candidates(map(decode_log, filtered))
        visible_receipts = [receipts[log["transactionHash"]] for log in filtered]
        for batch in ({}, {"eth_getBlockReceipts": visible_receipts}):
            with self.subTest(batch_available=bool(batch)):
                rpc = FakeRpc(eth_getBlockByNumber=header,
                              eth_getTransactionReceipt=lambda params: receipts[params[0]], **batch)
                with self.assertRaisesRegex(ValueError, "pool log scan and receipts disagree"):
                    analyze_block(rpc, number, filtered, candidates, {mint["address"]: {}})

    def test_individual_receipt_must_match_pinned_index(self):
        b = dict(block(), number="0x40")
        r = dict(receipt(), blockNumber="0x40", transactionIndex="0x0")
        rpc = FakeRpc(eth_getBlockByNumber=b, eth_getTransactionReceipt=dict(r, transactionIndex="0x1"))
        with self.assertRaisesRegex(ValueError, "pinned block"):
            fetch_cost_block(rpc, 64, [TX])

    def test_two_pool_calls_in_one_transaction_decode_signed_amount_and_limit(self):
        entries = [
            call([], LP, MINER, children=3),
            call([0], LP, POOL, data=swap_data(True, 72, 910)),
            dict(call([1], LP, POOL, data=swap_data(True, 12, 530)), error="Reverted"),
            call([2], LP, POOL, data=swap_data(False, -43, 1201)),
        ]
        rpc = FakeRpc(trace_transaction=entries)
        self.assertEqual(swap_call(rpc, receipt(), POOL, 1, 2), (False, -43, 1201))
        self.assertEqual(swap_call(rpc, receipt(), POOL, 0, 2), (True, 72, 910))
        self.assertIsNone(swap_call(rpc, receipt(), POOL, 0, 1))
        self.assertIsNone(swap_call(rpc, receipt(), POOL, 2, 2))


if __name__ == "__main__":
    unittest.main()
