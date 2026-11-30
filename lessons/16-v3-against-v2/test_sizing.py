"""Check round-trip sizing against every input in small synthetic pools."""

import unittest
from fractions import Fraction

from sizing import best_size, marginal_rate, round_trip, smooth_v3
from v3_math import Pool, Q96, WindowExhausted, quote


class SizingTest(unittest.TestCase):
    def setUp(self):
        self.pool = Pool(
            Q96, 0, 40_000, 10, 500,
            {-1: (1 << 255) | (1 << 252), 0: (1 << 1) | (1 << 4)},
            {-40: 2000, -10: -10_000, 10: 10_000, 40: -2000},
        )

    def test_best_on_each_route_against_exhaustive_search(self):
        # The smooth peak and its immediate neighbors miss the exact maximum
        # in both cases. These trades pass initialized tick boundaries.
        for reserve0, reserve1, v3_first, expected_gain in (
            (1178, 1000, True, 2),
            (1000, 1206, False, 4),
        ):
            with self.subTest(v3_first=v3_first):
                args = (self.pool, reserve0, reserve1, v3_first)
                size, gain = best_size(*args)
                # V2 pays less than its output reserve. V3's initial rate in
                # this fixture is 1:1, so the bound also covers V2 going first.
                cap = reserve0 if v3_first else reserve1
                exhaustive = max(round_trip(*args, n) - n for n in range(cap + 1))
                self.assertEqual(gain, expected_gain)
                self.assertEqual(gain, exhaustive)
                self.assertEqual(round_trip(*args, size) - size, gain)

    def test_fractional_quote_bounds_the_integer_output_in_both_directions(self):
        for left in (True, False):
            for amount in (1, 2, 19, 20, 21, 82, 400, 1499):
                with self.subTest(left=left, amount=amount):
                    exact = quote(self.pool, left, amount).amount_out
                    self.assertGreaterEqual(smooth_v3(self.pool, left, amount), exact)

    def test_fee_band_includes_zero_and_its_one_unit_neighbor(self):
        for left in (True, False):
            args = (self.pool, 2000, 2000, left)
            self.assertEqual(marginal_rate(*args), Fraction(997, 1000) * Fraction(1999, 2000))
            self.assertEqual(best_size(*args), (0, 0))
            self.assertEqual(round_trip(*args, 0), 0)
            self.assertEqual(round_trip(*args, 1), 0)

    def test_missing_word_cannot_certify_a_positive_result(self):
        pool = Pool(Q96, 0, 40_000, 10, 500, {0: 0}, {})
        with self.assertRaises(WindowExhausted):
            best_size(pool, 1178, 1000, True)


if __name__ == "__main__":
    unittest.main()
