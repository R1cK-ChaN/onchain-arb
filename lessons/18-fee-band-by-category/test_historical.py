"""Re-read synthetic event metadata and time-bounded charts from saved HTTP replies."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import historical
from book_evidence import Evidence


class HistoricalTest(unittest.TestCase):
    def setUp(self):
        self.event = {
            "id": "8", "title": "December decision?", "negRisk": True,
            "negRiskMarketID": "group", "negRiskAugmented": False,
            "startDate": "2026-11-01T00:00:00Z", "closed": False,
            "markets": [{
                "conditionId": "condition", "version": "v1", "clobTokenIds": '["12","13"]',
                "negRiskMarketID": "group", "negRisk": True, "outcomes": '["Yes","No"]',
                "groupItemTitle": "First outcome", "feesEnabled": True,
                "feeSchedule": {"exponent": 1, "rate": "0.01"}, "orderMinSize": 5,
                "closed": True, "closedTime": "2026-12-01T00:00:00Z", "outcomePrices": '["1","0"]',
            }],
        }

    def test_exact_title_during_window_and_complete_search(self):
        old = self.event | {"startDate": "2025-11-01T00:00:00Z",
                            "closed": True, "closedTime": "2025-12-01T00:00:00Z"}
        when = historical.utc("2026-11-30T11:51:00Z")
        reply = {"pagination": {"hasMore": False},
                 "events": [old, self.event, self.event | {"title": "Similar title"}]}
        self.assertEqual(historical.match_event(reply, self.event["title"], when), self.event)
        for invalid in (reply | {"events": [self.event, self.event | {"id": "9"}]},
                        reply | {"events": [old, self.event | {"closed": True}]},
                        reply | {"pagination": {"hasMore": True}}):
            with self.assertRaises(ValueError):
                historical.match_event(invalid, self.event["title"], when)

    def test_history_counts_only_inside_window_and_checks_conflicts(self):
        series = [{"t": 3, "p": "0.4"}, {"t": 1, "p": "0.6"}, {"t": 3, "p": "0.4"}]
        self.assertEqual(historical.chart_counts({"12": series}, ["12", "14"], 2, 3),
                         {"12": 1, "14": 0})
        for bad in ({"12": series + [{"t": 3, "p": "0.5"}]}, {"99": []}):
            with self.assertRaises(ValueError):
                historical.chart_counts(bad, ["12"], 2, 3)

    def test_known_original_ids_must_match_the_title_search(self):
        for key, original_id in historical.ORIGINAL_EVENT_IDS.items():
            with self.subTest(key=key), patch.dict(historical.TITLES, {key: self.event["title"]}, clear=True):
                source = Mock()
                event = self.event | {"id": original_id}
                source.request_json.return_value = {"events": [event], "pagination": {"hasMore": False}}
                self.assertEqual(historical.named_events(source)[key]["id"], original_id)
                event["id"] = "8"
                with self.assertRaisesRegex(ValueError, "event ID differs"):
                    historical.named_events(source)

    def test_metadata_resolutions_and_charts_replay_without_http(self):
        start, end = "2026-11-30T11:51:14.883Z", "2026-11-30T11:53:26.346Z"
        stamp = int(historical.utc(start).timestamp()) + 1
        replies = iter([
            {"pagination": {"hasMore": False}, "events": [self.event]},
            {"data": [{"condition_id": "condition", "status": "resolved", "payouts": [1000000, 0]}]},
            {"paths": {"/v2/trades": {"get": {"parameters": [
                {"name": "start", "description": "test filter"},
            ]}}}},
            {"history": {"12": [{"t": stamp, "p": "0.2"}]}},
        ])

        def open_response(request):
            response = io.BytesIO(json.dumps(next(replies)).encode())
            response.status = 200
            response.headers = {}
            return response

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(historical, "TITLES", {"test": self.event["title"]}), \
                patch.object(historical, "WINDOWS", {"late": (start, end, ("test",))}):
            with patch("book_evidence.open_request", side_effect=open_response) as download:
                online = historical.report(Evidence(tmp))
            self.assertEqual(download.call_count, 4)
            self.assertEqual(len(list(Path(tmp).glob("raw/*/*/attempt-001.body.gz"))), 4)
            self.assertEqual(online["events"]["test"]["rates_millionths"], [10000])
            self.assertTrue(online["events"]["test"]["closed_markets"][0]["payouts_agree"])
            self.assertEqual(online["chart_points"]["late"]["events"]["test"]["distinct_token_seconds"], 1)
            with patch("book_evidence.open_request", side_effect=AssertionError("offline used HTTP")):
                self.assertEqual(online, historical.report(Evidence(tmp, offline=True)))


if __name__ == "__main__":
    unittest.main()
