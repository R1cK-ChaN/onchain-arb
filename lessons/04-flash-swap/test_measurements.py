"""Small synthetic replies that exercise the evidence comparisons without a fork."""

import unittest

import measurements as m


def result(suite, name, logs):
    return {"test.sol:" + suite: {"test_results": {name + "()": {
        "status": "Success", "decoded_logs": ["fork block: 26499359", *logs],
    }}}}


class MeasurementsTest(unittest.TestCase):
    def test_multicall_reserves_preserve_pool_order_and_reject_failed_calls(self):
        words = [32, 2, 64, 256, 1, 64, 96, 11, 12, 13, 1, 64, 96, 21, 22, 23]
        def calldata():
            return "0x" + "".join(f"{word:064x}" for word in words)

        self.assertEqual(m.decode_reserves(calldata()), (11, 12, 21, 22))
        words[10] = 0
        with self.assertRaisesRegex(ValueError, "getReserves"):
            m.decode_reserves(calldata())

    def test_decoded_log_preserves_wei_and_rejects_ambiguity(self):
        logs = {"decoded_logs": ["profit: 123.000000000000000001"]}
        self.assertEqual(m.named_int(logs, "profit", 18), 123 * m.ETH + 1)
        with self.assertRaisesRegex(ValueError, "precision"):
            m.named_int(logs, "profit", 6)
        logs["decoded_logs"].append("profit: 123")
        with self.assertRaisesRegex(ValueError, "one"):
            m.named_int(logs, "profit", 18)

    def test_historical_comparison_reports_mismatches_and_checks_reserves(self):
        gas_label = "gas used by the call, without the 21,000 base"
        # Tiny pools, no initial sale: 6 wei buys 11 micro-USDC, which buys 8 wei.
        reserves = (2000, 1000, 1300, 1000)
        funded = result("TwoPoolArbTest", "test_AfterLargeTrade_RoundTripEarnsExactlyThePredictedProfit", [
            f"{gas_label}: 100", "large trade sold (WETH): 0",
            "best input (WETH): 0.000000000000000006", "actual profit (WETH): 0.000000000000000002",
        ])
        flash = result("FlashSwapArbTest", "test_WithNothing_FlashRoundTripEarnsTheLesson3Profit", [
            f"{gas_label}: 103", "round-trip size (WETH): 0.000000000000000006",
            "trader's WETH after: 0.000000000000000002",
        ])
        rounded = {name: dict(paid=6, middle=11, profit=2) for name in ("funded", "flash")}
        rows = m.historical_comparisons(funded, flash, reserves, 0, rounded)
        self.assertIn(("original extra flash gas", 91_067, 3), rows)
        self.assertIn(("original funded USDC output (micro-USDC)", 7_479_709_944, 11), rows)
        with self.assertRaisesRegex(ValueError, "pinned reserves"):
            m.historical_comparisons(funded, flash, (2000, 1000, 1500, 1000), 0, rounded)

    def test_skipped_or_wrong_block_suite_cannot_support_measurements(self):
        fixture = result("Contract", "testOne", [])
        with self.assertRaisesRegex(ValueError, "Incorrect fork block"):
            m.suite(fixture, "Contract", ["testOne"], m.CURRENT)
        fixture["test.sol:Contract"]["test_results"]["testOne()"]["status"] = "Skipped"
        with self.assertRaisesRegex(ValueError, "did not pass"):
            m.suite(fixture, "Contract", ["testOne"], m.LEGACY)


if __name__ == "__main__":
    unittest.main()
