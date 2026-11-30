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

    def test_v2_first_dust_boundary(self):
        # DAI and the V2 reserves stayed the same across the two blocks.
        curve_dai = 40_968_865_766_218_220_702_144_827
        dai_reserve = 16_181_738_798_196_077_656_892_895
        usdc_reserve = 16_570_961_272_602
        dai = amount_out(1, usdc_reserve, dai_reserve)
        self.assertEqual(dai, 973_582_239_219)
        for block, curve_usdc, curve_usdt in (
            (16_805_000, 333_638_659_030_681, 10_060_090_560_452),
            (16_805_001, 333_691_002_889_518, 10_012_316_507_006),
        ):
            with self.subTest(block=block):
                curve = CurvePool((curve_dai, curve_usdc, curve_usdt), 2_000, 1_000_000)
                route = Route(curve, dai_reserve, usdc_reserve, False)
                self.assertEqual(curve.exchange_dy(DAI, USDC, dai), 0)
                self.assertEqual(route.output(0), 0)
                self.assertIsNone(route.output(1))
                self.assertEqual(route.output(2), 1)

    def test_ceiling_covers_smaller_inputs(self):
        for curve_first in (True, False):
            route = Route(self.curve, 1_300 * SCALES[USDC], 1_000, curve_first)
            previous = 0
            for x in range(1, 1_001):
                ceiling = route._via(x, route._curve_ceiling)
                self.assertGreaterEqual(ceiling, previous)
                back = route.output(x)
                if back is not None:
                    self.assertGreaterEqual(ceiling, back)
                previous = ceiling

    def test_global_best_against_exhaustive_search(self):
        # Include either pool as the better buy, and the zero-trade choice.
        for dai_units in (600, 1_000, 1_800):
            for curve_first in (True, False):
                with self.subTest(dai_units=dai_units, curve_first=curve_first):
                    route = Route(self.curve, dai_units * SCALES[USDC], 1_000, curve_first)
                    limit = 1_000 if curve_first else 3_800
                    expected = max(
                        back - x for x in range(limit + 1) if (back := route.output(x)) is not None
                    )
                    amount, profit = route.best()
                    self.assertEqual(profit, expected)
                    self.assertEqual(route.output(amount) - amount, profit)
                    if profit == 0:
                        self.assertEqual(amount, 0)


if __name__ == "__main__":
    unittest.main()
