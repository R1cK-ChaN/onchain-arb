"""Offline checks for cycles.py. Run: python3 -m unittest discover -s lessons/11-three-hop-cycles"""

import math
import unittest
from fractions import Fraction

from cycles import (
    FEE,
    WETH,
    amount_out,
    best_input,
    candidates,
    enumerate_cycles,
    fold,
    measure_cycle,
    simulate,
    zero_size_rate,
)

ETH = 10**18
A = "0x00000000000000000000000000000000000000aa"
B = "0x00000000000000000000000000000000000000bb"


def pool(address, token0, token1, r0, r1, venue="x", ts=0):
    return {
        "address": address,
        "venue": venue,
        "token0": token0,
        "token1": token1,
        "r0": r0,
        "r1": r1,
        "ts": ts,
    }


class FoldTest(unittest.TestCase):
    def test_one_hop_is_the_pool_itself(self):
        self.assertEqual(fold([(100, 200)]), (100, 200))

    def test_folded_pool_gives_the_same_output_as_hop_by_hop(self):
        hops = [(100 * ETH, 300_000 * ETH), (500_000 * ETH, 9 * ETH), (40 * ETH, 80 * ETH)]
        e0, e1 = fold(hops)
        for amount in (ETH // 1000, ETH, 25 * ETH):
            folded = FEE * e1 * amount / (e0 + FEE * amount)
            exact = Fraction(amount)
            for x, y in hops:
                exact = FEE * y * exact / (x + FEE * exact)
            self.assertEqual(folded, exact)

    def test_zero_size_rate_is_the_product_of_the_spot_rates_after_fees(self):
        hops = [(100, 300), (500, 9), (40, 80)]
        spot = Fraction(300, 100) * Fraction(9, 500) * Fraction(80, 40)
        self.assertEqual(zero_size_rate(hops), FEE**3 * spot)


class BestInputTest(unittest.TestCase):
    # WETH -> A -> B -> WETH. The last pool pays 5% more WETH than a fair price.
    HOPS = [
        (1_000 * ETH, 2_000_000 * ETH),
        (3_000_000 * ETH, 1_500_000 * ETH),
        (1_000_000 * ETH, 1_050 * ETH),
    ]

    def test_no_input_when_the_rate_after_fees_is_not_above_one(self):
        fair = [(1_000 * ETH, 2_000_000 * ETH), (2_000_000 * ETH, 1_000 * ETH)]
        self.assertEqual(best_input(fair), 0)

    def test_best_input_is_the_maximum(self):
        dx = best_input(self.HOPS)
        best = simulate(self.HOPS, dx) - dx
        self.assertGreater(best, 0)
        for other in (dx * 99 // 100, dx * 101 // 100):
            self.assertLess(simulate(self.HOPS, other) - other, best)

    def test_profit_is_depth_times_the_square_of_root_rate_minus_one(self):
        # (E0 / fee) * (sqrt(rate) - 1)^2: linear in depth, quadratic in the edge.
        e0, _ = fold(self.HOPS)
        rate = zero_size_rate(self.HOPS)
        expected = float(e0 / FEE) * (math.sqrt(rate) - 1) ** 2
        dx = best_input(self.HOPS)
        self.assertAlmostEqual((simulate(self.HOPS, dx) - dx) / expected, 1.0, places=9)

    def test_simulate_uses_the_contract_rounding_at_every_hop(self):
        hops = [(1000, 3000), (5000, 900)]
        self.assertEqual(simulate(hops, 100), amount_out(amount_out(100, 1000, 3000), 5000, 900))


class EnumerateTest(unittest.TestCase):
    def setUp(self):
        self.pools = [
            pool("0x01", WETH, A, 100 * ETH, 200_000 * ETH, venue="s"),
            pool("0x02", A, WETH, 150_000 * ETH, 90 * ETH, venue="u"),
            pool("0x03", WETH, B, 100 * ETH, 100_000 * ETH, venue="s"),
            pool("0x04", A, B, 2_000_000 * ETH, 1_000_000 * ETH, venue="s"),
            pool("0x05", A, B, 0, 0, venue="u"),  # empty: never part of a cycle
        ]

    def test_two_hop_cycles_use_two_different_pools_of_one_token(self):
        cycles = [c for c in enumerate_cycles(self.pools) if len(c["pools"]) == 2]
        routes = {tuple(p["address"] for p in c["pools"]) for c in cycles}
        self.assertEqual(routes, {("0x01", "0x02"), ("0x02", "0x01")})

    def test_three_hop_cycles_go_both_ways_round_and_skip_empty_pools(self):
        cycles = [c for c in enumerate_cycles(self.pools) if len(c["pools"]) == 3]
        routes = {tuple(p["address"] for p in c["pools"]) for c in cycles}
        self.assertEqual(
            routes,
            {
                ("0x01", "0x04", "0x03"),
                ("0x03", "0x04", "0x01"),
                ("0x02", "0x04", "0x03"),
                ("0x03", "0x04", "0x02"),
            },
        )

    def test_hops_are_oriented_along_the_route(self):
        route = ["0x02", "0x04", "0x03"]
        cycle = next(
            c for c in enumerate_cycles(self.pools) if [p["address"] for p in c["pools"]] == route
        )
        self.assertEqual(cycle["tokens"], [WETH, A, B])
        self.assertEqual(
            cycle["hops"],
            [(90 * ETH, 150_000 * ETH), (2_000_000 * ETH, 1_000_000 * ETH), (100_000 * ETH, 100 * ETH)],
        )


class MeasureTest(unittest.TestCase):
    def test_a_dust_pool_gives_a_huge_rate_and_almost_no_profit(self):
        deep = [(1_000 * ETH, 2_000_000 * ETH), (2_000_000 * ETH, 1_020 * ETH)]
        # A pool holding a millionth of a millionth of a WETH, priced 1000x off.
        dust = [(10**6, 2 * 10**12), (2_000_000 * ETH, 1_000 * ETH)]
        deep_row = measure_cycle({"hops": deep, "pools": [{"ts": 5}, {"ts": 9}]}, now=10, gas_cost=0)
        dust_row = measure_cycle({"hops": dust, "pools": [{"ts": 5}, {"ts": 9}]}, now=10, gas_cost=0)
        self.assertGreater(dust_row["rate"], 100 * deep_row["rate"])
        self.assertLess(dust_row["profit"], deep_row["profit"] // 10**6)
        self.assertEqual(deep_row["quiet"], 5)


class CandidatesTest(unittest.TestCase):
    def test_only_three_hop_gains_after_gas_are_saved_largest_first(self):
        def row(hops, net, name):
            pools = [{"address": f"0x{name}{i}"} for i in range(hops)]
            return {"pools": pools, "tokens": [WETH, A, B][:hops], "input": 7, "profit": net + 1, "net": net}

        saved = candidates([row(3, 5, "a"), row(2, 99, "b"), row(3, -1, "c"), row(3, 50, "d")], 123)
        self.assertEqual(saved["block"], 123)
        self.assertEqual(saved["first"], ["0xd0", "0xa0"])
        self.assertEqual(saved["third"], ["0xd2", "0xa2"])
        self.assertEqual(saved["tokenA"], [A, A])
        self.assertEqual(saved["predicted"], ["51", "6"])


if __name__ == "__main__":
    unittest.main()
