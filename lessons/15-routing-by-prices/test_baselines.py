"""Offline checks for the single-cycle and greedy comparisons."""

import random
import unittest
from copy import deepcopy

from baselines import amount_out, cycle_baselines, min_input, quote, simple_cycles, size_cycle


def pool(name, token0, token1, r0, r1):
    return dict(address=name, token0=token0, token1=token1, r0=r0, r1=r1)


class CycleSizeTest(unittest.TestCase):
    def test_min_input_handles_exact_division_and_skipped_outputs(self):
        # This input lies on an exact integer boundary.
        hops = [(997, 1001)]
        self.assertEqual(min_input(hops, 1), 1)
        self.assertEqual(quote(hops, 1), 1)
        for target in range(60):
            jumps = [(5, 100), (15, 150)]
            needed = min_input(jumps, target)
            self.assertGreaterEqual(quote(jumps, needed), target)
            if needed:
                self.assertLess(quote(jumps, needed - 1), target)
        self.assertIsNone(min_input(hops, 1001))

    def test_small_integer_optima_against_exhaustive_search(self):
        rng = random.Random(15)
        for _ in range(300):
            hops = [(rng.randint(1, 500), rng.randint(1, 500))
                    for _ in range(rng.randint(2, 6))]
            measured = size_cycle(hops)
            # The last hop always pays less than its entire output reserve.
            exact = max(quote(hops, d) - d for d in range(hops[-1][1]))
            self.assertEqual(measured.profit, quote(hops, measured.amount_in) - measured.amount_in)
            self.assertLessEqual(measured.profit, exact)
            self.assertGreaterEqual(measured.upper, exact)
            self.assertEqual(measured.profit, exact)

    def test_coarse_intermediate_grid_with_18_decimal_input(self):
        hops = [(100 * 10**18, 27), (15, 120 * 10**18)]
        measured = size_cycle(hops)
        inputs = [min_input(hops[:1], amount) for amount in range(27)]
        exact = max(quote(hops, d) - d for d in inputs)
        self.assertGreater(exact, 0)
        self.assertEqual((measured.profit, measured.upper), (exact, exact))

    def test_partially_full_input_reserve_can_still_accept_a_smaller_trade(self):
        maximum = 2**112 - 1
        # In the second path the largest input sends exactly 89 units to hop two.
        for hops, largest in (
            ([(maximum - 8, maximum), (1000, 4000)], 8),
            ([(1000, 15_000), (maximum - 89, maximum // 2)], 6),
        ):
            with self.subTest(largest=largest):
                exact = max(quote(hops, d) - d for d in range(largest + 1))
                self.assertGreater(exact, 0)
                measured = size_cycle(hops)
                self.assertEqual(measured.amount_in, largest)
                self.assertEqual((measured.profit, measured.upper), (exact, exact))


class BaselineTest(unittest.TestCase):
    def test_full_sell_reserve_blocks_single_and_greedy_cycles(self):
        maximum = 2**112 - 1
        pools = [
            pool("buy", "W", "A", 10**18, maximum),
            pool("sell", "A", "W", maximum, 4 * 10**18),
        ]
        result = cycle_baselines(pools, "W")
        self.assertEqual((result.best_profit, result.greedy_profit), (0, 0))
        self.assertEqual((result.best_upper, result.remaining_upper), (0, 0))
        self.assertEqual(result.steps, [])

    def test_parallel_pools_and_four_hops_in_both_directions(self):
        edges = [
            pool("wa1", "W", "A", 100, 100),
            pool("wa2", "A", "W", 100, 100),
            pool("ab", "A", "B", 100, 100),
            pool("bc", "B", "C", 100, 100),
            pool("wc", "W", "C", 100, 100),
            pool("empty", "W", "B", 0, 100),
        ]
        self.assertEqual(sorted(map(len, simple_cycles(edges, "W"))), [2, 2, 4, 4, 4, 4])
        self.assertEqual(sorted(map(len, simple_cycles(edges, "W", max_hops=3))), [2, 2])
        result = cycle_baselines(edges, "W")
        self.assertEqual((result.best_profit, result.greedy_profit, result.steps), (0, 0, []))

    def test_greedy_reprices_shared_pools_and_preserves_snapshot(self):
        pools = [
            pool("shared", "W", "A", 100_000, 200_000),
            pool("sell1", "A", "W", 100_000, 100_000),
            pool("sell2", "A", "W", 100_000, 100_000),
        ]
        saved = deepcopy(pools)
        result = cycle_baselines(pools, "W")
        self.assertEqual(pools, saved)
        self.assertEqual(result.cycle_count, 6)
        self.assertGreater(result.greedy_profit, result.best_profit)
        self.assertLess(result.greedy_profit, 2 * result.best_profit)
        self.assertEqual(result.steps[0].profit, result.best_profit)

        state = {p["address"]: p for p in deepcopy(pools)}
        gains = []
        for step in result.steps:
            token = "W"
            amount = step.amount_in
            for pair in step.pools:
                p = state[pair]
                side = 0 if p["token0"] == token else 1
                x, y = f"r{side}", f"r{1-side}"
                payout = amount_out(amount, p[x], p[y])
                p[x] += amount
                p[y] -= payout
                token, amount = p[f"token{1-side}"], payout
            self.assertEqual(token, "W")
            self.assertEqual(amount - step.amount_in, step.profit)
            gains.append(step.profit)
        self.assertEqual(sum(gains), result.greedy_profit)

    def test_zero_weth_cycle_bound_can_leave_a_profitable_token_cycle(self):
        depth = 10**20
        pools = [
            pool("wa", "WETH", "A", depth, depth),
            pool("wb", "WETH", "B", depth, depth),
            pool("ab", "A", "B", 1000 * depth, 1005 * depth),
            pool("ba", "B", "A", 1000 * depth, 1005 * depth),
        ]
        weth = cycle_baselines(pools, "WETH")
        self.assertEqual(weth.cycle_count, 4)
        self.assertEqual((weth.greedy_profit, weth.remaining_upper), (0, 0))

        # A -> B -> A uses the two parallel pools directly.
        token_cycle = [(p["r0"], p["r1"]) for p in pools[2:]]
        stake = 99_449_941_870_506_962_161
        self.assertEqual(quote(token_cycle, stake) - stake, 197_408_134_612_956_318)


if __name__ == "__main__":
    unittest.main()
