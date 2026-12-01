"""Replay pinned-window price and identity checks from small public-API fixtures."""

import io
import json
import tempfile
import unittest
from unittest.mock import patch

import http_archive
import market_history


def reply(value):
    response = io.BytesIO(json.dumps(value).encode())
    response.status = 200
    response.headers = {}
    return response


class MarketHistoryTest(unittest.TestCase):
    def setUp(self):
        self.question = "Will Alice win?"
        examples = patch.object(market_history, "EXAMPLES", (("match", "Alice", self.question),))
        examples.start()
        self.addCleanup(examples.stop)
        self.condition = "0x" + "1" * 64
        self.market = {"id": "1", "question": self.question, "version": "v2",
                       "outcomes": '["Yes","No"]', "positionIds": ["10", "20"],
                       "conditionId": self.condition, "createdAt": "2026-11-29T12:00:00Z"}
        self.search = {"events": [{"markets": [{"id": "2", "question": "Who is Alice?"},
                                               self.market]}]}
        self.clob = {"condition_id": self.condition, "tokens": [
            {"outcome": "Yes", "token_id": "10"}, {"outcome": "No", "token_id": "20"}]}

    def test_price_window_market_identity_and_archived_output(self):
        start = int(market_history.START.timestamp())
        end = int(market_history.END.timestamp())
        inside = {"t": start + 1, "p": 0.25}
        resolutions = {"data": [{"condition_id": self.condition, "status": "pending"}]}
        history = {"history": {"10": [{"t": start, "p": 0.5}, inside, {"t": end + 1, "p": 0.75}],
                               "20": []}}
        with tempfile.TemporaryDirectory() as directory:
            responses = map(reply, (self.search, self.market, self.clob, resolutions, history))
            with patch.object(http_archive, "open_request", side_effect=responses) as send:
                online = market_history.check(http_archive.Archive(directory))
            self.assertEqual(json.loads(send.call_args.args[0].data),
                             {"markets": ["10", "20"], "start_ts": start, "end_ts": end, "fidelity": 1})
            expected = {"question": self.question, "id": "1", "condition": self.condition,
                        "version": "v2", "outcomes": ["Yes", "No"], "token_ids": ["10", "20"],
                        "resolution": {"status": "pending"}, "chart": [
                            {"in_window": [inside], "outside_window": 2},
                            {"in_window": [], "outside_window": 0}]}
            self.assertEqual(online, {"match": expected})
            with patch.object(http_archive, "open_request", side_effect=AssertionError("network")):
                replay = market_history.check(http_archive.Archive(directory, offline=True))
            self.assertEqual(replay, online)

    def test_condition_or_token_order_mismatch_fails_on_record_and_replay(self):
        invalid_rows = (dict(self.clob, condition_id="0x" + "2" * 64),
                        dict(self.clob, tokens=list(reversed(self.clob["tokens"]))))
        for row in invalid_rows:
            with self.subTest(row=row), tempfile.TemporaryDirectory() as directory:
                with patch.object(http_archive, "open_request",
                                  side_effect=map(reply, (self.search, self.market, row))):
                    with self.assertRaisesRegex(ValueError, "Gamma and CLOB identities differ"):
                        market_history.check(http_archive.Archive(directory))
                with patch.object(http_archive, "open_request", side_effect=AssertionError("network")):
                    with self.assertRaisesRegex(ValueError, "Gamma and CLOB identities differ"):
                        market_history.check(http_archive.Archive(directory, offline=True))


if __name__ == "__main__":
    unittest.main()
