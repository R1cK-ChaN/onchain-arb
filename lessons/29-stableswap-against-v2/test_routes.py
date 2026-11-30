import unittest

from curve_math import CurvePool, SCALES
from routes import DAI, USDC, Route, amount_out


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.curve = CurvePool((4_000 * SCALES[USDC], 3_800, 3_500), 25, 4_000_000)

    def test_v2_rounding(self):
        self.assertEqual(amount_out(0, 100, 200), 0)
        self.assertEqual(amount_out(100, 100, 200), 99)

    def test_each_route_uses_exchange_payout(self):
        dai_reserve = 1_200 * SCALES[USDC]
        usdc = 87
        dai = self.curve.exchange_dy(USDC, DAI, usdc)
        self.assertEqual(
            Route(self.curve, dai_reserve, 800, True).output(usdc),
            amount_out(dai, dai_reserve, 800),
        )
        dai = amount_out(usdc, 800, dai_reserve)
        returned = self.curve.exchange_dy(DAI, USDC, dai)
        self.assertNotEqual(returned, self.curve.get_dy(DAI, USDC, dai))
        self.assertEqual(Route(self.curve, dai_reserve, 800, False).output(usdc), returned)

    def test_ceiling_covers_smaller_inputs(self):
        for curve_first in (True, False):
            route = Route(self.curve, 1_300 * SCALES[USDC], 1_000, curve_first)
            previous = 0
            for x in range(1, 1_001):
                ceiling = route._via(x, route._curve_ceiling)
                self.assertGreaterEqual(ceiling, previous)
                self.assertGreaterEqual(ceiling, route.output(x))
                previous = ceiling

    def test_global_best_against_exhaustive_search(self):
        # Include either pool as the better buy, and the zero-trade choice.
        for dai_units in (600, 1_000, 1_800):
            for curve_first in (True, False):
                with self.subTest(dai_units=dai_units, curve_first=curve_first):
                    route = Route(self.curve, dai_units * SCALES[USDC], 1_000, curve_first)
                    limit = 1_000 if curve_first else 3_800
                    expected = max(route.output(x) - x for x in range(limit + 1))
                    amount, profit = route.best()
                    self.assertEqual(profit, expected)
                    self.assertEqual(route.output(amount) - amount, profit)
                    if profit == 0:
                        self.assertEqual(amount, 0)


if __name__ == "__main__":
    unittest.main()
