"""Offline checks for yes_no.py. Run: python3 -m unittest discover -s lessons/07-yes-no-sum"""

import unittest
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from yes_no import (
    MICRO, fetch_json, measure, mirror_differences, observe, quantile, taker_fee, to_micro,
)


def book(bids, asks):
    """A book as the API returns it: decimal strings, bids ascending, asks descending."""
    return {
        "bids": [{"price": p, "size": s} for p, s in sorted(bids)],
        "asks": [{"price": p, "size": s} for p, s in sorted(asks, reverse=True)],
    }


# YES trades 0.38 / 0.40. Each NO level is a YES level seen from the other side.
YES = book(bids=[("0.37", "500"), ("0.38", "120.5")], asks=[("0.40", "80"), ("0.41", "900")])
NO = book(bids=[("0.59", "900"), ("0.60", "80")], asks=[("0.62", "120.5"), ("0.63", "500")])


class ToMicroTest(unittest.TestCase):
    def test_decimal_strings_convert_exactly(self):
        self.assertEqual(to_micro("0.039"), 39_000)
        self.assertEqual(to_micro("981.96"), 981_960_000)
        self.assertEqual(to_micro("1"), MICRO)
        # 0.1 + 0.2 is not 0.3 in floats; it is in integers.
        self.assertEqual(to_micro("0.1") + to_micro("0.2"), to_micro("0.3"))

    def test_a_value_finer_than_one_millionth_is_refused(self):
        with self.assertRaises(ValueError):
            to_micro("0.0000001")


class MirrorTest(unittest.TestCase):
    def test_no_book_is_the_yes_book_seen_from_the_other_side(self):
        self.assertEqual(mirror_differences(YES, NO), [])

    def test_a_level_with_another_size_is_reported(self):
        other = book(
            bids=[("0.59", "900"), ("0.60", "80")], asks=[("0.62", "120"), ("0.63", "500")]
        )
        self.assertEqual(
            mirror_differences(YES, other), [("asks", 620_000, 120_500_000, 120_000_000)]
        )

    def test_a_level_missing_from_one_book_is_reported(self):
        other = book(bids=[("0.60", "80")], asks=[("0.62", "120.5"), ("0.63", "500")])
        self.assertEqual(mirror_differences(YES, other), [("bids", 590_000, 900_000_000, 0)])


class MeasureTest(unittest.TestCase):
    def test_zero_size_asks_do_not_set_the_pair_price(self):
        side = book(bids=[], asks=[("0.30", "0"), ("0.60", "100")])
        result = measure(side, side)
        self.assertEqual(result["ask_sum"], 1_200_000)
        self.assertEqual(result["pair_size"], 100 * MICRO)

    def test_only_zero_size_bids_leave_no_pair_quote(self):
        side = book(bids=[("0.60", "0")], asks=[])
        self.assertIsNone(measure(side, side))

    def test_on_a_mirrored_book_both_sums_miss_one_by_the_spread(self):
        result = measure(YES, NO)
        self.assertEqual(result["yes_spread"], 20_000)
        self.assertEqual(result["ask_sum"], MICRO + 20_000)  # 0.40 + 0.62
        self.assertEqual(result["bid_sum"], MICRO - 20_000)  # 0.38 + 0.60
        self.assertEqual(result["pair_size"], 80_000_000)  # 80 at 0.40, 120.5 at 0.62

    def test_asks_that_sum_below_one_would_be_seen(self):
        # Not a mirrored pair. If two books like this ever rested, a complete
        # set would cost 0.97 and merge into 1.
        cheap_no = book(bids=[("0.55", "10")], asks=[("0.57", "10")])
        result = measure(YES, cheap_no)
        self.assertEqual(result["ask_sum"], MICRO - 30_000)

    def test_two_asks_are_measured_without_a_yes_bid(self):
        yes = book(bids=[], asks=[("0.40", "80")])
        no = book(bids=[("0.57", "20")], asks=[("0.58", "100")])
        result = measure(yes, no)
        self.assertEqual(result["ask_sum"], 980_000)
        self.assertEqual(result["pair_size"], 80_000_000)
        self.assertIsNone(result["bid_sum"])
        self.assertIsNone(result["yes_spread"])

    def test_two_bids_are_measured_without_a_no_ask(self):
        yes = book(bids=[("0.42", "80")], asks=[("0.43", "20")])
        no = book(bids=[("0.60", "100")], asks=[])
        result = measure(yes, no)
        self.assertEqual(result["bid_sum"], 1_020_000)
        self.assertEqual(result["yes_spread"], 10_000)
        self.assertIsNone(result["ask_sum"])
        self.assertIsNone(result["pair_size"])

    def test_books_with_neither_pair_quote_are_skipped(self):
        yes = book(bids=[("0.99", "5")], asks=[])
        no = book(bids=[], asks=[("0.01", "5")])
        self.assertIsNone(measure(yes, no))


