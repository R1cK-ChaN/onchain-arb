"""Offline checks of round-trip sizing with integer swap outputs."""

import itertools
import unittest

from replay import amount_out, best_round_trip


def proceeds(size, buy, sell):
    weth = amount_out(size, *buy)
    return amount_out(weth, sell[1], sell[0])


class SizingTest(unittest.TestCase):
    def test_input_two_returns_three(self):
        buy, sell = (5, 2_500_000_000), (14, 2_500_000_000)
        self.assertEqual(proceeds(1, buy, sell), 1)
        self.assertEqual(proceeds(2, buy, sell), 3)
        self.assertEqual(best_round_trip(buy, sell), (2, 1))

    def test_matches_all_integer_inputs_in_small_pools(self):
        for reserves in itertools.product((2, 5, 14, 37), repeat=4):
            buy, sell = reserves[:2], reserves[2:]
            # The output is strictly below the second pool's USDC reserve.
            expected = max(proceeds(x, buy, sell) - x for x in range(sell[0]))
            size, gain = best_round_trip(buy, sell)
            with self.subTest(buy=buy, sell=sell):
                self.assertEqual(gain, expected)
                self.assertEqual(proceeds(size, buy, sell) - size, gain)
