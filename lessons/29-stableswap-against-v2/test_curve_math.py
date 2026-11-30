"""Offline checks for the 3pool invariant and both fee-rounding orders."""

import math
import unittest

from curve_math import CurvePool, invariant


class CurvePoolTest(unittest.TestCase):
    def setUp(self):
        self.pool = CurvePool((100 * 10**18, 100 * 10**6, 100 * 10**6), 100, 4_000_000)

    def test_invariant_when_balanced_and_empty(self):
        self.assertEqual(self.pool.xp, (100 * 10**18,) * 3)
        self.assertEqual(self.pool.d, 300 * 10**18)
        self.assertEqual(invariant((0, 0, 0), 300), 0)

    def test_imbalanced_invariant_brackets_the_real_root(self):
        pool = CurvePool((20 * 10**18, 21 * 10**6, 75 * 10**6), 100, 4_000_000)

        # Clear the denominator in the invariant equation for three coins.
        def residual(d):
            return d**4 + 27 * math.prod(pool.xp) * ((pool.ann - 1) * d - pool.ann * sum(pool.xp))

        self.assertLess(residual(pool.d), 0)
        self.assertGreater(residual(pool.d + 1), 0)

    def test_dai_output_against_the_positive_quadratic_root(self):
        balance = 100 * 10**18
        dx = 3 * 10**18
        # The third coin stays at balance, so its D / (3 * balance) factor is one.
        c = (3 * balance**2 // (balance + dx)) * balance // 300
        b_minus_d = dx - balance + balance // 100
        y = (math.isqrt(b_minus_d**2 + 4 * c) - b_minus_d) // 2
        gross = balance - y - 1
        expected = gross - gross * 4_000_000 // 10**10
        for i in (1, 2):
            self.assertEqual(self.pool.get_dy(i, 0, 3_000_000), expected)
            self.assertEqual(self.pool.exchange_dy(i, 0, 3_000_000), expected)

    def test_six_decimal_output_exposes_the_fee_rounding_order(self):
        # The same trade against the same balances differs by one micro-unit.
        trades = ((0, 1, 3 * 10**18), (0, 2, 3 * 10**18), (1, 2, 3_000_000), (2, 1, 3_000_000))
        for i, j, dx in trades:
            with self.subTest(i=i, j=j):
                self.assertEqual(self.pool.get_dy(i, j, dx), 2_997_909)
                self.assertEqual(self.pool.exchange_dy(i, j, dx), 2_997_908)

    def test_invalid_coin_and_unsigned_subtraction(self):
        for i, j in ((1, 1), (-1, 0), (0, 3)):
            with self.assertRaises(ValueError):
                self.pool.get_dy(i, j, 1)
        with self.assertRaisesRegex(ValueError, "underflow"):
            self.pool.get_dy(0, 1, 0)


if __name__ == "__main__":
    unittest.main()
