"""Offline checks against the independent cycle sizing in lessons 1 and 11."""

import unittest
from decimal import Decimal, localcontext
from fractions import Fraction
from math import ceil, isqrt

from baselines import MAX_RESERVE
from prices import best_trade, solve, upper_wei
from replay import integer_route


def pool(address, token0, token1, r0, r1):
    return dict(address=address, token0=token0, token1=token1, r0=r0, r1=r1)


def round_trip(hops, amount):
    for x, y in hops:
        amount = 997 * y * amount // (1000 * x + 997 * amount)
    return amount


class PricesTest(unittest.TestCase):
    def test_closed_form_sets_marginal_output_value_equal_to_input_price(self):
        prices = {"A": Decimal(1), "B": Decimal(3)}
        for pair in (pool("ab", "A", "B", 700, 800), pool("ba", "B", "A", 800, 700)):
            trade = best_trade(pair, prices)
            self.assertEqual((trade.token_in, trade.token_out), ("A", "B"))
            fee = Decimal("0.997")
            denominator = 700 + fee * trade.amount_in
            derivative = 3 * fee * 700 * 800 / denominator**2
            self.assertLess(abs(1 - derivative), Decimal("1e-24"))
            expected = fee * 800 * trade.amount_in / denominator
            self.assertLess(abs(trade.amount_out - expected), Decimal("1e-24"))

    def test_fee_band_including_boundary_accepts_the_empty_route(self):
        pair = pool("ab", "A", "B", 997, 1000)
        self.assertIsNone(best_trade(pair, {"A": Decimal(1), "B": Decimal(1)}))
        self.assertEqual(upper_wei([pair], {"A": 1, "B": 1}), 0)
        solution = solve([pair], "A")
        self.assertEqual(solution.trades, [])
        self.assertEqual(solution.upper, 0)

    def test_full_and_nearly_full_reserves_bound_each_pool_at_trial_prices(self):
        prices = {"A": Decimal(1), "B": Decimal(9)}
        for capacity in (0, 1, 8):
            x, y = MAX_RESERVE - capacity, MAX_RESERVE // 3
            marked = 9 * Fraction(997 * y * capacity, 1000 * x + 997 * capacity) - capacity
            for pair in (pool("ab", "A", "B", x, y), pool("ba", "B", "A", y, x)):
                with self.subTest(capacity=capacity, token0=pair["token0"]):
                    self.assertEqual(upper_wei([pair], prices), ceil(marked))
                    trade = best_trade(pair, prices)
                    if capacity:
                        self.assertEqual((trade.token_in, trade.amount_in), ("A", capacity))
                    else:
                        self.assertIsNone(trade)

    def test_lesson_one_two_pool_input_and_profit_with_mixed_decimals(self):
        # The fee-adjusted 2,000 vs 2,040 USDC gap in lesson 1's fixture.
        x, y = 2_000_000 * 10**6, 1000 * 10**18
        z, w = 1000 * 10**18, 2_040_000 * 10**6
        pools = [pool("buy", "USDC", "WETH", x, y), pool("sell", "WETH", "USDC", z, w)]
        a, b, c = 997**2 * w * y, 1000**2 * x * z, 997 * (1000 * z + 997 * y)
        dx = (isqrt(a * b) - b) // c
        solution = solve(pools, "USDC")
        self.assertEqual(int(solution.trades[0].amount_in), dx)
        profit = round_trip([(x, y), (z, w)], dx) - dx
        swaps, _, net, _ = integer_route(pools, solution, "USDC")
        replayed = net["USDC"]
        self.assertEqual(swaps[0].amount_in, dx + 1)
        self.assertEqual(replayed, 48_111_576)
        self.assertEqual(replayed, profit)
        bound = upper_wei(pools, solution.prices)
        self.assertLessEqual(profit, bound)
        self.assertLessEqual(bound - profit, 2)  # USDC micro-units
        self.assertLess(solution.residual, Decimal("1e-8"))

    def test_lesson_eleven_three_pool_fold_reproduces_size_and_gain(self):
        eth = 10**18
        hops = [
            (1000 * eth, 2_000_000 * eth),
            (3_000_000 * eth, 1_500_000 * eth),
            (1_000_000 * eth, 1050 * eth),
        ]
        tokens = ["WETH", "A", "B", "WETH"]
        pools = [pool(str(i), tokens[i], tokens[i + 1], x, y) for i, (x, y) in enumerate(hops)]
        fee = Fraction(997, 1000)
        e0, e1 = hops[0]
        for x, y in hops[1:]:
            through = x + fee * e1
            e0, e1 = e0 * x / through, fee * e1 * y / through
        product = fee * e0 * e1
        root = Fraction(isqrt(product.numerator * product.denominator), product.denominator)
        dx = int((root - e0) / fee)
        solution = solve(pools, "WETH")
        self.assertEqual(int(solution.trades[0].amount_in), dx)
        with localcontext() as ctx:
            ctx.prec = 65
            self.assertLess(abs(solution.net["WETH"] - solution.upper), Decimal("1e-8"))
        profit = round_trip(hops, dx) - dx
        swaps, _, net, _ = integer_route(pools, solution, "WETH")
        replayed = net["WETH"]
        self.assertEqual(swaps[0].amount_in, dx + 1)
        self.assertEqual(replayed, 152_225_468_097_665_026)
        self.assertEqual(replayed, profit - 1)
        self.assertLessEqual(profit, solution.upper)
        self.assertLessEqual(upper_wei(pools, solution.prices) - profit, 2)
        self.assertLess(solution.residual, Decimal("1e-8"))

    def test_exact_certificate_bounds_any_integer_trade_even_off_the_optimum(self):
        pair = pool("ab", "A", "B", 17, 301)
        prices = {"A": 1, "B": Decimal("1.125")}
        bound = upper_wei([pair], prices)
        for amount in range(200):
            out = round_trip([(17, 301)], amount)
            self.assertGreaterEqual(bound, prices["B"] * out - amount)
        best = max(prices["B"] * round_trip([(17, 301)], dx) - dx for dx in range(200))
        self.assertLess(bound - best, 2)

    def test_solver_rejects_a_component_without_the_base_token(self):
        with self.assertRaisesRegex(ValueError, "connected"):
            solve([pool("ab", "A", "B", 20, 30)], "WETH")

    def test_iteration_limit_reports_unfinished_solve(self):
        pairs = [
            pool("wa", "W", "A", 100, 100),
            pool("ab", "A", "B", 100, 100),
            pool("bw", "B", "W", 100, 200),
        ]
        with self.assertRaisesRegex(RuntimeError, "residual"):
            solve(pairs, "W", max_iterations=0)


if __name__ == "__main__":
    unittest.main()
