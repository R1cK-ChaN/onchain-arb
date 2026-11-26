"""Offline checks for the arithmetic in gap.py. Run: python3 -m unittest discover -s lessons/01-two-pool-gap"""

import unittest

from gap import amount_out, best_input

USDC = 10**6
WETH = 10**18


def round_trip_profit(dx, buy, sell):
    weth = amount_out(dx, buy[0], buy[1])
    return amount_out(weth, sell[1], sell[0]) - dx


class GapTest(unittest.TestCase):
    def test_amount_out_matches_hand_calculation(self):
        # 1,000 USDC into a 2,000,000 USDC / 1,000 WETH pool.
        # 997e9 * 1000e18 // (2e12 * 1000 + 997e9)
        out = amount_out(1_000 * USDC, 2_000_000 * USDC, 1_000 * WETH)
        self.assertEqual(out, 997 * 10**9 * 1_000 * WETH // (2 * 10**15 + 997 * 10**9))

    def test_no_input_when_gap_is_inside_the_fee_band(self):
        buy = (2_000_000 * USDC, 1_000 * WETH)  # 2000.00
        sell = (2_010_000 * USDC, 1_000 * WETH)  # 2010.00, 50 bps dearer
        self.assertEqual(best_input(*buy, *sell), 0)
        self.assertLess(round_trip_profit(1_000 * USDC, buy, sell), 0)

    def test_best_input_is_the_maximum_when_gap_exceeds_fees(self):
        buy = (2_000_000 * USDC, 1_000 * WETH)  # 2000.00
        sell = (2_040_000 * USDC, 1_000 * WETH)  # 2040.00, 200 bps dearer
        dx = best_input(*buy, *sell)
        best = round_trip_profit(dx, buy, sell)
        self.assertGreater(best, 0)
        for other in (dx * 99 // 100, dx * 101 // 100):
            self.assertLess(round_trip_profit(other, buy, sell), best)


if __name__ == "__main__":
    unittest.main()
