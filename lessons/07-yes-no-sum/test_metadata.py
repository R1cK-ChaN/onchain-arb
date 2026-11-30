"""Offline checks for Gamma market selection and fee metadata."""

import io
import unittest
from unittest.mock import patch

from yes_no import fee_rate, fetch_json, pick_markets


class FeeMetadataTest(unittest.TestCase):
    def test_fee_free_and_unknown_are_distinct(self):
        self.assertEqual(fee_rate({"feesEnabled": False, "feeSchedule": None}), 0)
        for market in (
            {"feesEnabled": True, "feeSchedule": None},
            {"feesEnabled": True, "feeSchedule": {"exponent": 1}},
            {"feesEnabled": True, "feeSchedule": {"exponent": 2, "rate": "0.05"}},
            {"feesEnabled": True, "feeSchedule": {"exponent": True, "rate": "0.05"}},
            {"feesEnabled": None},
            {},
        ):
            with self.subTest(market=market):
                self.assertIsNone(fee_rate(market))

    def test_json_number_keeps_exact_rate_precision(self):
        for literal, expected in (
            ("0.050000000000000001", None),
            ("0.05000000000000000000000000000000001", None),
            ("0.050000000000000000", 50_000),
            ("0", 0),
        ):
            with self.subTest(literal=literal):
                raw = '{"feesEnabled":true,"feeSchedule":{"exponent":1,"rate":%s}}' % literal
                response = io.BytesIO(raw.encode())
                with patch("urllib.request.urlopen", return_value=response):
                    self.assertEqual(fee_rate(fetch_json("https://example.test")), expected)


class MarketVersionTest(unittest.TestCase):
    def test_only_supported_versions_select_their_own_ids(self):
        common = {
            "enableOrderBook": True,
            "acceptingOrders": True,
            "conditionId": "condition",
            "question": "Will it happen?",
            "clobTokenIds": '["old-yes","old-no"]',
            "positionIds": ["new-yes", "new-no"],
            "feesEnabled": False,
        }
        listings = [dict(common, version=version) for version in ("v3", None, "v2", "v1")]
        with patch("yes_no.fetch_json", return_value=listings):
            selected = pick_markets(2)
        self.assertEqual(
            [(market["yes"], market["no"]) for market in selected],
            [("new-yes", "new-no"), ("old-yes", "old-no")],
        )
