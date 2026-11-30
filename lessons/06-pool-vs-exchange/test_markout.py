"""Offline checks for markout.py. Run: python3 -m unittest discover -s lessons/06-pool-vs-exchange"""

import unittest

from markout import chance_scale, fee_paid, pool_result, price_at, to_micro

USDC = 10**6
WETH = 10**18


class MarkoutTest(unittest.TestCase):
    def test_price_text_is_converted_without_floats(self):
        self.assertEqual(to_micro("1693.11000000"), 1_693_110_000)
        self.assertEqual(to_micro("1024.07"), 1_024_070_000)
        self.assertEqual(to_micro("2000"), 2_000_000_000)
        self.assertEqual(to_micro("0.1234567"), 123_456)

    def test_price_at_uses_the_latest_price_not_after_the_second(self):
        prices = {100: 5, 103: 7}
        self.assertEqual(price_at(prices, 100), 5)
        self.assertEqual(price_at(prices, 102), 5)
        self.assertEqual(price_at(prices, 103), 7)
        with self.assertRaises(KeyError):
            price_at(prices, 99)

    def test_pool_result_values_weth_at_the_exchange_price(self):
        sold = {"usdc": 2_000 * USDC, "weth": -WETH}  # pool sold 1 WETH for 2,000
        self.assertEqual(pool_result(sold, 1_990 * USDC), 10 * USDC)  # exchange says 1,990: pool won
        self.assertEqual(pool_result(sold, 2_015 * USDC), -15 * USDC)  # exchange says 2,015: pool lost
        bought = {"usdc": -2_000 * USDC, "weth": WETH}  # pool bought 1 WETH for 2,000
        self.assertEqual(pool_result(bought, 2_015 * USDC), 15 * USDC)

    def test_fee_is_three_thousandths_of_whatever_came_in(self):
        self.assertEqual(fee_paid({"usdc_in": 2_000 * USDC, "weth_in": 0}, 2_000 * USDC), 6 * USDC)
        self.assertEqual(fee_paid({"usdc_in": 0, "weth_in": WETH}, 2_000 * USDC), 6 * USDC)
        self.assertEqual(fee_paid({"usdc_in": 2_000 * USDC, "weth_in": WETH}, 2_000 * USDC), 12 * USDC)

    def test_chance_scale_is_the_root_of_summed_squares(self):
        prices = {100: 2_000 * USDC, 112: 2_003 * USDC}
        swaps = [{"timestamp": 100, "weth": WETH}, {"timestamp": 100, "weth": -4 * WETH}]
        # Changes of +3 and -12 USDC: sqrt(9 + 144) = 12.369..., in micro-USDC.
        self.assertEqual(chance_scale(swaps, prices, 12), 12_369_316)


if __name__ == "__main__":
    unittest.main()
