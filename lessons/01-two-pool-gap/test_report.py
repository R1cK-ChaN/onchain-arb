"""Offline checks for the gas comparison printed by the lesson."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import gap


class ReportTest(unittest.TestCase):
    pools = [
        ("Uniswap V2", "0x01", 2_000_000 * 10**6, 1_000 * 10**18),
        ("SushiSwap", "0x02", 2_040_000 * 10**6, 1_000 * 10**18),
    ]

    def report(self, base_fee_gwei, current_quote_gwei, pools=None):
        block = 26499213
        snapshot = (block, base_fee_gwei * 10**9, self.pools if pools is None else pools)
        with (
            patch.object(sys, "argv", ["gap.py", "--block", str(block)]),
            patch.object(gap, "read_snapshot", return_value=snapshot) as read,
            patch.object(gap.Rpc, "call", return_value=hex(current_quote_gwei * 10**9)) as rpc,
            redirect_stdout(io.StringIO()) as output,
        ):
            gap.main()
        self.assertEqual(read.call_args.args[1], block)
        rpc.assert_not_called()
        return output.getvalue()

    def test_pinned_gas_comparison_ignores_current_quote(self):
        cheap = self.report(base_fee_gwei=1, current_quote_gwei=1)
        self.assertEqual(cheap, self.report(base_fee_gwei=1, current_quote_gwei=200))
        self.assertRegex(cheap, r"gross profit\s+48\.111576 USDC")
        self.assertRegex(cheap, r"base-fee cost\s+0\.400000 USDC")
        self.assertRegex(cheap, r"after base fee\s+47\.711576 USDC")

        expensive = self.report(base_fee_gwei=200, current_quote_gwei=1)
        self.assertRegex(expensive, r"base-fee cost\s+80\.000000 USDC")
        self.assertRegex(expensive, r"after base fee\s+-31\.888424 USDC")

    def test_only_positive_integer_profit_triggers_gas_comparison(self):
        buy = ("Uniswap V2", "0x01", 5, 2_500_000_000)
        sell = ("SushiSwap", "0x02", 14, 2_500_000_000)
        positive = self.report(1, 1, [buy, sell])
        self.assertRegex(positive, r"best input\s+0\.000002 USDC")
        self.assertRegex(positive, r"gross profit\s+0\.000001 USDC")
        self.assertIn("base-fee cost", positive)

        # With only 10 micro-USDC on the sell side, rounding eats any gain.
        even = self.report(1, 1, [buy, ("SushiSwap", "0x02", 10, 2_500_000_000)])
        self.assertIn("No integer input earns a positive profit", even)
        self.assertNotIn("base-fee cost", even)
