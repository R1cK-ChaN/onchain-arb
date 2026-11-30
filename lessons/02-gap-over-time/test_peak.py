"""Offline checks for profit peak attribution in the replay report."""

import unittest

from replay import SUSHI, UNI
from test_history import event, report


class PeakTest(unittest.TestCase):
    def test_peak_transaction_differs_from_widest_gap_in_same_block(self):
        usdc, weth = 10**6, 10**18
        parent = {pool: (2_000_000 * usdc, 1_000 * weth) for pool in (UNI, SUSHI)}
        events = [
            event(11, 1, 10, SUSHI, 2_030_000 * usdc, 1_000 * weth),
            event(11, 2, 12, SUSHI, 2_040_000 * usdc, 1_000 * weth),
            event(11, 3, 16, SUSHI, 2_100 * usdc, weth),
        ]
        output = report(events, parent, {}, {events[0]["tx"]: (21_000, 0)})
        self.assertIn("widest gap +500.0 bps", output)
        self.assertIn("peak gross profit 48.111576 USDC", output)
        self.assertIn("profit peak at block 11 tx #2 log #12, gap +200.0 bps", output)

    def test_inherited_peak_reports_window_entry_and_its_signed_gap(self):
        depth = 1_000 * 10**18
        parent = {UNI: (2_000_000 * 10**6, depth), SUSHI: (1_960_000 * 10**6, depth)}
        close = event(11, 1, 10, SUSHI, *parent[UNI])
        output = report([close], parent, {}, {close["tx"]: (21_000, 0)})
        self.assertIn("profit peak at entry to block 11, gap -200.0 bps", output)
