"""Offline checks for the historical single input and the published comparisons."""

import unittest
from fractions import Fraction

from audit import (
    DAY, EARLIER_BLOCK, OBSERVED_BLOCK, fixed, publication_comparison,
    single_input_profit, usdc_value,
)
from census import measure_pair


class AuditTest(unittest.TestCase):
    def test_single_input_in_both_directions(self):
        # Input 29 buys 67 tokens and returns 50 wei.
        buy, sell = (100, 300, 0), (200, 200, 0)
        for venue, sushi, uni in [("SushiSwap", buy, sell), ("Uniswap V2", sell, buy)]:
            with self.subTest(venue=venue):
                pair = {"sushi_reserves": sushi, "uni_reserves": uni}
                self.assertEqual(single_input_profit(pair, venue), 21)

    def test_fractional_micro_usdc_in_the_historical_reading(self):
        # A reserve valuation can have more decimal places than a transfer.
        self.assertEqual(fixed(usdc_value(21, (4143304, 2100)), 8), "0.04143304")
        self.assertEqual(fixed(usdc_value(21, (4143304, 2100), whole_micro_usdc=True), 8),
                         "0.04143300")
        self.assertEqual(fixed(Fraction(-1, 4), 2), "-0.25")

    def audit(self, block, price=(4143304, 2100)):
        # One excluded quote equal to the gas charge. The other pair is
        # profitable only with the expanded search; its age is exactly a day.
        now, gas = DAY + 20, 21
        fixtures = [("a", (100, 300, now), (200, 200, now)),
                    ("b", (997, 2, 20), (4000, 1, 20))]
        pairs, rows = [], []
        for token, sushi, uni in fixtures:
            pairs.append({"token": token, "sushi_reserves": sushi, "uni_reserves": uni})
            row = measure_pair(sushi, uni, now, gas)
            row["token"] = token
            rows.append(row)
        header = {"hash": "0x" + "12" * 32, "timestamp": hex(now), "baseFeePerGas": "0x1"}
        counts = {"sushi": 2, "against_weth": 2, "on_both": 2}
        return publication_comparison(block, header, counts, pairs, rows, gas, price, [2, 1], 2, 1)

    def test_historical_excluded_gain_and_recent_group(self):
        result = self.audit(EARLIER_BLOCK)
        checks = result["checks"]
        self.assertEqual(checks["Single input, positive"]["observed"], 1)
        self.assertEqual(checks["Expanded inputs, positive"]["observed"], 2)
        self.assertFalse(checks["Same tokens above estimate at both choices of input"]["observed"])
        self.assertEqual(checks["Under one day, all / single-input positive / above estimate"]["observed"],
                         [1, 1, 0])
        self.assertTrue(checks["One excluded single-input gain, USDC"]["matches"])
        self.assertEqual(result["excluded_example"], {"token": "a", "profit_wei": "21"})
        missing = self.audit(EARLIER_BLOCK, price=None)
        self.assertFalse(missing["checks"]["One excluded single-input gain, USDC"]["matches"])
        self.assertIsNone(missing["excluded_example"])

    def test_figure_groups_and_mismatches_come_from_input(self):
        result = self.audit(OBSERVED_BLOCK)
        self.assertEqual(result["figure_groups"], [
            ["Under 1 day", 1, 0], ["1 to <30 days", 1, 1], ["30+ days", 0, 0],
        ])
        self.assertEqual(result["checks"]["Figure legend, positive / above"], {
            "published": [764, 29], "observed": [2, 1], "matches": False,
        })
        self.assertEqual(result["checks"]["Contract reads / successful / symbol lookups"]["observed"],
                         [3, 2, 1])
        self.assertIsNone(result["checks"]["Rank 3, token / Sushi WETH / Uni WETH / net USDC / age"]["observed"])


if __name__ == "__main__":
    unittest.main()
