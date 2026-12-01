"""The history audit retains the original windows and replays its request bodies."""

import io
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

import history
from evidence import Evidence


def response(value):
    result = io.BytesIO(json.dumps(value).encode())
    result.status = 200
    result.headers = {}
    return result


class HistoryTest(unittest.TestCase):
    def test_contract_terms_share_a_single_read_and_reject_invalid_documents(self):
        url = "https://assets.kalshi.com/contract_terms/WEATHER.pdf"
        rows = [{"series": {"contract_terms_url": url}}] * 2
        source = Mock()
        source.read.return_value = {"data": b"%PDF-1.7\n\n%%EOF\n"}
        result = history.contract_terms(source, rows)
        self.assertEqual(result[url]["bytes"], len(source.read.return_value["data"]))
        self.assertEqual(len(result[url]["sha256"]), 64)
        source.read.assert_called_once_with(url, as_bytes=True)
        source.read.return_value = {"data": b"<html>unavailable</html>"}
        with self.assertRaisesRegex(ValueError, "Invalid contract PDF"):
            history.contract_terms(source, rows)
        with self.assertRaisesRegex(ValueError, "Unexpected Kalshi contract-terms URL"):
            history.contract_terms(source, [{"series": {"contract_terms_url": url + "?token=example"}}])

    def test_partial_minutes_and_both_sides(self):
        candle = {"end_period_ts": 60,
                  "yes_bid": {"low_dollars": "0.37", "high_dollars": "0.39"},
                  "yes_ask": {"low_dollars": "0.40", "high_dollars": "0.41"}}
        rows = [dict(candle, end_period_ts=t) for t in (60, 120, 180)]
        actual = history.candle_summary(rows, 60_001, 120_999)
        self.assertEqual(actual["overlapping_minutes"], 2)
        self.assertEqual(actual["first_minute_end_ts"], 120)
        self.assertEqual(actual["first_minute_quotes"], {
            "yes_bid": ["0.37", "0.39"], "yes_ask": ["0.4", "0.41"],
            "no_bid": ["0.59", "0.6"], "no_ask": ["0.61", "0.63"],
        })
        self.assertIsNone(history.quote_bounds({"low_dollars": None, "high_dollars": None}))
        self.assertNotIn("first_minute_quotes", history.candle_summary([rows[-1]], 60_001, 120_999))
        with self.assertRaisesRegex(ValueError, "quote range"):
            history.quote_bounds({"low_dollars": "0.5", "high_dollars": "0.4"})

    def test_same_window_replays_chart_and_resolution_from_handmade_replies(self):
        pair = {"gamma_id": "1", "kalshi_ticker": "TEST-26-A",
                "poly": {"closed": True, "conditionId": "c", "yes_token": "b", "no_token": "a"}}
        replies = [
            {"data": [{"condition_id": "c", "status": "resolved"}]},
            {"condition_id": "c", "closed": True,
             "tokens": [{"outcome": "Blue", "token_id": "a", "winner": False},
                        {"outcome": "Red", "token_id": "b", "winner": True}]},
            {"history": {"a": [], "b": [{"t": 75, "p": ".1"}, {"t": 76, "p": ".6"},
                                         {"t": 78, "p": ".7"}]}},
            {"markets": [{"market_ticker": "TEST-26-A", "candlesticks": []}]},
        ]
        period = (("1970-01-01T00:01:15.174Z", "1970-01-01T00:01:17.414Z"),)
        with tempfile.TemporaryDirectory() as directory, patch.object(history, "WINDOWS", period):
            with patch("evidence.open_request", side_effect=list(map(response, replies))) as online:
                result = history.reread(Evidence(directory), [pair.copy()])
                self.assertEqual(online.call_count, 4)
            with patch("evidence.open_request", side_effect=AssertionError("network accessed offline")):
                self.assertEqual(history.reread(Evidence(directory, offline=True), [pair.copy()]), result)
        self.assertEqual(result["windows"][0]["poly"]["b"], {"count": 1, "low": "0.6", "high": "0.6"})
        self.assertTrue(result["markets"][0]["clob_outcomes"]["tokens"][0]["winner"])
        with self.assertRaisesRegex(ValueError, "Unexpected or repeated"):
            history.by_id([{"ticker": "wrong"}], "ticker", ["right"])


if __name__ == "__main__":
    unittest.main()
