import unittest

from breakdown import UNI, USDC, analyze, summarize


def step(depth, op, gas, *operands):
    # Only the operands inspected by the analyzer appear in this fixture.
    return {"depth": depth, "op": op, "gas": gas, "gasCost": 0,
            "stack": [hex(x) for x in operands]}


class BreakdownTest(unittest.TestCase):
    def setUp(self):
        self.tx = {"input": "0x00ff", "to": "0x50000", "from": "0x60000",
                   "gas": hex(80_000), "value": "0x0"}
        self.receipt = {"status": "0x1", "gasUsed": hex(35_520)}
        self.steps = [
            step(1, "EXTCODESIZE", 58_980, UNI),
            step(1, "CALL", 56_380, UNI, 50_000),
            step(2, "SLOAD", 50_000, 7),
            step(2, "CALL", 47_900, USDC, 45_000),
            step(3, "SLOAD", 45_000, 7),
            step(3, "DELEGATECALL", 42_900, 0x70000, 39_500),
            step(4, "SLOAD", 39_500, 7),
            step(4, "SSTORE", 39_400, 8),
            step(4, "SSTORE", 34_400, 8),
            step(4, "RETURN", 34_300),
            step(3, "RETURN", 35_100),
            step(2, "RETURN", 35_400),
            dict(step(1, "STOP", 41_680), refund=2_800),
        ]

    def report(self):
        return summarize(self.tx, self.receipt, "0x80000", self.steps)

    def test_accounts_for_proxy_storage_and_nested_transfer_once(self):
        report = self.report()
        self.assertEqual(report["execution"], {
            "Runner": 2_700, "Uniswap swap": 4_700, "USDC transfer": 9_900,
        })
        self.assertEqual(report["cold_accesses"], {"account": 3, "SLOAD": 2, "SSTORE": 1})
        self.assertEqual(report["cold_premium"], 13_600)
        self.assertEqual((report["calldata"], report["gross"], report["refund"]), (20, 38_320, 2_800))
        self.assertEqual(report["gross"] - report["refund"], report["gas_used"])

    def test_rejects_return_from_incomplete_trace(self):
        self.steps.pop()
        with self.assertRaisesRegex(ValueError, "call frames"):
            self.report()

    def test_rejects_receipt_with_wrong_refund(self):
        self.receipt["gasUsed"] = hex(35_521)
        with self.assertRaisesRegex(ValueError, "refund counter"):
            self.report()

    def test_analyze_rejects_receipt_for_another_transaction(self):
        requested = f"0x{1:064x}"
        self.tx["hash"] = requested
        self.receipt.update(transactionHash=requested, blockHash=f"0x{3:064x}")
        replies = {"eth_getTransactionByHash": self.tx, "eth_getTransactionReceipt": self.receipt,
                   "eth_getBlockByHash": {"miner": "0x80000"},
                   "debug_traceTransaction": {"structLogs": self.steps}}

        def rpc(method, params):
            if method == "eth_getTransactionReceipt":
                self.assertEqual(params, [requested])
            return replies[method]

        self.assertEqual(analyze(rpc, requested)["gas_used"], 35_520)
        self.receipt["transactionHash"] = f"0x{2:064x}"
        with self.assertRaisesRegex(ValueError, "hash"):
            analyze(rpc, requested)


if __name__ == "__main__":
    unittest.main()
