"""Historical accounting and model checks on small, offline examples."""

import unittest
from decimal import Decimal

from band import WETH_UNIT, band_edge_trade
from lvr import GAMMA, USDC_UNIT, Markout, block_volatility, compare, model_share


class BlockAccountingTest(unittest.TestCase):
    def test_preblock_reserves_logs_and_price_readings(self):
        u, w = USDC_UNIT, WETH_UNIT
        initial = (200_000 * u, 100 * w)
        after_buy = (202_200 * u, 99 * w)
        after_mint = (202_700 * u, 99 * w + w // 4)
        after_sell = (200_600 * u, 100 * w + w // 4)
        timestamps = {100: 1000, 101: 1012, 102: 1036, 103: 1048, 104: 1060}
        prices = {
            1000: 1900 * u,
            1012: 2000 * u, 1013: 2001 * u,
            1036: 2400 * u, 1037: 2401 * u,
            1048: 2400 * u, 1049: 2401 * u,
            1060: 2400 * u, 1061: 2401 * u,
        }
        syncs = [(101, 4, *after_mint), (101, 2, *after_buy), (104, 0, *after_sell)]
        readings = compare(initial, timestamps, syncs, prices)

        # Block 101 opens at parity. The two quiet blocks and the final
        # block each open with the same post-mint reserves.
        at = readings["block"]
        self.assertEqual(at.profit, 3 * band_edge_trade(*after_mint, 2400 * u).profit)
        self.assertEqual((at.arb_blocks, at.arb_without_sync), (3, 2))
        self.assertEqual(at.full, Markout(swaps=2, other=1, fees=13_800_000, pool_net=500 * u))
        self.assertEqual(at.full.before_fees, -486_200_000)
        self.assertEqual(at.lesson6, Markout(swaps=1, other=1, fees=7_200_000, pool_net=300 * u))

        # Block 102 follows a 24-second gap. Its parent mark is at 1012.
        parent = readings["parent"]
        expected = (
            band_edge_trade(*initial, 1900 * u).profit
            + band_edge_trade(*after_mint, 2000 * u).profit
            + 2 * band_edge_trade(*after_mint, 2400 * u).profit
        )
        self.assertEqual(parent.profit, expected)
        self.assertEqual(parent.full.pool_net, 600 * u)
        self.assertEqual(readings["1s later"].profit,
                         3 * band_edge_trade(*after_mint, 2401 * u).profit)
        self.assertEqual(readings["1s later"].full.fees, 13_803_000)

    def test_same_side_changes_and_zero_deltas_only_update_reserves(self):
        changes = [(1, 0, 100, 10), (1, 1, 100, 9)]
        at = compare((90, 9), {0: 10, 1: 22}, changes,
                     {10: WETH_UNIT, 22: WETH_UNIT, 23: WETH_UNIT})["block"]
        self.assertEqual(at.full, Markout(other=2))
        self.assertEqual(at.lesson6, Markout(other=1))

    def test_markout_preserves_lesson6_integer_rounding(self):
        ledger = Markout()
        ledger.record(1000, -1, 7)
        self.assertEqual((ledger.fees, ledger.pool_net), (3, 999))
        ledger.record(-5, WETH_UNIT - 1, 1000)
        self.assertEqual((ledger.fees, ledger.pool_net), (5, 1993))


class ModelTest(unittest.TestCase):
    def test_volatility_counts_elapsed_seconds_and_the_first_block_return(self):
        sigma, dt = block_volatility({5: 100, 6: 112, 7: 136},
                                     {100: 100, 112: 200, 136: 100})
        self.assertEqual(dt, 18)
        self.assertAlmostEqual(sigma, (2 * Decimal(2).ln() ** 2 / 36).sqrt())

    def test_probability_and_fee_units(self):
        # dt=2 makes sigma * sqrt(dt/2) equal to sigma itself.
        self.assertEqual(model_share(GAMMA, 2), Decimal("0.5"))
        self.assertEqual(model_share(GAMMA, 8), Decimal(2) / 3)
        self.assertEqual(model_share(Decimal(0), 12), 0)
        self.assertEqual(model_share(Decimal("0.01"), 12, gamma=0), 1)
        self.assertAlmostEqual((-GAMMA).exp(), Decimal("0.997"))


if __name__ == "__main__":
    unittest.main()
