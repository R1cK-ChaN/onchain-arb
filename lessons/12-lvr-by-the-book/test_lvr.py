"""Historical accounting and model checks on small, offline examples."""

import io
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from unittest.mock import patch

from band import WETH_UNIT, band_edge_trade
from lvr import GAMMA, USDC_UNIT, Markout, block_volatility, compare, main, model_share


class BlockAccountingTest(unittest.TestCase):
    def test_cli_lesson6_counts_first_swap_at_completed_block_close(self):
        u, w = USDC_UNIT, WETH_UNIT
        initial = (320_000 * u, 100 * w)
        syncs = [
            (1, 2, 317_000 * u, 101 * w, (0, w, 3_000 * u, 0)),
            (1, 4, 311_010 * u, 103 * w, (0, 2 * w, 5_990 * u, 0)),
        ]
        prices = {9: 2_900 * u, 21: 3_000 * u, 22: 3_100 * u}
        window = (initial, {0: 10, 1: 22}, syncs, prices)
        output = io.StringIO()
        with patch("lvr.load_window", return_value=window), redirect_stdout(output):
            with patch("sys.argv", ["lvr.py", "--to-block", "1", "--blocks", "1"]):
                main()
        comparison, = (line for line in output.getvalue().splitlines() if "lesson 6" in line.lower())
        # At the completed close, fees are 9 + 18 USDC and pool net is 0 + 10.
        self.assertIn("2 swaps", comparison)
        self.assertIn("62.96%", comparison)  # (27 - 10) / 27

    def test_block_uses_last_completed_candle(self):
        # The close of the block's own candle puts the pool outside the band.
        t = 1_795_591_247
        reserves = (8_277_508_135_554, 4_991_532_486_432_496_321_135)
        timestamps = {26_490_666: t - 12, 26_490_667: t}
        prices = {t - 13: 1_654_780_000, t - 12: 1_654_930_000,
                  t - 1: 1_653_530_000, t: 1_653_210_000, t + 1: 1_652_990_000}
        readings = compare(reserves, timestamps, [], prices)
        self.assertEqual(readings["block"].arb_blocks, 0)
        self.assertEqual(readings["1s later"].arb_blocks, 1)
        self.assertEqual(readings["1s later"].profit, band_edge_trade(*reserves, prices[t]).profit)

    def test_preblock_reserves_logs_and_price_readings(self):
        u, w = USDC_UNIT, WETH_UNIT
        initial = (200_000 * u, 100 * w)
        after_buy = (202_200 * u, 99 * w)
        after_mint = (202_700 * u, 99 * w + w // 4)
        after_sell = (200_600 * u, 100 * w + w // 4)
        timestamps = {100: 1000, 101: 1012, 102: 1036, 103: 1048, 104: 1060}
        prices = {
            999: 1900 * u,
            1011: 2000 * u, 1012: 2001 * u,
            1035: 2400 * u, 1036: 2401 * u,
            1047: 2400 * u, 1048: 2401 * u,
            1059: 2400 * u, 1060: 2401 * u,
        }
        syncs = [
            (101, 4, *after_mint, None),
            (101, 2, *after_buy, (2200 * u, 0, 0, w)),
            (104, 0, *after_sell, (0, w, 2100 * u, 0)),
        ]
        readings = compare(initial, timestamps, syncs, prices)

        # Block 101 opens at parity. The two quiet blocks and the final
        # block each open with the same post-mint reserves.
        at = readings["block"]
        self.assertEqual(at.profit, 3 * band_edge_trade(*after_mint, 2400 * u).profit)
        self.assertEqual((at.arb_blocks, at.arb_without_sync), (3, 2))
        self.assertEqual(at.full, Markout(swaps=2, other=1, fees=13_800_000, pool_net=500 * u))
        self.assertEqual(at.full.before_fees, -486_200_000)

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

    def test_syncs_without_swaps_only_update_reserves(self):
        changes = [(1, 0, 100, 10, None), (1, 1, 100, 9, None)]
        at = compare((90, 9), {0: 10, 1: 22}, changes,
                     {9: WETH_UNIT, 21: WETH_UNIT, 22: WETH_UNIT})["block"]
        self.assertEqual(at.full, Markout(other=2))

    def test_same_token_flash_swap_counts_gross_repayment(self):
        initial = (10 * USDC_UNIT, WETH_UNIT)
        # The swap takes 1 USDC out and repays it in USDC (PF-9).
        amount_in, amount_out = 1_003_010, 1_000_000
        after = (initial[0] + amount_in - amount_out, initial[1])
        syncs = [(1, 7, *after, (amount_in, 0, amount_out, 0))]
        at = compare(initial, {0: 10, 1: 22}, syncs,
                     {9: USDC_UNIT, 21: USDC_UNIT, 22: USDC_UNIT})["block"]
        self.assertEqual(at.full, Markout(swaps=1, fees=3_009, pool_net=3_010))

    def test_markout_preserves_lesson6_integer_rounding(self):
        ledger = Markout()
        ledger.record((1000, 0, 0, 1), 7)
        self.assertEqual((ledger.fees, ledger.pool_net), (3, 999))
        ledger.record((0, WETH_UNIT - 1, 5, 0), 1000)
        self.assertEqual((ledger.fees, ledger.pool_net), (5, 1993))

    def test_fee_rounds_once_after_valuing_gross_inputs(self):
        price = 3_000 * USDC_UNIT
        # The WETH fee alone is 1.000000000008 micro-USDC.
        # In the second case both fee components are below one micro-USDC.
        for usdc_in, weth_in in ((0, 111_111_111_112), (200, 50_000_000_000)):
            with self.subTest(usdc_in=usdc_in, weth_in=weth_in):
                ledger = Markout()
                ledger.record((usdc_in, weth_in, 0, 0), price)
                self.assertEqual(ledger.fees, 1)


class ModelTest(unittest.TestCase):
    def test_volatility_counts_elapsed_seconds_and_the_first_block_return(self):
        sigma, dt = block_volatility({5: 100, 6: 112, 7: 136},
                                     {99: 100, 111: 200, 135: 100})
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
