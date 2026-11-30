"""Offline checks for Gamma market selection and fee metadata."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from yes_no import fee_rate, fetch_json, main, pick_markets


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


def listing(condition, **fields):
    return {
        "enableOrderBook": True,
        "acceptingOrders": True,
        "conditionId": condition,
        "question": "Will it happen?",
        "version": "v2",
        "clobTokenIds": '["11","12"]',
        "positionIds": ["21", "22"],
        "feesEnabled": False,
        **fields,
    }


class MarketVersionTest(unittest.TestCase):
    def test_only_supported_versions_select_their_own_ids(self):
        listings = [listing(str(version), version=version) for version in ("v3", None, "v2", "v1")]
        with patch("yes_no.fetch_json", return_value=listings):
            selected = pick_markets(2)
        self.assertEqual(
            [(market["yes"], market["no"]) for market in selected],
            [("21", "22"), ("11", "12")],
        )

    def test_invalid_id_in_either_version_skips_the_market(self):
        for fields in (
            {"positionIds": [None, "23"]},
            {"version": "v1", "clobTokenIds": '["11",null]'},
            {"positionIds": ["+1", "1"]},
            {"positionIds": ["１", "1"]},
        ):
            with self.subTest(fields=fields):
                rows = [listing("bad", **fields), listing("good")]
                with patch("yes_no.fetch_json", return_value=rows):
                    selected = pick_markets(1)
                self.assertEqual([m["condition"] for m in selected], ["good"])

    def test_eligible_market_after_full_ineligible_page(self):
        rows = [listing(str(i), acceptingOrders=False) for i in range(3)] + [listing("good")]

        def page(url, *, cache_path=None):
            query = parse_qs(urlsplit(url).query)
            offset = int(query.get("offset", ["0"])[0])
            limit = int(query["limit"][0])
            return rows[offset:offset + limit]

        with patch("yes_no.fetch_json", side_effect=page):
            selected = pick_markets(1)
        self.assertEqual([m["condition"] for m in selected], ["good"])

    def test_same_token_cannot_supply_both_outcomes(self):
        for ids in (["23", "23"], [23, "23"]):
            with self.subTest(ids=ids):
                rows = [listing("repeated", positionIds=ids), listing("binary")]
                with patch("yes_no.fetch_json", return_value=rows):
                    selected = pick_markets(1)
                self.assertEqual([m["condition"] for m in selected], ["binary"])

    def test_decimal_id_aliases_cannot_supply_both_outcomes(self):
        for fields in (
            {"positionIds": ["01", "1"]},
            {"version": "v1", "clobTokenIds": '[1,"01"]'},
        ):
            with self.subTest(fields=fields):
                rows = [listing("alias", **fields), listing("binary", positionIds=["00", "002"])]
                with patch("yes_no.fetch_json", return_value=rows):
                    selected = pick_markets(1)
                self.assertEqual(
                    [(m["condition"], m["yes"], m["no"]) for m in selected],
                    [("binary", "0", "2")],
                )

    def test_exhausted_listing_counts_a_repeated_condition_once(self):
        row = listing("one")
        with patch("yes_no.fetch_json", side_effect=[[row, row], []]) as fetch:
            selected = pick_markets(2)
        self.assertEqual([m["condition"] for m in selected], ["one"])
        fetch.assert_called_once()


class PollSettingsTest(unittest.TestCase):
    def test_invalid_poll_settings_stop_before_discovery(self):
        cases = [["--polls", "-1"], ["--polls", "0"]]
        cases.extend(["--polls", "2", "--interval", v] for v in ("nan", "inf", "0", "-1"))
        for args in cases:
            with self.subTest(args=args):
                with (
                    patch("sys.argv", ["yes_no.py", *args]),
                    patch("yes_no.Path.mkdir") as mkdir,
                    patch("yes_no.fetch_json", side_effect=[[listing("one")], [], []]) as fetch,
                    patch("yes_no.time.sleep"),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(io.StringIO()),
                    self.assertRaises(SystemExit) as error,
                ):
                    main()
                self.assertEqual(error.exception.code, 2)
                fetch.assert_not_called()
                mkdir.assert_not_called()