class ObserveTest(unittest.TestCase):
    def test_blank_hash_on_either_book_skips_the_pair(self):
        side = book(bids=[("0.60", "100")], asks=[("0.70", "100")])
        for yes_hash, no_hash in [(" ", " "), ("y", " "), (" ", "n"), (123, "n")]:
            with self.subTest(yes_hash=yes_hash, no_hash=no_hash):
                batch = [
                    dict(side, asset_id="Y", timestamp="10", hash=yes_hash),
                    dict(side, asset_id="N", timestamp="10", hash=no_hash),
                ]
                with patch("yes_no.fetch_json", return_value=batch):
                    measured, skipped = observe([{"yes": "Y", "no": "N"}], polls=1, interval=0)
                self.assertEqual(measured, [])
                self.assertEqual(skipped["missing"], 1)

    def test_only_a_change_to_no_still_counts_as_a_distinct_pair_state(self):
        yes = dict(YES, asset_id="Y", timestamp="1000", hash="y")
        no = dict(NO, asset_id="N", timestamp="1000", hash="n1")
        changed_no = dict(no, hash="n2", asks=book([], [("0.62", "120"), ("0.63", "500")])["asks"])
        markets = [{"yes": "Y", "no": "N"}]
        with patch("yes_no.fetch_json", side_effect=[[yes, no], [yes, changed_no], [yes, no]]):
            measurements, _ = observe(markets, polls=3, interval=0)
        self.assertEqual(len(measurements), 3)
        self.assertEqual(len({m["state"] for m in measurements}), 2)

    def test_different_timestamps_and_missing_books_are_skipped(self):
        yes = dict(YES, asset_id="Y", timestamp="1000", hash="y")
        no = dict(NO, asset_id="N", timestamp="1001", hash="n")
        with patch("yes_no.fetch_json", side_effect=[[yes, no], [yes]]):
            measurements, skipped = observe([{"yes": "Y", "no": "N"}], polls=2, interval=0)
        self.assertEqual(measurements, [])
        self.assertEqual(skipped["different_state"], 1)
        self.assertEqual(skipped["missing"], 1)

    def test_missing_state_identifiers_are_skipped(self):
        yes = dict(YES, asset_id="Y", timestamp="1000", hash="y")
        no = dict(NO, asset_id="N", timestamp="1000", hash="n")
        responses = [
            [dict(yes, timestamp=None), dict(no, timestamp=None)],
            [yes, dict(no, hash=None)],
        ]
        with patch("yes_no.fetch_json", side_effect=responses):
            measurements, skipped = observe([{"yes": "Y", "no": "N"}], polls=2, interval=0)
        self.assertEqual(measurements, [])
        self.assertEqual(skipped["missing"], 2)


class TakerFeeTest(unittest.TestCase):
    """Rows of the published fee table (PF-16): 100 shares."""

    def test_rate_0_05_at_half(self):
        self.assertEqual(taker_fee(to_micro("100"), to_micro("0.50"), to_micro("0.05")), 1_250_000)

    def test_rate_0_05_near_the_edge(self):
        # The table prints 0.24; the unrounded value is 0.2375.
        self.assertEqual(taker_fee(to_micro("100"), to_micro("0.05"), to_micro("0.05")), 237_500)

    def test_fee_is_the_same_at_p_and_at_one_minus_p(self):
        low = taker_fee(to_micro("100"), to_micro("0.30"), to_micro("0.01"))
        high = taker_fee(to_micro("100"), to_micro("0.70"), to_micro("0.01"))
        self.assertEqual((low, high), (210_000, 210_000))

    def test_a_fee_below_the_fifth_decimal_is_zero(self):
        self.assertEqual(taker_fee(to_micro("0.001"), to_micro("0.001"), to_micro("0.01")), 0)

    def test_the_fee_keeps_five_decimals_and_drops_the_rest(self):
        # 3 * 0.05 * 0.123 * 0.877 = 0.01618065
        self.assertEqual(taker_fee(to_micro("3"), to_micro("0.123"), to_micro("0.05")), 16_180)


class QuantileTest(unittest.TestCase):
    def test_exact_rank_at_decimal_boundary(self):
        self.assertEqual(quantile(range(1, 51), 0.14), 7)

    def test_quantile_returns_an_observed_value(self):
        values = [5, 1, 3, 2, 4]
        self.assertEqual([quantile(values, q) for q in (0.5, 0.9, 1.0)], [3, 5, 5])


class FetchTest(unittest.TestCase):
    def test_429_honors_retry_after_seconds_and_http_date(self):
        url = "https://example.invalid/books"
        for header, delay in [
            ("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:00 GMT", 1), ("invalid", 1), (None, 1),
        ]:
            with self.subTest(header=header):
                headers = {"Retry-After": header} if header is not None else {}
                limited = HTTPError(url, 429, "rate limited", headers, None)
                with (
                    patch("yes_no.urllib.request.urlopen", side_effect=[limited, BytesIO(b"[]")]),
                    patch("yes_no.time.time", return_value=0),
                    patch("yes_no.time.sleep") as sleep,
                ):
                    self.assertEqual(fetch_json(url), [])
                    sleep.assert_called_once_with(delay)

    def test_cache_preserves_raw_response(self):
        raw = b'[ { "rate": 0.1234567890123456789 } ]\n'
        with TemporaryDirectory() as directory:
            path = Path(directory) / "markets-0.json"
            with patch("yes_no.urllib.request.urlopen", return_value=BytesIO(raw)):
                result = fetch_json("https://example.invalid/markets", cache_path=path)
            self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(result, [{"rate": Decimal("0.1234567890123456789")}])


if __name__ == "__main__":
    unittest.main()
