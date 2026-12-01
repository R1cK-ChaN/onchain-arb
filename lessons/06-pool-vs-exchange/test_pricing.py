"""Offline checks for candle boundaries and exact price statistics."""

import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import markout
from test_events import json_response


def candle(open_second, price):
    return [open_second * 1000, "", "", "", str(price), "", open_second * 1000 + 999]


class PricingTest(unittest.TestCase):
    def test_rejects_duplicate_or_malformed_one_second_candles(self):
        first = candle(99, 200)
        duplicate = candle(99, 201)
        early_close = [*duplicate[:6], 99998]
        shifted = [99001, *duplicate[1:6], 100000]
        for rows in ([first, early_close], [first, duplicate], [early_close], [shifted]):
            with self.subTest(rows=rows), patch.object(markout, "http_json", return_value=rows):
                with self.assertRaisesRegex(ValueError, "candle"):
                    markout.fetch_prices(100, 100)

    def test_offline_rejects_a_recorded_candle_with_a_bad_close(self):
        cache = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(markout, "DATA_DIR", cache))
        row = candle(99, 123)
        row[6] -= 1
        with (patch("evidence.open_request", side_effect=lambda request, **_: json_response(request.full_url, [row])),
              self.assertRaisesRegex(ValueError, "candle")):
            markout.fetch_prices(100, 100)
        with (patch("evidence.open_request", side_effect=AssertionError("unexpected network request")),
              self.assertRaisesRegex(ValueError, "candle")):
            markout.fetch_prices(100, 100, offline=True)

    def test_lookback_uses_the_age_of_the_candle_close(self):
        with patch.object(markout, "http_json", return_value=[candle(39, 123)]):
            prices = markout.fetch_prices(40, 40)
        # The close at 39.999 s is 59.001 s old at 99 s and 60.001 s old at 100 s.
        self.assertEqual(markout.price_at(prices, 99), 123 * markout.USDC_UNIT)
        with self.assertRaises(KeyError):
            markout.price_at(prices, 100)

    def test_close_at_100999_ms_is_unavailable_at_second_100(self):
        rows = [candle(99, 100), candle(100, 110)]
        with patch.object(markout, "http_json", return_value=rows):
            prices = markout.fetch_prices(99, 100)
        self.assertEqual(markout.price_at(prices, 100), 100 * markout.USDC_UNIT)
        with self.assertRaises(KeyError):
            markout.price_at(prices, 99)

    def test_fetch_pages_by_open_time_within_requested_close_window(self):
        rows = [candle(second, second + 1) for second in range(1, 1003)]
        starts = []

        def page(url, **kwargs):
            query = parse_qs(urlsplit(url).query)
            start = int(query["startTime"][0])
            end = int(query["endTime"][0])
            starts.append(start)
            return [row for row in rows if start <= row[0] <= end][:1000]

        with patch.object(markout, "http_json", side_effect=page):
            prices = markout.fetch_prices(2, 1002)
        self.assertEqual(starts, [1000, 1001000])
        self.assertEqual(prices, {t: t * markout.USDC_UNIT for t in range(2, 1003)})

    def test_scale_near_an_integer_square_root(self):
        prices = {100: 2_000_000_000, 112: 2_200_000_000}
        swaps = [
            {"timestamp": 100, "weth": markout.WETH_UNIT},
            {"timestamp": 100, "weth": markout.WETH_UNIT // 10_000},
        ]
        self.assertEqual(markout.chance_scale(swaps, prices, 12), 200_000_000)

    def test_scale_uses_the_difference_of_the_two_integer_valuations(self):
        prices = {100: 2_000_000_001, 112: 2_000_000_002}
        half_eth = {"timestamp": 100, "weth": markout.WETH_UNIT // 2}
        self.assertEqual(markout.chance_scale([half_eth], prices, 12), 1)

    def test_distances_keep_one_micro_usdc_of_difference_before_ranking(self):
        price = 2_000 * markout.USDC_UNIT
        eth = 10_000_000
        reserves = {"usdc": price * eth + 1, "weth": eth * markout.WETH_UNIT}
        self.assertEqual(markout.distance_bps(reserves, price), Fraction(10_000, price * eth))


if __name__ == "__main__":
    unittest.main()
