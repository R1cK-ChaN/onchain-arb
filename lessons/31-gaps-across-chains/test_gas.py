import unittest

from gas import ARB_COMPRESSED_BYTES, EXECUTION_GAS, gas_calls, gas_cost


def abi(*words):
    return "0x" + "".join(f"{value:064x}" for value in words)


class GasBudgetTests(unittest.TestCase):
    def test_base_block_20000000_uses_only_the_l1_fee(self):
        # The operator-fee method did not exist at this block.
        timestamp = 1726789347
        calls = gas_calls("base", timestamp)
        self.assertEqual([data for _, data in calls], ["0xf1c7a58b" + f"{300:064x}"])
        self.assertEqual(gas_cost("base", 3079001, [abi(427331056379)], timestamp),
                         EXECUTION_GAS * 3079001 + 427331056379)

    def test_base_keeps_required_oracle_calls_at_upgrade_boundaries(self):
        with self.assertRaisesRegex(ValueError, "Fjord"):
            gas_calls("base", 1720627200)
        for timestamp in (1720627201, 1746806400):
            with self.subTest(timestamp=timestamp):
                self.assertEqual(len(gas_calls("base", timestamp)), 1)
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    gas_cost("base", 37, [], timestamp)
        self.assertEqual([data[:10] for _, data in gas_calls("base", 1746806401)],
                         ["0xf1c7a58b", "0x275aedd2"])

    def test_ethereum_charges_execution_only(self):
        self.assertEqual(gas_calls("ethereum", 1796014800), [])
        self.assertEqual(gas_cost("ethereum", 37, [], 1796014800), EXECUTION_GAS * 37)

    def test_base_adds_both_oracle_quotes_as_wei(self):
        self.assertEqual(gas_cost("base", 37, [abi(900), abi(12)], 1746806401),
                         EXECUTION_GAS * 37 + 912)

    def test_arbitrum_prices_bytes_in_whole_l2_gas_units(self):
        prices = abi(140 * 8, 8, 1_000_000, 25, 12, 37)
        posting_gas = (ARB_COMPRESSED_BYTES * 8) // 37
        self.assertEqual(gas_cost("arbitrum", 37, [prices], 1796014800),
                         (EXECUTION_GAS + posting_gas) * 37)

    def test_missing_or_short_prices_do_not_become_zero_fees(self):
        with self.assertRaises(ValueError):
            gas_cost("base", 37, [abi(0)], 1746806401)
        with self.assertRaises(ValueError):
            gas_cost("arbitrum", 37, [abi(42)], 1796014800)


if __name__ == "__main__":
    unittest.main()
