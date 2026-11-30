import unittest

from gas import ARB_COMPRESSED_BYTES, EXECUTION_GAS, gas_calls, gas_cost


def abi(*words):
    return "0x" + "".join(f"{value:064x}" for value in words)


class GasBudgetTests(unittest.TestCase):
    def test_ethereum_charges_execution_only(self):
        self.assertEqual(gas_calls("ethereum"), [])
        self.assertEqual(gas_cost("ethereum", 37, []), EXECUTION_GAS * 37)

    def test_base_adds_both_oracle_quotes_as_wei(self):
        self.assertEqual(gas_cost("base", 37, [abi(900), abi(12)]),
                         EXECUTION_GAS * 37 + 912)

    def test_arbitrum_prices_bytes_in_whole_l2_gas_units(self):
        prices = abi(140 * 8, 8, 1_000_000, 25, 12, 37)
        posting_gas = (ARB_COMPRESSED_BYTES * 8) // 37
        self.assertEqual(gas_cost("arbitrum", 37, [prices]),
                         (EXECUTION_GAS + posting_gas) * 37)

    def test_missing_or_short_prices_do_not_become_zero_fees(self):
        with self.assertRaises(ValueError):
            gas_cost("base", 37, [abi(0)])
        with self.assertRaises(ValueError):
            gas_cost("arbitrum", 37, [abi(42)])


if __name__ == "__main__":
    unittest.main()
