"""Offline checks for the arithmetic in gap.py. Run: python3 -m unittest discover -s lessons/01-two-pool-gap"""

from itertools import product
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

    def test_one_micro_usdc_breaks_even_but_two_make_a_profit(self):
        buy = (5, 2_500_000_000)
        sell = (14, 2_500_000_000)
        for dx, weth, back in ((1, 415_624_478, 1), (2, 712_753_788, 3)):
            self.assertEqual(amount_out(dx, *buy), weth)
            self.assertEqual(amount_out(weth, sell[1], sell[0]), back)
        self.assertEqual(best_input(*buy, *sell), 2)

    def test_best_input_can_be_farther_from_the_continuous_peak(self):
        buy = (2, 4)
        sell = (42, 2)
        # The continuous peak is between 3 and 4. At 7 the first hop buys 3 wei.
        self.assertEqual(best_input(*buy, *sell), 7)
        self.assertEqual(round_trip_profit(7, buy, sell), 18)

    def test_maximum_profit_matches_exhaustive_search(self):
        for reserves in product((1, 2, 5, 14, 42), repeat=4):
            buy, sell = reserves[:2], reserves[2:]
            # No input >= the sell pool's entire USDC reserve can earn a profit.
            expected = max(round_trip_profit(dx, buy, sell) for dx in range(sell[0]))
            dx = best_input(*reserves)
            self.assertEqual(round_trip_profit(dx, buy, sell), expected, reserves)
            if expected == 0:
                self.assertEqual(dx, 0, reserves)

    def test_best_input_is_the_maximum_when_gap_exceeds_fees(self):
        buy = (2_000_000 * USDC, 1_000 * WETH)  # 2000.00
        sell = (2_040_000 * USDC, 1_000 * WETH)  # 2040.00, 200 bps dearer
        dx = best_input(*buy, *sell)
        self.assertEqual(round_trip_profit(dx, buy, sell), 48_111_576)


if __name__ == "__main__":
    unittest.main()
