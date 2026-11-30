import json
import unittest
from unittest import mock
from urllib.error import HTTPError

import pick_event as pick


def event():
    market_id = "0x" + "ab" * 31 + "00"
    markets = []
    for index in (2, 0, 1):
        markets.append(
            {
                "id": str(100 + index),
                "question": f"Does outcome {index} win?",
                "negRiskMarketID": market_id,
                "questionID": f"0x{int(market_id, 16) + index:064x}",
                "conditionId": f"0x{200 + index:064x}",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": json.dumps([str(2**240 + index * 2), str(2**240 + index * 2 + 1)]),
                "positionIds": ["1", "2"],
                "version": "v1",
                "negRisk": True,
                "active": True,
                "closed": False,
                "acceptingOrders": True,
                "enableOrderBook": True,
            }
        )
    return {
        "id": "42", "title": "Test event", "slug": "test-event", "markets": markets,
        "negRisk": True, "negRiskAugmented": False, "negRiskMarketID": market_id,
        "active": True, "closed": False,
    }


class CandidateTests(unittest.TestCase):
    @mock.patch.object(pick, "pinned_block", return_value={"block": 123})
    @mock.patch.object(pick, "fetch")
    def test_discovery_skips_incomplete_events_but_replay_reports_them(self, fetch, block):
        good = event()
        good["id"] = "43"
        cases = (
            ("questionID", None),
            ("clobTokenIds", '["invalid", "1"]'),
            ("clobTokenIds", json.dumps("12")),
            ("clobTokenIds", json.dumps({"1": "10", "2": "20"})),
            ("clobTokenIds", '["1", "2", "3"]'),
            ("questionID", "0x" + "ab" * 31 + "03"),
        )
        for field, value in cases:
            with self.subTest(field=field, value=value):
                bad = event()
                if value is None:
                    del bad["markets"][0][field]
                else:
                    bad["markets"][0][field] = value
                fetch.return_value = [bad, good]
                self.assertEqual(pick.acquire(None, None)["eventId"], "43")
                fetch.return_value = bad
                with self.assertRaises((KeyError, ValueError)):
                    pick.acquire(42, 123)

    def test_uses_ctf_ids_and_sorts_by_adapter_index(self):
        saved = pick.describe_event(event())
        self.assertEqual([q["marketId"] for q in saved["questions"]], ["100", "101", "102"])
        self.assertEqual(saved["questions"][0]["yesToken"], str(2**240))
        self.assertEqual(saved["questions"][0]["noToken"], str(2**240 + 1))

    def test_rejects_gaps_and_duplicate_indices(self):
        for last_byte in ("03", "00"):
            with self.subTest(last_byte=last_byte):
                e = event()
                q = e["markets"][0]
                q["questionID"] = q["questionID"][:-2] + last_byte
                with self.assertRaisesRegex(ValueError, "consecutive"):
                    pick.describe_event(e)

    def test_active_v1_non_augmented_questions_only(self):
        e = event()
        self.assertTrue(pick.eligible(e))
        e["negRiskAugmented"] = True
        self.assertFalse(pick.eligible(e))
        e["negRiskAugmented"] = False
        e["markets"][0]["version"] = "v2"
        self.assertFalse(pick.eligible(e, replay=True))
        e["markets"][0]["version"] = "v1"
        e["markets"][0]["closed"] = True
        self.assertFalse(pick.eligible(e))
        self.assertTrue(pick.eligible(e, replay=True))

    def test_requires_explicit_non_augmented_flag(self):
        e = event()
        del e["negRiskAugmented"]
        for fields in ({}, {"negRiskAugmented": None}, {"negRiskAugmented": 0}):
            for replay in (False, True):
                with self.subTest(fields=fields, replay=replay):
                    self.assertFalse(pick.eligible({**e, **fields}, replay=replay))

    @mock.patch.object(pick, "fetch")
    def test_finalized_block_requires_one_reply_per_request(self, fetch):
        chain = {"id": 0, "result": "0x89"}
        first = {"id": 1, "result": {"number": "0xa", "hash": "0x" + "aa" * 32, "timestamp": "0x1"}}
        second = {"id": 1, "result": {"number": "0xb", "hash": "0x" + "bb" * 32, "timestamp": "0x2"}}
        for replies in ([chain, first, second], [first, second], [chain, {**first, "id": 2}]):
            with self.subTest(ids=[item["id"] for item in replies]):
                fetch.return_value = replies
                with self.assertRaisesRegex(ValueError, "batch"):
                    pick.pinned_block(None)

    @mock.patch.object(pick, "fetch")
    def test_pins_requested_block_even_if_batch_replies_are_reordered(self, fetch):
        header = {"hash": "0x" + "12" * 32, "number": "0x64", "timestamp": "0x1"}
        fetch.return_value = [{"id": 1, "result": header}, {"id": 0, "result": "0x89"}]
        self.assertEqual(pick.pinned_block(100)["blockHash"], header["hash"])
        self.assertEqual(fetch.call_args.args[1][1]["params"], ["0x64", False])
        with self.assertRaisesRegex(ValueError, "requested block"):
            pick.pinned_block(99)
        fetch.return_value[1]["result"] = "0x1"
        with self.assertRaisesRegex(ValueError, "chain ID"):
            pick.pinned_block(100)

    @mock.patch.object(pick.time, "sleep")
    @mock.patch("urllib.request.urlopen")
    def test_waits_before_retrying_429(self, urlopen, sleep):
        url = "https://example.com"
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b'{"ok": true}'
        cases = (("120", 0, 120), (date, 0, 120), (date, 30, 90), (date, 130, 5), ("invalid", 0, 5))
        for header, now, wait in cases:
            with self.subTest(header=header, now=now), mock.patch.object(pick.time, "time", return_value=now):
                sleep.reset_mock()
                limited = HTTPError(url, 429, "rate limited", {"Retry-After": header}, None)
                urlopen.side_effect = [limited, response]
                self.assertEqual(pick.fetch(url), {"ok": True})
                sleep.assert_called_once_with(wait)


if __name__ == "__main__":
    unittest.main()
