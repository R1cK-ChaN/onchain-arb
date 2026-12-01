import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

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
    def test_discovery_skips_incomplete_events_but_replay_reports_them(self, block):
        evidence = mock.Mock()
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
                evidence.request.return_value = ([bad, good], "2026-12-01T00:00:00+00:00")
                result = pick.acquire(None, None, evidence)
                self.assertEqual((result["eventId"], result["pageRank"], result["eventsOnPage"]), ("43", 2, 2))
                evidence.request.return_value = (bad, "2026-12-01T00:00:00+00:00")
                with self.assertRaises((KeyError, ValueError)):
                    pick.acquire(42, 123, evidence)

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

    def test_finalized_block_requires_one_reply_per_request(self):
        evidence = mock.Mock()
        chain = {"jsonrpc": "2.0", "id": 0, "result": "0x89"}
        first = {"jsonrpc": "2.0", "id": 1, "result": {"number": "0xa", "hash": "0x" + "aa" * 32, "timestamp": "0x1"}}
        second = {"jsonrpc": "2.0", "id": 1, "result": {"number": "0xb", "hash": "0x" + "bb" * 32, "timestamp": "0x2"}}
        for replies in (
            [chain, first, second], [first, second], [chain, {**first, "id": 2}],
            [chain, {**first, "id": True}], [{**chain, "id": 0.0}, first], [chain, {**first, "jsonrpc": "1.0"}],
        ):
            with self.subTest(ids=[item["id"] for item in replies]):
                evidence.request.return_value = replies, "timestamp"
                with self.assertRaisesRegex(ValueError, "batch"):
                    pick.pinned_block(None, evidence)

    def test_rejects_rpc_errors_and_absent_results(self):
        evidence = mock.Mock()
        chain = {"jsonrpc": "2.0", "id": 0, "result": "0x89"}
        for body in ({}, {"result": None}, {"error": {"code": -1}}, {"result": {}, "error": None}):
            with self.subTest(body=body):
                evidence.request.return_value = [chain, {"jsonrpc": "2.0", "id": 1, **body}], "timestamp"
                with self.assertRaisesRegex(ValueError, "eth_getBlockByNumber"):
                    pick.pinned_block(100, evidence)

    def test_pins_requested_block_even_if_batch_replies_are_reordered(self):
        evidence = mock.Mock()
        header = {"hash": "0x" + "12" * 32, "number": "0x64", "timestamp": "0x1"}
        replies = [{"jsonrpc": "2.0", "id": 1, "result": header}, {"jsonrpc": "2.0", "id": 0, "result": "0x89"}]
        evidence.request.return_value = replies, "timestamp"
        self.assertEqual(pick.pinned_block(100, evidence)["blockHash"], header["hash"])
        self.assertEqual(evidence.request.call_args.args[1][1]["params"], ["0x64", False])
        with self.assertRaisesRegex(ValueError, "requested block"):
            pick.pinned_block(99, evidence)
        replies[1]["result"] = "0x1"
        with self.assertRaisesRegex(ValueError, "chain ID"):
            pick.pinned_block(100, evidence)

    def test_offline_looks_for_raw_replies_even_if_output_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "candidates.json").write_text("{}")
            with self.assertRaisesRegex(FileNotFoundError, "No saved selector requests"):
                pick.main(["--data-dir", tmp, "--offline"])

    def test_can_resume_or_refresh_one_sample_without_changing_another(self):
        with tempfile.TemporaryDirectory() as tmp:
            def get(event_id=None, number=None, refresh=False, offline=False):
                return pick.request_directory(Path(tmp), event_id, number, refresh, offline)

            first = get()
            pinned = get(42, 123)
            self.assertEqual(get(offline=True), first)
            refreshed = get(refresh=True)
            self.assertNotEqual(first, refreshed)
            self.assertTrue(first.is_dir())
            self.assertEqual(get(), refreshed)
            self.assertEqual(get(42, 123, offline=True), pinned)

    def test_selector_rebuilds_candidate_json_and_stdout_from_saved_http(self):
        header = {"hash": "0x" + "12" * 32, "number": "0x7b", "timestamp": "0x1"}
        replies = [
            {"jsonrpc": "2.0", "id": 1, "result": header},
            {"jsonrpc": "2.0", "id": 0, "result": "0x89"},
        ]

        def response(value):
            result = mock.MagicMock(status=200, headers={})
            result.__enter__.return_value = result
            result.read.return_value = json.dumps(value).encode()
            return result

        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(pick.os.environ, {"RPC_URL": "https://example.org"}):
            args = ["--data-dir", tmp, "--event-id", "42", "--block", "123"]
            candidate = Path(tmp) / "candidates.json"
            online, offline = io.StringIO(), io.StringIO()
            with mock.patch("urllib.request.OpenerDirector.open", side_effect=[response(event()), response(replies)]) as http:
                with redirect_stdout(online):
                    pick.main(args)
                self.assertEqual(http.call_count, 2)
            original = candidate.read_bytes()
            self.assertEqual(json.loads(original)["eventId"], "42")
            self.assertEqual(json.loads(original)["blockHash"], header["hash"])
            candidate.write_text('{"untrusted": true}')
            with mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("network")):
                with mock.patch.dict(pick.os.environ, {"RPC_URL": "https://example.invalid"}), redirect_stdout(offline):
                    pick.main([*args, "--offline"])
            self.assertEqual(candidate.read_bytes(), original)
            self.assertEqual(online.getvalue(), offline.getvalue())

    def test_empty_selection_keeps_the_page_size_and_pinned_header(self):
        e = event()
        e["closed"] = True
        evidence = mock.Mock()
        header = {"hash": "0x" + "12" * 32, "number": "0x64", "timestamp": "0x1"}
        evidence.request.side_effect = [
            ([e], "2026-12-01T00:00:00+00:00"),
            ([{"jsonrpc": "2.0", "id": 0, "result": "0x89"}, {"jsonrpc": "2.0", "id": 1, "result": header}], "timestamp"),
        ]
        saved = pick.acquire(None, None, evidence)
        self.assertEqual((saved["eventId"], saved["eventsOnPage"], saved["block"]), (None, 1, 100))
        self.assertEqual(saved["gammaReadUtc"], "2026-12-01T00:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
