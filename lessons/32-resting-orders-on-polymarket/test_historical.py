import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from historical import compare_prices, compare_trades, get_charts, get_trades
from http_evidence import Evidence


class Reply(io.BytesIO):
    def __init__(self, body, status=200, **headers):
        super().__init__(body)
        self.status = status
        self.headers = headers


class HistoricalHttpTests(unittest.TestCase):
    def test_exact_bodies_retry_metadata_and_offline_replay(self):
        url = "https://clob.polymarket.com/batch-prices-history"
        body = {"markets": ["123"], "start_ts": 10, "end_ts": 20, "fidelity": 1}
        raw = gzip.compress(b'{ "history": { "123": [ { "t": 12, "p": 0.50 } ] } }\n', mtime=0)
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            calls = [Reply(b"try later", 429, **{"Retry-After": "5"}),
                     Reply(raw, **{"Content-Encoding": "gzip"})]
            with patch("http_evidence.open_public", side_effect=calls) as send, patch("http_evidence.time.sleep") as sleep:
                live = Evidence(directory)
                result = live.request_json(url, body)
                self.assertEqual(2, live.network_requests)
                self.assertEqual(2, send.call_count)
                sleep.assert_called_once_with(5)
            journal, = directory.rglob("request.json")
            record = json.loads(journal.read_bytes())
            self.assertEqual(record["request"], {"provider": "clob.polymarket.com", "method": "POST",
                                                  "url": url, "body": body, "sample": None})
            first, last = record["attempts"]
            for index, attempt, status, wait, exact in ((1, first, 429, "5", b"try later"), (2, last, 200, None, raw)):
                self.assertEqual(index, attempt["attempt"])
                self.assertEqual(status, attempt["http_status"])
                self.assertEqual(wait, attempt["retry_after"])
                self.assertTrue(attempt["utc"].endswith("+00:00"))
                self.assertEqual(exact, gzip.decompress((journal.parent / attempt["file"]).read_bytes()))
            self.assertEqual((first["start_ms"], last["start_ms"], last["read_ms"]), result[:3])
            self.assertEqual("0.50", result[3]["history"]["123"][0]["p"])
            with patch("http_evidence.open_public", side_effect=AssertionError("network")):
                saved = Evidence(directory, offline=True)
                self.assertEqual(result, saved.request_json(url, body))
                self.assertEqual(result, Evidence(directory).request_json(url, body))
                with self.assertRaisesRegex(ValueError, "missing successful reply"):
                    saved.request_json(url, body, sample="new")
                last["http_status"] = 429
                journal.write_text(json.dumps(record))
                with self.assertRaisesRegex(ValueError, "invalid successful response"):
                    saved.request_json(url, body)

    def test_resume_keeps_failed_attempts_and_waits_before_retry(self):
        url = "https://data-api.polymarket.com/v2/resolutions?condition=one"
        with tempfile.TemporaryDirectory() as name:
            calls = [ConnectionResetError("disconnect"), Reply(b"busy", 503, **{"Retry-After": "60"})]
            with patch("http_evidence.open_public", side_effect=calls), patch(
                "http_evidence.time.sleep", side_effect=[None, KeyboardInterrupt]
            ):
                with self.assertRaises(KeyboardInterrupt):
                    Evidence(name).request_json(url)
            journal, = Path(name).rglob("request.json")
            first, second = json.loads(journal.read_bytes())["attempts"]
            self.assertIsNone(first["http_status"])
            self.assertEqual(first["transport_error"], "ConnectionResetError")
            self.assertEqual(second["http_status"], 503)
            self.assertEqual(second["retry_at_ms"] - second["read_ms"], 60_000)
            now = (second["read_ms"] + 10_000) * 1_000_000
            with patch("http_evidence.open_public", return_value=Reply(b'{"ok":true}')), patch(
                "http_evidence.time.time_ns", return_value=now
            ), patch("http_evidence.time.sleep") as wait:
                resumed = Evidence(name)
                result = resumed.request_json(url)
                wait.assert_called_once_with(50.0)
                self.assertEqual(1, resumed.network_requests)
            self.assertEqual(result[0], first["start_ms"])
            self.assertEqual(3, len(json.loads(journal.read_bytes())["attempts"]))
            with patch("http_evidence.open_public", side_effect=AssertionError("network")):
                self.assertEqual(result, Evidence(name, offline=True).request_json(url))

    def test_offline_rejects_damaged_body(self):
        url = "https://data-api.polymarket.com/v2/resolutions?condition=one"
        with tempfile.TemporaryDirectory() as name:
            store = Evidence(name)
            with patch("http_evidence.open_public", return_value=Reply(b'{"data": []}')):
                store.request_json(url)
            (Path(name) / store.last_body).write_bytes(gzip.compress(b'{"data":[]}', mtime=0))
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                Evidence(name, offline=True).request_json(url)


