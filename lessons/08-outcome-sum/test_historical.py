"""Time and identifier boundaries for replay of the public market histories."""

import io
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from evidence import Evidence
from historical import bounds, chart_counts, exact_event, trade_counts


class HistoricalTest(unittest.TestCase):
    event = {"id": "12", "markets": [{"conditionId": "condition-a"}]}

    def test_exact_title_must_identify_one_event(self):
        rows = [{"id": "12", "title": "Winner"}, {"id": "123", "title": "Other Winner"}]
        self.assertEqual(exact_event(rows, "Winner"), "12")
        with self.assertRaises(ValueError):
            exact_event(rows + rows, "Winner")

    def test_record_and_replay_filters_chart_and_inclusive_trade_seconds(self):
        start, end = bounds("1205")
        chart = {"history": {"123": [{"t": start, "p": 0.5}, {"t": end + 1, "p": 0.75}]}}
        fills = [{"timestamp": stamp, "condition_id": "condition-a"} for stamp in (end + 1, end, start, start - 1)]
        first = {"data": fills[:2], "pagination": {"has_more": True, "next_cursor": "next"}}
        second = {"data": fills[2:], "pagination": {"has_more": True, "next_cursor": "older"}}
        wire = []
        for reply in (chart, first, second):
            response = io.BytesIO(json.dumps(reply).encode())
            response.status = 200
            response.headers = {}
            wire.append(response)

        with tempfile.TemporaryDirectory() as recordings:
            for offline in (False, True):
                with self.subTest(offline=offline), patch("evidence.open_request", side_effect=(
                    AssertionError("offline requested network") if offline else wire
                )) as send:
                    source = Evidence(recordings, offline=offline)
                    self.assertEqual(chart_counts(source, "x", ["123", "456"], "1205"),
                                     {"123": 1})
                    self.assertEqual(trade_counts(source, "x", self.event, ["1205"]), {"1205": 2})
                    self.assertEqual(send.call_count, 0 if offline else 3)

    def test_wrong_token_and_trade_condition_fail_the_check(self):
        source = Mock()
        source.json.return_value = {"history": {"456": []}}
        with self.assertRaisesRegex(ValueError, "unexpected token"):
            chart_counts(source, "x", ["123"], "1205")
        source.json.return_value = {"data": [{"timestamp": 0, "condition_id": "unrelated"}]}
        with self.assertRaisesRegex(ValueError, "unexpected trade"):
            trade_counts(source, "x", self.event, ["1205"])


if __name__ == "__main__":
    unittest.main()
