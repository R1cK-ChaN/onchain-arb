"""Offline tests for a trade to the nearest fee-band edge."""

import unittest
from fractions import Fraction

from band import WETH_UNIT, band_edge_trade


class BandEdgeTest(unittest.TestCase):
    def test_buy_weth_reaches_lower_edge_with_the_first_micro_usdc(self):
        usdc, weth, price = 190_000 * 10**6, 100 * WETH_UNIT, 2_000 * 10**6
        trade = band_edge_trade(usdc, weth, price)
        paid = -trade.usdc
        received = paid * 997 * weth // (1000 * usdc + 997 * paid)
        self.assertEqual(received, trade.weth)
        self.assertEqual(trade.profit, Fraction(received * price, WETH_UNIT) - paid)
        self.assertGreater(trade.profit, 0)

        def spot(amount):
            out = amount * 997 * weth // (1000 * usdc + 997 * amount)
            return Fraction((usdc + amount) * WETH_UNIT, weth - out)

        lower = Fraction(997 * price, 1000)
        self.assertLess(spot(paid - 1), lower)
        self.assertGreaterEqual(spot(paid), lower)
        self.assertLess(spot(paid), price)

    def test_sell_weth_reaches_upper_edge_with_the_first_wei(self):
        usdc, weth, price = 210_000 * 10**6, 100 * WETH_UNIT, 2_000 * 10**6
        trade = band_edge_trade(usdc, weth, price)
        paid = -trade.weth
        received = paid * 997 * usdc // (1000 * weth + 997 * paid)
        self.assertEqual(received, trade.usdc)
        self.assertEqual(trade.profit, received - Fraction(paid * price, WETH_UNIT))
        self.assertGreater(trade.profit, 0)

        def spot(amount):
            out = amount * 997 * usdc // (1000 * weth + 997 * amount)
            return Fraction((usdc - out) * WETH_UNIT, weth + amount)

        upper = Fraction(1000 * price, 997)
        self.assertGreater(spot(paid - 1), upper)
        self.assertLessEqual(spot(paid), upper)
        self.assertGreater(spot(paid), price)

    def test_inside_and_exactly_on_both_edges(self):
        weth = 1000 * WETH_UNIT
        price = 997 * 10**6
        for usdc in (994_009 * 10**6, 997_000 * 10**6, 1_000_000 * 10**6):
            with self.subTest(usdc=usdc):
                self.assertIsNone(band_edge_trade(usdc, weth, price))

    def test_integer_output_can_erase_a_continuous_opportunity(self):
        # Paying one micro-USDC puts the price inside the band but buys zero wei.
        self.assertIsNone(band_edge_trade(10, 10, 11 * WETH_UNIT // 10))

    def test_fractional_micro_usdc_profit_counts(self):
        # Two micro-USDC buy three wei, valued at 0.7 micro-USDC each.
        trade = band_edge_trade(10, 20, 7 * WETH_UNIT // 10)
        self.assertEqual((trade.usdc, trade.weth, trade.profit), (-2, 3, Fraction(1, 10)))


if __name__ == "__main__":
    unittest.main()