class HistoricalChecksTests(unittest.TestCase):
    def test_two_feeds_preserve_decimal_distinction(self):
        msg = {"timestamp_ms": 10, "market": "12", "tx_hash": "0xaa", "side": "BUY",
               "price": 50_000, "size": 99_000_000}
        row = {"timestamp": 1, "id": "12", "transaction_hash": "0xaa", "side": "BUY",
               "price": "0.0499999999", "size": "99.0", "data_api_body": "raw/page"}
        report = compare_trades([(4, msg)], [row])
        self.assertEqual(1, report["unique_hash_joins"])
        self.assertEqual(1, report["equal_fields"]["size_shares"])
        diff, = report["differences"]
        self.assertEqual({"price_pusd": {"stream": "0.05", "settlement": "0.0499999999"}}, diff["different_fields"])
        self.assertEqual("raw/page", diff["data_api_body"])
        ambiguous = compare_trades([(4, msg)], [row, row])
        self.assertEqual(0, ambiguous["unique_hash_joins"])
        self.assertEqual(2, len(ambiguous["differences"][0]["settlement_candidates"]))

    def test_chart_requires_a_stable_book_across_the_whole_chart_second(self):
        book = {"book_ms": 10, "hash": "a", "bid": 100, "ask": 102}
        polls = [{"read_ms": 980, "start_ms": 930, "books": {"m": book}},
                 {"read_ms": 2660, "start_ms": 2600, "books": {"m": book}}]
        chart = {"m": [(0, 99), (1, 101), (2, 102)]}
        self.assertEqual({"bracketed": 1, "equal": 1, "differences": []},
                         compare_prices(polls, chart, {"m": "raw/chart"}))
        polls[1]["books"]["m"] = {**book, "hash": "b"}
        self.assertEqual(0, compare_prices(polls, chart, {"m": "raw/chart"})["bracketed"])

    def test_chart_excludes_appended_current_price(self):
        raw = b'{"history":{"123":[{"t":105,"p":0.01},{"t":200,"p":0.82}]}}'
        with tempfile.TemporaryDirectory() as name:
            store = Evidence(name)
            selected = [{"yes_token": "123", "id": "m"}]
            with patch("http_evidence.open_public", return_value=Reply(raw)):
                result = get_charts(store, selected, 100_000, 180_000)
            charts, _, outside = result
            self.assertEqual(({"m": [(105, 10_000)]}, 1), (charts, outside))
            self.assertEqual(result, get_charts(Evidence(name, offline=True), selected, 100_000, 180_000))

    def test_trade_pages_stop_before_start_and_keep_only_yes(self):
        # The fixed published start is November 30, 11:32:46.143 UTC.
        start = 1_796_038_366
        markets = {"m": {"id": "m", "condition_id": "condition", "yes_token": "123"}}
        row = {"condition_id": "condition", "token_id": "123", "outcome": "Yes", "price": "0.10",
               "size": "2", "side": "BUY", "transaction_hash": "tx"}
        def page(rows, next_cursor):
            return Reply(json.dumps({"data": rows, "pagination": {"next_cursor": next_cursor}}).encode())
        with tempfile.TemporaryDirectory() as name:
            pages = [page([{**row, "timestamp": start + 3, "token_id": "no"}], "page2"),
                     page([{**row, "timestamp": start + 1}, {**row, "timestamp": start - 1}], "page3")]
            with patch("http_evidence.open_public", side_effect=pages) as send, patch("historical.time.sleep"):
                live = get_trades(Evidence(name), markets)
                self.assertEqual(2, send.call_count)
                self.assertIn("cursor=page2", send.call_args.args[0].full_url)
            self.assertEqual(1, len(live))
            self.assertEqual(start + 1, live[0]["timestamp"])
            with patch("http_evidence.open_public", side_effect=AssertionError("network")):
                self.assertEqual(live, get_trades(Evidence(name, offline=True), markets))


if __name__ == "__main__":
    unittest.main()
