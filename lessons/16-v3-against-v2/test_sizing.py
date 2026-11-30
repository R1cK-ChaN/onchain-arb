"""Check round-trip sizing against every input in small synthetic pools."""

import unittest
from fractions import Fraction

from sizing import best_size, marginal_rate, round_trip, smooth_v3
from v3_math import Pool, Q96, WindowExhausted, quote, sqrt_at_tick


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
                exhaustive = 0
                for n in range(cap + 1):
                    out = round_trip(*args, n)
                    if out is not None:
                        exhaustive = max(exhaustive, out - n)
                self.assertEqual(gain, expected_gain)
                self.assertEqual(gain, exhaustive)
                self.assertEqual(round_trip(*args, size) - size, gain)

    def test_fractional_quote_bounds_the_integer_output_in_both_directions(self):
        for left in (True, False):
            for amount in (1, 2, 19, 20, 21, 82, 400, 1499):
                with self.subTest(left=left, amount=amount):
                    exact = quote(self.pool, left, amount).amount_out
                    self.assertGreaterEqual(smooth_v3(self.pool, left, amount), exact)

    def test_unread_word_loosens_the_bound_and_stops_the_exact_quote(self):
        narrow = Pool(Q96, 0, 10_000, 1, 500, {0: 0}, {})
        wide = Pool(Q96, 0, 10_000, 1, 500, {0: 0, 1: 0, 2: 0}, {})
        self.assertEqual(round(smooth_v3(narrow, False, 200), 6), Fraction("196.472134"))
        self.assertEqual(round(smooth_v3(wide, False, 200), 6), Fraction("195.982314"))
        with self.assertRaisesRegex(WindowExhausted, "word 1"):
            quote(narrow, False, 200)
        self.assertEqual(quote(wide, False, 200).amount_out, 192)

    def test_fee_band_includes_zero_and_its_one_unit_neighbor(self):
        for left in (True, False):
            args = (self.pool, 2000, 2000, left)
            self.assertEqual(marginal_rate(*args), Fraction(997, 1000) * Fraction(1999, 2000))
            self.assertEqual(best_size(*args), (0, 0))
            self.assertEqual(round_trip(*args, 0), 0)
            self.assertIsNone(round_trip(*args, 1))

    def test_positive_weth_can_still_round_to_zero_on_v2(self):
        self.assertGreater(quote(self.pool, True, 10).amount_out, 0)
        self.assertIsNone(round_trip(self.pool, 1_000, 10_000, True, 10))

    def test_missing_word_cannot_certify_a_positive_result(self):
        pool = Pool(Q96, 0, 40_000, 10, 500, {0: 0}, {})
        with self.assertRaises(WindowExhausted):
            best_size(pool, 1178, 1000, True)

    def test_marginal_rate_across_empty_range(self):
        liquidity = 10**24
        pool = Pool(Q96, 0, 0, 10, 500, {0: (1 << 200) | (1 << 250)},
                    {2000: liquidity, 2500: -liquidity})
        args = (pool, 10**24, 11 * 10**23, False)
        fees = Fraction(997, 1000) * Fraction(1999, 2000)
        expected = Fraction(11 * Q96**2, 10 * sqrt_at_tick(2000)**2) * fees
        self.assertEqual(marginal_rate(*args), expected)
        self.assertEqual(round_trip(*args, 10**12), 897462039866)
        self.assertEqual(best_size(*args), (0, 0))

    def test_marginal_rate_leaving_a_liquid_range_at_its_boundary(self):
        # At tick 0 the right-hand position is active. Selling token0
        # immediately leaves it and reaches the upper end of the left position.
        liquidity = 10**24
        pool = Pool(Q96, 0, liquidity, 10, 500,
                    {-1: (1 << 6) | (1 << 56), 0: 1 | (1 << 50)},
                    {-2500: liquidity, -2000: -liquidity, 0: liquidity, 500: -liquidity})
        fees = Fraction(997, 1000) * Fraction(1999, 2000)
        self.assertEqual(marginal_rate(pool, 1, 1, True),
                         fees * Fraction(sqrt_at_tick(-2000)**2, Q96**2))
        self.assertEqual(marginal_rate(pool, 1, 1, False), fees)

    def test_marginal_rate_needs_the_first_liquid_range_in_the_snapshot(self):
        pool = Pool(Q96, 0, 0, 10, 500, {0: 0}, {})
        with self.assertRaisesRegex(WindowExhausted, "word 1"):
            marginal_rate(pool, 1, 1, False)

    def test_marginal_rate_with_no_liquidity_before_the_price_limit(self):
        tick = -887271
        pool = Pool(sqrt_at_tick(tick), tick, 0, 1, 500, {tick // 256: 0}, {})
        with self.assertRaisesRegex(ValueError, "no V3 liquidity"):
            marginal_rate(pool, 1, 1, True)

    def test_marginal_rate_in_a_zero_fee_pool_uses_the_starting_price(self):
        pool = Pool(Q96, 0, 1000, 10, 0, {0: 0}, {})
        self.assertEqual(marginal_rate(pool, 1, 1, False), Fraction(997, 1000))


if __name__ == "__main__":
    unittest.main()
