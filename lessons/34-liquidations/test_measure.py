import unittest

from measure import check_receipt_events, measure_transaction, summarize
from rpc import ReadError
from state import WETH, decode_event
from test_state import DEBT, USER, make_log


class MeasurementTest(unittest.TestCase):
    def setUp(self):
        block_hash = "0x" + "12" * 32
        log = {**make_log(), "blockHash": block_hash}
        self.logs = [log, {**log, "logIndex": "0x41"}]
        self.events = [{**decode_event(l), "block_hash": block_hash} for l in self.logs]
        self.receipt = {
            "blockHash": block_hash, "blockNumber": "0x64", "from": USER, "to": DEBT,
            "transactionIndex": "0xb", "transactionHash": log["transactionHash"],
            "status": "0x1", "gasUsed": "0x4", "effectiveGasPrice": "0x7", "logs": self.logs,
        }
        self.block = {
            "number": "0x64", "hash": block_hash, "miner": WETH,
            "transactions": [None] * 11 + [log["transactionHash"]], "baseFeePerGas": "0x5",
        }
        self.market = {"assets": {
            WETH: {"symbol": "WETH", "decimals": 18, "price": 10**18},
            DEBT: {"symbol": "USDC", "decimals": 6, "price": 10**8},
        }}
        self.history = {(100, USER): {"status": "lookback_limit"}}

    def test_two_events_one_gas_bill_and_one_direct_payment(self):
        def trace_rpc(method, params):
            if method == "trace_transaction":
                return [
                    {"traceAddress": [], "subtraces": 1, "type": "call",
                     "action": {"from": USER, "to": DEBT, "callType": "call", "value": "0x0"}},
                    {"traceAddress": [0], "subtraces": 0, "type": "call",
                     "action": {"from": DEBT, "to": WETH, "callType": "call", "value": "0x3"}},
                ]
            self.assertEqual(method, "trace_replayTransaction")
            return {"stateDiff": {USER: {"nonce": {"*": {"from": "0x2", "to": "0x3"}}},
                                  WETH: {"balance": {"+": "0xb"}}}}

        tx = measure_transaction(lambda m, p: self.receipt, trace_rpc, self.block, self.market,
                                 self.events, self.history)
        summary = summarize([tx])
        self.assertEqual((summary["events"], summary["transactions"]), (2, 1))
        self.assertEqual(summary["bonus_usd8"], 2 * tx["events"][0]["bonus_usd8"])
        self.assertEqual(summary["gas_fee_wei"], 28)
        self.assertEqual(summary["tip_usd8"], 8)
        self.assertEqual(summary["direct_usd8"], 3)
        self.assertEqual(summary["residual_usd8"], summary["bonus_usd8"] - 31)
        self.assertEqual(summary["balance_checks"], 1)

    def test_missing_trace_does_not_become_zero_cost(self):
        def unavailable(method, params):
            raise ReadError("Trace unavailable")
        tx = measure_transaction(lambda m, p: self.receipt, unavailable, self.block, self.market,
                                 self.events, self.history)
        summary = summarize([tx])
        self.assertEqual(summary["burn_wei"], 20)
        self.assertIsNone(summary["direct_wei"])
        self.assertIsNone(summary["residual_usd8"])
        self.assertIsNone(summary["actor_net_usd8"])

    def test_receipt_must_match_both_logs_and_amounts(self):
        with self.assertRaises(ValueError):
            check_receipt_events(self.receipt, self.events[:1])
        with self.assertRaises(ValueError):
            check_receipt_events(self.receipt, [self.events[0], {**self.events[1], "debt_repaid": 0}])


if __name__ == "__main__":
    unittest.main()
