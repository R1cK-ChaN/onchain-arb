"""Offline examples for the price, fee, gas and run calculations."""

import unittest
from fractions import Fraction

from analysis import compare, distribution, gap_bps, positive_runs, price_atoms, report


def market(root, weth_first, fee, buy, sell, gas):
    return {
        "sqrt_price_x96": root,
        "buy_sqrt_price_x96": root,
        "sell_sqrt_price_x96": root,
        "weth_is_token0": weth_first,
        "fee": fee,
        "buy_usdc": buy,
        "sell_usdc": sell,
        "gas_wei": gas,
    }


class GapArithmeticTest(unittest.TestCase):
    def test_opposite_token_orders_return_the_same_atomic_price(self):
        # 1/65536 raw USDC units per wei in either orientation.
        weth_first = market(2**88, True, 500, 100, 90, 0)
        usdc_first = market(2**104, False, 500, 100, 90, 0)
        self.assertEqual(price_atoms(weth_first), Fraction(1, 65536))
        self.assertEqual(price_atoms(weth_first), price_atoms(usdc_first))

    def test_strict_fee_threshold_and_one_unit_on_either_side(self):
        # The two 500 ppm input fees retain exactly (1999/2000)^2.
        low, high = Fraction(1999**2), Fraction(2000**2)
        raw, net = gap_bps(low, high, 500, 500)
        self.assertGreater(raw, 10)
        self.assertEqual(net, 0)
        self.assertLess(gap_bps(low, high - 1, 500, 500)[1], 0)
        self.assertGreater(gap_bps(low, high + 1, 500, 500)[1], 0)

    def test_equal_midpoints_lose_both_fees(self):
        self.assertEqual(
            gap_bps(Fraction(7), Fraction(7), 100, 500),
            (0, Fraction(-11999, 2000)),
        )

    def test_marginal_return_leaving_a_liquid_range_at_tick_zero(self):
        # Positions [-2500, -2000) and [0, 500) each have liquidity 10**24.
        # At tick 0, token0 in reaches -2000 before it can spend any input.
        q96 = 2**96
        root_minus_20 = 79148977909814923576066331265
        root_minus_2000 = 71688964425171947676218820835
        fees = Fraction(1999, 2000) ** 2
        expected = (Fraction(root_minus_20**2, q96**2) * fees - 1) * 10_000
        for weth_first in (True, False):
            with self.subTest(weth_first=weth_first):
                edge = market(q96, weth_first, 500, 110, 90, 0)
                other = market(root_minus_20, weth_first, 500, 105, 95, 0)
                field = "sell_sqrt_price_x96" if weth_first else "buy_sqrt_price_x96"
                edge[field] = root_minus_2000
                point = compare({"edge": edge, "other": other}, "edge", "other")
                self.assertEqual(point.net_bps, expected)  # -29.956541 bp
                self.assertEqual(point.spot_buy, "edge" if weth_first else "other")
                self.assertGreater(point.raw_bps, 20)  # Stored-price spread.

    def test_choose_finite_trade_by_quotes_and_mark_gas_locally(self):
        # Synthetic depth and integer quotes make the opposite finite route
        # lose less. Both directions already include the pool fees.
        a = market(2**95, True, 500, 120, 24, 5)
        b = market(2**96, True, 500, 101, 3, 3)
        point = compare({"a": a, "b": b}, "a", "b")
        self.assertEqual(point.spot_buy, "a")
        self.assertEqual(point.size_buy, "b")
        self.assertEqual(point.before_gas, -77)
        # ceil(5 * 1/4) + ceil(3 * 1) = 5 USDC atoms.
        self.assertEqual(point.after_gas, -82)
        self.assertEqual(compare({"a": a, "b": b}, "b", "a"), point)

    def test_runs_split_at_missing_times_reversals_and_nonpositive_gaps(self):
        times_and_buys = [
            (0, "a"), (60, "a"), (120, "b"), (240, "b"),
            (300, None), (360, "b"),
        ]
        self.assertEqual(
            positive_runs(times_and_buys, 60),
            [("a", 0, 60), ("b", 120, 120), ("b", 240, 240), ("b", 360, 360)],
        )
        self.assertEqual(positive_runs([(60, None)], 60), [])

    def test_quantiles_are_nearest_rank_even_with_few_samples(self):
        self.assertEqual(distribution(range(20, 0, -1), str), "1 / 10 / 19 / 20")
        self.assertEqual(distribution([5], str), "5 / 5 / 5 / 5")

    def test_three_pair_report_marks_nonpositive_spots_and_size_losses(self):
        m = market(2**96, True, 500, 105_000, 100_000, 0)
        sample = {"target": 100, "chains": dict.fromkeys(("ethereum", "base", "arbitrum"), m)}
        text = report([sample], 60)
        for name in ("ethereum/base", "ethereum/arbitrum", "base/arbitrum"):
            self.assertIn(name, text)
        self.assertIn("above fees 0/1", text)
        self.assertIn("-0.005000", text)

    def test_positive_report_counts_sample_spans_and_prices_both_legs(self):
        cheap = market(2**96, True, 500, 101_000, 99_000, 100)
        dear = market(2**97, True, 500, 410_000, 390_000, 100)
        samples = [
            {"target": t, "chains": {"ethereum": cheap, "base": dear, "arbitrum": dear}}
            for t in (100, 160, 280)
        ]
        text = report(samples, 60)
        self.assertIn("above fees 3/3", text)
        self.assertIn("0s x 1, 60s x 1", text)
        self.assertIn("buy ethereum for 0.101000 USDC, sell base for 0.390000 USDC", text)
        self.assertIn("both gas costs 0.000500 USDC, net 0.288500 USDC", text)


if __name__ == "__main__":
    unittest.main()
