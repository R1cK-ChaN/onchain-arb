import unittest
from dataclasses import replace

from baselines import MAX_RESERVE, cycle_baselines
from prices import solve, upper_wei
from replay import Swap, funding_order, integer_route, replay


def pool(address, a, b, x, y):
    return dict(address=address, token0=a, token1=b, r0=x, r1=y)


class ReplayTests(unittest.TestCase):
    def test_joint_route_balances_a_sale_at_the_reserve_limit(self):
        k, u = 10**16, 10**30
        for buy, sell in (("a", "b"), ("b", "a")):
            with self.subTest(buy=buy):
                pools = [pool(buy, "W", "A", 997 * k, 4000 * u),
                         pool(sell, "W", "A", 9000 * k, 3988 * u)]
                cycle_gain = cycle_baselines(pools, "W").best_profit
                self.assertEqual(cycle_gain, 16_518_719_506_223_475_190)
                solution = solve(pools, "W")
                swaps, upfront, net, note = integer_route(pools, solution, "W")
                self.assertIsNone(note)
                self.assertEqual(net["W"], 16_518_719_506_223_475_191)
                self.assertEqual([s.pool for s in swaps], [buy, sell])
                self.assertLessEqual(3988 * u + swaps[1].amount_in, MAX_RESERVE)
                self.assertEqual(set(upfront), {"W"})
                self.assertEqual(net, replay(pools, swaps, upfront))
                self.assertEqual(upper_wei(pools, solution.prices), 16_518_719_506_223_475_192)

    def test_rounding_respects_the_most_a_full_purchase_can_deliver(self):
        for buy, sell in (("a", "b"), ("b", "a")):
            with self.subTest(buy=buy):
                pools = [pool(buy, "W", "A", MAX_RESERVE - 8, MAX_RESERVE // 3),
                         pool(sell, "W", "A", 1000, 100)]
                swaps, upfront, net, note = integer_route(pools, solve(pools, "W"), "W")
                self.assertEqual(net["W"], 12)  # 7 W buys 2 A, which sells for 19 W.
                self.assertEqual(net, replay(pools, swaps, upfront))

    def test_rounding_can_reduce_sizes_when_even_the_floored_sale_is_unfunded(self):
        pools = [pool("a", "W", "A", MAX_RESERVE - 8, MAX_RESERVE // 3),
                 pool("b", "W", "A", 3, 1),
                 pool("c", "W", "A", 1000, 100)]
        swaps, upfront, net, note = integer_route(pools, solve(pools, "W"), "W")
        # a can buy at most 2 A, b can only buy a fraction, and c wants 3 A.
        self.assertIn("1/2", note)
        self.assertEqual((upfront, net["W"], net["A"]), ({"W": 4}, 5, 0))
        self.assertEqual(net, replay(pools, swaps, upfront))

    def test_joint_route_splits_one_purchase_across_two_sales(self):
        pools = [
            pool("buy", "W", "A", 1_000_000, 2_000_000),
            pool("sell1", "A", "W", 1_000_000, 1_000_000),
            pool("sell2", "A", "W", 1_000_000, 1_000_000),
        ]
        solution = solve(pools, "W")
        swaps, upfront, net, note = integer_route(pools, solution, "W")
        self.assertIsNone(note)
        self.assertEqual([s.pool for s in swaps], ["buy", "sell1", "sell2"])
        self.assertEqual(set(upfront), {"W"})
        self.assertEqual(net, replay(pools, swaps, upfront))
        self.assertGreater(net["W"], cycle_baselines(pools, "W").greedy_profit)
        self.assertGreaterEqual(net["A"], 0)
        self.assertIn(upper_wei(pools, solution.prices) - net["W"], range(4))
        with self.assertRaisesRegex(ValueError, "insufficient input"):
            replay(pools, swaps, {})
        with self.assertRaisesRegex(ValueError, "quote mismatch"):
            replay(pools, [replace(swaps[0], amount_out=swaps[0].amount_out + 1)], upfront)

    def test_unfunded_cycle_accounts_for_extra_token_capital(self):
        # The first input in this component is X. No ordering can start with W alone.
        swaps = [Swap("a", "X", "Y", 3, 8), Swap("b", "Y", "X", 8, 5),
                 Swap("c", "X", "W", 2, 4)]
        ordered, upfront, net = funding_order(swaps, "W")
        self.assertEqual(upfront, {"X": 3})
        self.assertEqual(ordered, swaps)
        self.assertEqual((net["X"], net["Y"], net["W"]), (0, 0, 4))

    def test_coarse_units_can_make_the_empty_route_better(self):
        for reserve in (2, 3):
            pools = [pool("a", "W", "X", 1, 2), pool("b", "W", "X", reserve, 1)]
            solution = solve(pools, "W")
            self.assertGreater(solution.upper, 0)
            swaps, capital, net, note = integer_route(pools, solution, "W")
            self.assertEqual((swaps, capital, net["W"]), ([], {}, 0))
            self.assertIn("No trades", note)


if __name__ == "__main__":
    unittest.main()
