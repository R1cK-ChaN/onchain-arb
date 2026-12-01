import unittest

from flows import TRANSFER
from measure import check_receipt_events, measure_transaction, summarize
from receipts import LIQUIDATION_CALL, MORPHO, MORPHO_FLASH, V3_SWAP_CALL, V3_SWAP_CALLBACK
from rpc import ReadError
from state import POOL, WETH, decode_event
from test_flows import log as flow_log
from test_receipts import event as evidence_log
from test_state import DEBT, LIQUIDATOR, USER, make_log


class MeasurementTest(unittest.TestCase):
    def setUp(self):
        block_hash = "0x" + "12" * 32
        log = {**make_log(), "blockNumber": hex(20_460_019), "transactionIndex": hex(25),
               "blockHash": block_hash}
        self.logs = [log, {**log, "logIndex": "0x41"}]
        self.events = [{**decode_event(l), "block_hash": block_hash} for l in self.logs]
        self.receipt = {
            "blockHash": block_hash, "blockNumber": log["blockNumber"], "from": USER, "to": DEBT,
            "transactionIndex": log["transactionIndex"], "transactionHash": log["transactionHash"],
            "status": "0x1", "gasUsed": "0x4", "effectiveGasPrice": "0x7", "logs": self.logs,
            "cumulativeGasUsed": "0x68", "logsBloom": "0x" + "01" * 256,
        }
        self.block = {
            "number": log["blockNumber"], "hash": block_hash, "miner": WETH,
            "transactions": [f"0x{index:064x}" for index in range(25)]
                            + [log["transactionHash"], "0x" + "cd" * 32],
            "baseFeePerGas": "0x5",
        }
        self.market = {"assets": {
            WETH: {"symbol": "WETH", "decimals": 18, "price": 10**18},
            DEBT: {"symbol": "USDC", "decimals": 6, "price": 10**8},
        }}
        self.history = {(20_460_019, USER): {"status": "lookback_limit"}}

    def measure_payment(self, payment, missing=None, *, replay=None):
        def call(path, children, sender, target, selector="", wei=0):
            return {"traceAddress": path, "subtraces": children, "type": "call",
                    "action": {"from": sender, "to": target, "callType": "call",
                               "input": selector, "value": hex(wei)}}

        def trace_rpc(method, params):
            if method == missing:
                raise ReadError(f"{method} unavailable")
            if method == "eth_getTransactionReceipt":
                return self.receipt
            if method == "trace_transaction":
                return [
                    call([], 2, USER, DEBT),
                    call([0], 1, DEBT, WETH, V3_SWAP_CALL),
                    call([0, 0], 1, WETH, DEBT, V3_SWAP_CALLBACK),
                    call([0, 0, 0], 0, DEBT, POOL, LIQUIDATION_CALL),
                    call([1], 0, DEBT, WETH, wei=payment),
                ]
            self.assertEqual(method, "trace_replayTransaction")
            if replay is not None:
                return replay
            return {"stateDiff": {USER: {"nonce": {"*": {"from": "0x2", "to": "0x3"}}},
                                  WETH: {"balance": {"+": hex(8 + payment)}}}}

        return measure_transaction(lambda method, params, *, decode: decode(self.receipt), trace_rpc, self.block, self.market,
                                   self.events, self.history)

    def test_two_events_one_gas_bill_and_one_direct_payment(self):
        tx = self.measure_payment(3)
        summary = summarize([tx])
        self.assertEqual((summary["events"], summary["transactions"]), (2, 1))
        self.assertEqual(summary["bonus_usd8"], 2 * tx["events"][0]["bonus_usd8"])
        self.assertEqual(summary["gas_fee_wei"], 28)
        self.assertEqual(summary["tip_usd8"], 8)
        self.assertEqual(summary["direct_usd8"], 3)
        self.assertEqual(summary["residual_usd8"], summary["bonus_usd8"] - 31)
        self.assertEqual(summary["balance_checks"], 1)

    def test_non_liquidation_log_identity_order_removal_and_bloom(self):
        extra = {**self.logs[0], **flow_log(DEBT, TRANSFER, [POOL, LIQUIDATOR], 11), "logIndex": "0x42"}
        for change in ({"transactionHash": self.block["transactions"][26]}, {"transactionIndex": "0x1a"},
                       {"blockNumber": hex(20_460_020)}, {"blockHash": self.block["transactions"][26]},
                       {"logIndex": "0x41"}, {"logIndex": "0x43"},
                       {**evidence_log(MORPHO_FLASH, MORPHO, 2, [1]), "removed": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.receipt["logs"] = [*self.logs, {**extra, **change}]
                self.measure_payment(3)
        self.receipt["logs"] = self.logs
        self.receipt["logsBloom"] = "0x" + "00" * 256
        with self.assertRaisesRegex(ValueError, "bloom"):
            self.measure_payment(3)

    def test_wrong_header_height_or_duplicate_hash(self):
        self.block["number"] = self.receipt["blockNumber"] = hex(20_460_020)
        with self.subTest(case="height"), self.assertRaisesRegex(ValueError, "Unexpected block"):
            self.measure_payment(3)
        self.block["number"] = self.receipt["blockNumber"] = hex(20_460_019)
        self.block["transactions"][26] = self.block["transactions"][25]
        with self.subTest(case="duplicate"), self.assertRaisesRegex(ValueError, "(?i)duplicate"):
            self.measure_payment(3)

    def test_missing_call_trace_leaves_amounts_and_counts_unknown(self):
        # Payment and callback at block 20,460,019, index 25.
        payment = 1_409_567_822_943_707
        control = self.measure_payment(payment)
        tx = self.measure_payment(payment, "trace_transaction")
        self.assertEqual(control["direct_wei"], payment)
        self.assertIs(control["v3_swap_callback_liquidation"], True)
        summary = summarize([tx])
        self.assertEqual(summary["burn_wei"], 20)
        self.assertIsNone(summary["direct_wei"])
        self.assertIsNone(summary["residual_usd8"])
        self.assertIsNone(summary["actor_net_usd8"])
        for rows, expected in (
                ([control], (1, 1)), ([tx], (None, None)), ([control, tx], (None, None))):
            with self.subTest(rows=len(rows), expected=expected):
                counts = summarize(rows)
                self.assertEqual(
                    (counts["txs_with_direct_payment"], counts["v3_swap_callback_txs"]), expected)

    def test_missing_state_diff_preserves_payment_and_actor_flow(self):
        payment = 1_409_567_822_943_707
        tx = self.measure_payment(payment, "trace_replayTransaction")
        self.assertEqual(tx["direct_wei"], payment)
        self.assertIs(tx["v3_swap_callback_liquidation"], True)
        self.assertEqual(tx["residual_usd8"], tx["bonus_usd8"] - 28 - payment)
        self.assertEqual(tx["actor_net_usd8"], -28)
        self.assertFalse(tx["balance_checked"])
        self.assertEqual(tx["missing_reads"], ["trace_replayTransaction unavailable"])

    def test_null_state_diff_preserves_trace_and_reports_missing_check(self):
        payment = 1_409_567_822_943_707
        control = self.measure_payment(payment)
        tx = self.measure_payment(payment, replay={"stateDiff": None})
        for field in ("direct_wei", "residual_usd8", "actor_net_usd8", "v3_swap_callback_liquidation"):
            self.assertEqual(tx[field], control[field])
        self.assertFalse(tx["balance_checked"])
        self.assertEqual(summarize([tx])["balance_checks"], 0)
        self.assertIn("stateDiff", tx["missing_reads"][0])

    def test_receipt_hash_must_match_requested_hash_even_if_block_slot_agrees(self):
        other_hash = "0x" + "ef" * 32
        self.receipt["transactionHash"] = other_hash
        self.block["transactions"][25] = other_hash
        with self.assertRaisesRegex(ValueError, "hash"):
            self.measure_payment(3)

    def test_unpriced_nonzero_transfer_makes_transaction_and_window_net_unknown(self):
        priced = self.measure_payment(3)
        self.assertEqual(priced["actor_net_usd8"], -28)
        asset = "0x" + "55" * 20
        self.logs.append({**self.logs[0], **flow_log(asset, TRANSFER, [LIQUIDATOR, POOL], 11),
                          "logIndex": "0x42"})
        tx = self.measure_payment(3)
        self.assertEqual(tx["actor_flows_raw"][asset], -11)
        self.assertIsNone(tx["actor_flows_usd8"][asset])
        self.assertIsNone(tx["actor_net_usd8"])
        self.assertIsNone(summarize([priced, tx])["actor_net_usd8"])

    def test_matching_range_and_receipt_logs_must_agree_with_receipt_index(self):
        self.receipt["logs"][1]["transactionIndex"] = hex(26)
        self.events[1]["tx_index"] = 26
        with self.assertRaisesRegex(ValueError, "index"):
            check_receipt_events(self.receipt, self.events)

    def test_receipt_must_match_both_logs_and_amounts(self):
        with self.assertRaises(ValueError):
            check_receipt_events(self.receipt, self.events[:1])
        with self.assertRaises(ValueError):
            check_receipt_events(self.receipt, [self.events[0], {**self.events[1], "debt_repaid": 0}])


if __name__ == "__main__":
    unittest.main()
