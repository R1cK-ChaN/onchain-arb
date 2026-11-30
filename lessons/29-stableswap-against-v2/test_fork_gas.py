import unittest

import compare


class ForkGasTests(unittest.TestCase):
    def test_report_uses_gas_after_each_routes_refund(self):
        # Gross gas and applied refund on the block 16805001 fork at 750.841279 USDC.
        self.assertEqual(compare.FORK_GAS[True], 235_424 - 42_600)
        self.assertEqual(compare.FORK_GAS[False], 228_677 - 42_600)
