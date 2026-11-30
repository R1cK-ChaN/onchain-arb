"""Offline examples for the exact-input V3 swap."""

import unittest
from math import isqrt

from v3_math import (
    Pool, Q96, WindowExhausted, next_tick, price_after_input, quote, sqrt_at_tick, swap_step,
)


class TickTest(unittest.TestCase):
    def test_tick_math_endpoints_and_one_tick(self):
        self.assertEqual(sqrt_at_tick(-887272), 4295128739)
        self.assertEqual(sqrt_at_tick(887272), 1461446703485210103287273052203988822378723970342)
        self.assertEqual(sqrt_at_tick(-1), 79224201403219477170569942574)
        self.assertEqual(sqrt_at_tick(0), Q96)
        self.assertEqual(sqrt_at_tick(1), 79232123823359799118286999568)
        with self.assertRaises(ValueError):
            sqrt_at_tick(887273)

    def test_negative_tick_and_bitmap_edges(self):
        # With spacing 10, tick -1 is between compressed ticks -1 and 0.
        pool = Pool(Q96, 0, 1, 10, 500, {-1: 1 << 255, 0: 1}, {-10: 0, 0: 0})
        self.assertEqual(next_tick(pool, -1, True), (-10, True))
        self.assertEqual(next_tick(pool, -1, False), (0, True))
        self.assertEqual(next_tick(pool, -11, True), (-2560, False))
        self.assertEqual(next_tick(pool, 0, False), (2550, False))


class SwapStepTest(unittest.TestCase):
    # Expected amounts from v3-core v1.0.0 test/SwapMath.spec.ts.
    def test_full_step_rounds_fee_up(self):
        target = isqrt((101 * Q96**2) // 100)
        price, spent, out = swap_step(Q96, target, 2 * 10**18, 10**18, 600)
        self.assertEqual(price, target)
        self.assertEqual(spent, 9975124224178055 + 5988667735148)
        self.assertEqual(out, 9925619580021728)

    def test_partial_step_uses_the_whole_input(self):
        target = isqrt(10 * Q96**2)
        price, spent, out = swap_step(Q96, target, 2 * 10**18, 10**18, 600)
        self.assertLess(price, target)
        self.assertEqual((spent, out), (10**18, 666399946655997866))

    def test_dust_input_can_all_be_fee(self):
        self.assertEqual(swap_step(Q96, 2 * Q96, 10**18, 1, 500), (Q96, 1, 0))

    def test_token0_input_uses_the_overflow_fallback_denominator(self):
        price = (1 << 159) + 123
        liquidity = (1 << 128) - 1
        amount = (1 << 100) + 123
        self.assertEqual(
            price_after_input(price, liquidity, amount, True),
            21267647931939683946836237223498088449,
        )


class WalkTest(unittest.TestCase):
    def setUp(self):
        self.pool = Pool(
            Q96, 0, 1_000_000, 10, 500,
            {-1: 1 << 255, 0: 1 << 1}, {-10: 10_000, 10: 10_000},
        )

    def test_one_crossing_in_both_directions(self):
        for left, liquidity, price in (
            (True, 990_000, 79180806072972488994385959757),
            (False, 1_010_000, 79275393560480422271114004158),
        ):
            with self.subTest(left=left):
                result = quote(self.pool, left, 600)
                self.assertEqual(result.crossings, 1)
                self.assertEqual(result.liquidity, liquidity)
                self.assertEqual(result.sqrt_price_x96, price)
                self.assertEqual(result.amount_out, 595)

    def test_exactly_enough_to_cross_includes_the_liquidity_change(self):
        before = quote(self.pool, True, 501)
        at = quote(self.pool, True, 502)
        self.assertGreater(before.sqrt_price_x96, sqrt_at_tick(-10))
        self.assertEqual(before.crossings, 0)
        self.assertEqual(at.sqrt_price_x96, sqrt_at_tick(-10))
        self.assertEqual((at.crossings, at.liquidity, at.amount_out), (1, 990_000, 499))

    def test_empty_word_boundary_still_rounds_a_step(self):
        pool = Pool(sqrt_at_tick(254), 254, 10**6, 1, 500, {0: 0, 1: 0}, {})
        result = quote(pool, False, 2000)
        # The two steps output 49 and 1894 units. One unsplit step would output 1945.
        self.assertEqual((result.amount_out, result.crossings), (1943, 0))
        self.assertEqual(result.sqrt_price_x96, 80398994886653400154013603680)

    def test_word_not_read_is_not_treated_as_empty(self):
        with self.assertRaises(WindowExhausted):
            quote(self.pool, True, 10**12)

    def test_zero_liquidity_walks_to_the_next_initialized_tick_for_free(self):
        pool = Pool(Q96, 0, 0, 10, 500, {0: 1 << 1}, {10: 1_000_000})
        result = quote(pool, False, 100)
        self.assertEqual((result.crossings, result.liquidity), (1, 1_000_000))
        self.assertEqual(result.amount_out, 98)

    def test_no_trade(self):
        result = quote(self.pool, True, 0)
        self.assertEqual((result.amount_out, result.crossings), (0, 0))
        self.assertEqual(result.sqrt_price_x96, Q96)

    def test_extreme_price_limit_can_leave_some_input_unspent(self):
        tick = -887271
        pool = Pool(sqrt_at_tick(tick), tick, 1, 1, 500, {tick // 256: 0}, {})
        result = quote(pool, True, 10**20)
        self.assertEqual(result.sqrt_price_x96, sqrt_at_tick(-887272) + 1)
        self.assertLess(result.amount_in_used, 10**20)
        self.assertGreater(result.amount_in_used, 0)
        at_limit = Pool(result.sqrt_price_x96, -887272, 1, 1, 500, {}, {})
        with self.assertRaisesRegex(ValueError, "price limit"):
            quote(at_limit, True, 1)


if __name__ == "__main__":
    unittest.main()
