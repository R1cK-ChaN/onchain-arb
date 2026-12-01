"""Offline tests for the HTTP evidence used by the lesson."""

import hashlib
import io
import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import evidence


def response(raw):
    reply = io.BytesIO(raw)
    reply.status = 200
    reply.headers = {}
    return reply


def rpc_request(method="eth_getLogs", params=None, request_id=1):
    return {"jsonrpc": "2.0", "id": request_id, "method": method,
            "params": [] if params is None else params}


class TransportTest(unittest.TestCase):
    url = "https://rpc.invalid/archive"

    def setUp(self):
        self.cache = Path(self.enterContext(TemporaryDirectory()))
        self.endpoint = self.enterContext(patch.object(evidence, "open_request"))
        self.sleep = self.enterContext(patch.object(evidence.time, "sleep"))

    def fetch(self, url, rpc=None, **options):
        return evidence.http_json(url, rpc, data_dir=self.cache, **options)

    def record(self, url, rpc=None):
        path, _ = evidence.request_file(url, rpc, self.cache)
        return path.parent, json.loads(path.read_bytes())

    def test_raw_rpc_replay_matches_recorded_id_and_exact_request(self):
        raw = b' { "jsonrpc": "2.0", "result" : [ ], "id": 37 }\r\n'
        self.endpoint.return_value = response(raw)
        params = [{"fromBlock": "0xa", "toBlock": "0xb"}]
        request = rpc_request(params=params, request_id=37)
        expected = self.fetch(self.url, request)
        sent = self.endpoint.call_args.args[0]
        self.assertEqual(json.loads(sent.data), request)
        directory, record = self.record(self.url, request)
        self.assertEqual(record["request"], {
            "url": self.url, "provider_host": "rpc.invalid", "http_method": "POST",
            "method": "eth_getLogs", "params": params,
        })
        attempt, = record["attempts"]
        self.assertEqual((attempt["attempt"], attempt["rpc_id"], attempt["http_status"],
                          attempt["retry_after"]), (1, 37, 200, None))
        self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
        self.assertEqual(attempt["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual((directory / "attempt-001.body").read_bytes(), raw)

        self.endpoint.side_effect = AssertionError("must use saved bytes")
        self.assertEqual(self.fetch(self.url, {**request, "id": 9}, offline=True), expected)
        self.assertEqual(self.fetch(self.url, {**request, "id": 9}), expected)
        self.endpoint.assert_called_once()

        record["attempts"][0]["rpc_id"] = 8
        (directory / "request.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(RuntimeError, "ID"):
            self.fetch(self.url, request, offline=True)

    def test_retries_rpc_429_then_replays_success(self):
        busy = b'{"id":7,"error":{"code":429,"message":"busy"}}'
        success = b'{"id":7,"result":"0x1"}'
        request = rpc_request("eth_chainId", request_id=7)
        self.endpoint.side_effect = [response(busy), response(success)]
        self.assertEqual(self.fetch(self.url, request)["result"], "0x1")
        self.assertEqual(self.fetch(self.url, request, offline=True)["result"], "0x1")
        self.sleep.assert_called_once_with(1)
        directory, record = self.record(self.url, request)
        self.assertEqual([a["http_status"] for a in record["attempts"]], [200, 200])
        self.assertEqual([a["attempt"] for a in record["attempts"]], [1, 2])
        self.assertEqual((directory / "attempt-001.body").read_bytes(), busy)
        self.assertEqual((directory / "attempt-002.body").read_bytes(), success)

    def test_preserves_wrong_id_until_an_online_resume_succeeds(self):
        query = rpc_request(params=[{"fromBlock": "0x7b", "toBlock": "0x7b"}])
        wrong_id = b'{"id":999,"result":[]}'
        self.endpoint.side_effect = [response(wrong_id), response(b'{"id":2,"result":[]}')]
        for offline in (False, True):
            with self.assertRaisesRegex(RuntimeError, "ID"):
                self.fetch(self.url, query, offline=offline)
        good = self.fetch(self.url, {**query, "id": 2})
        self.assertEqual(self.fetch(self.url, query, offline=True), good)
        self.assertEqual(self.endpoint.call_count, 2)
        directory, record = self.record(self.url, query)
        self.assertEqual((directory / "attempt-001.body").read_bytes(), wrong_id)
        self.assertEqual([a["rpc_id"] for a in record["attempts"]], [1, 2])
        self.sleep.assert_not_called()

    def test_other_rpc_errors_fail_without_retry(self):
        raw = b'{"id":1,"error":{"code":-32602,"message":"invalid block 429"}}'
        self.endpoint.return_value = response(raw)
        query = rpc_request("eth_getBlockByNumber", ["0x1ad", False])
        for offline in (False, True):
            with self.assertRaisesRegex(RuntimeError, "invalid block 429"):
                self.fetch(self.url, query, offline=offline)
        self.endpoint.assert_called_once()
        self.sleep.assert_not_called()

    def test_honors_and_saves_retry_after_with_raw_error_and_candles(self):
        self.enterContext(patch.object(evidence.time, "time", return_value=0))
        for index, header in enumerate(("120", "Thu, 01 Jan 1970 00:02:00 GMT")):
            with self.subTest(header=header):
                url = f"https://candles.invalid/klines?symbol=ETHUSDC&startTime={index}"
                self.sleep.reset_mock()
                busy = b"slow down\n"
                raw = b'[ [0, "0", "0", "0", "2", "0", 999] ] \n'
                error = HTTPError(url, 429, "Too Many Requests", {"Retry-After": header},
                                  io.BytesIO(busy))
                self.endpoint.side_effect = [error, response(raw)]
                self.assertEqual(self.fetch(url), json.loads(raw))
                self.assertEqual(self.fetch(url, offline=True), json.loads(raw))
                self.sleep.assert_called_once_with(120)
                directory, record = self.record(url)
                self.assertEqual(record["request"], {
                    "url": url, "provider_host": "candles.invalid", "http_method": "GET",
                    "query": f"symbol=ETHUSDC&startTime={index}",
                })
                self.assertEqual([(a["http_status"], a["retry_after"]) for a in record["attempts"]],
                                 [(429, header), (200, None)])
                self.assertEqual((directory / "attempt-001.body").read_bytes(), busy)
                self.assertEqual((directory / "attempt-002.body").read_bytes(), raw)

    def test_unfinished_request_resumes_in_a_new_run(self):
        url = "https://candles.invalid/klines"
        self.endpoint.side_effect = URLError("synthetic connection failure")
        with self.assertRaisesRegex(RuntimeError, "connection failure"):
            self.fetch(url)
        directory, first_run = self.record(url)
        self.assertEqual(self.endpoint.call_count, 4)
        self.assertTrue(all(a["http_status"] is None for a in first_run["attempts"]))
        self.assertFalse(list(directory.glob("*.body")))
        self.endpoint.side_effect = [response(b"[]")]
        self.assertEqual(self.fetch(url), [])
        self.assertEqual(self.fetch(url, offline=True), [])
        _, second_run = self.record(url)
        self.assertEqual(second_run["attempts"][:4], first_run["attempts"])
        self.assertEqual(second_run["attempts"][-1]["attempt"], 5)
        self.assertEqual((directory / "attempt-005.body").read_bytes(), b"[]")

    def test_separates_hosts_paths_filters_rpc_methods_and_candle_queries(self):
        query = rpc_request(params=[{"fromBlock": "0xa", "topics": [["A", "B"]]}])
        self.endpoint.return_value = response(b'{"id":1,"result":[]}')
        self.fetch(self.url, query)
        reordered = dict(reversed(query["params"][0].items()))
        self.assertEqual(self.fetch(self.url, {**query, "params": [reordered]}), {"id": 1, "result": []})
        for url, rpc in [
            ("https://other.invalid/archive", query), ("https://rpc.invalid/other", query),
            (self.url, {**query, "params": [{"fromBlock": "0xb", "topics": [["A", "B"]]}]}),
            (self.url, {**query, "params": [{"fromBlock": "0xa", "topics": [["C"]]}]}),
            (self.url, {**query, "method": "eth_getBlockByHash"}),
        ]:
            with self.subTest(url=url, rpc=rpc), self.assertRaisesRegex(RuntimeError, "no complete"):
                self.fetch(url, rpc, offline=True)
        self.endpoint.return_value = response(b"[]")
        self.fetch("https://candles.invalid/klines?startTime=100")
        with self.assertRaisesRegex(RuntimeError, "no complete"):
            self.fetch("https://candles.invalid/klines?startTime=101", offline=True)
        self.assertEqual(self.endpoint.call_count, 2)

    def test_rejects_changed_body_or_wrong_request_record(self):
        self.endpoint.return_value = response(b" [ ] \n")
        self.fetch(self.url)
        directory, record = self.record(self.url)
        (directory / "attempt-001.body").write_bytes(b"[]")
        for offline in (False, True):
            with self.assertRaisesRegex(ValueError, "digest"):
                self.fetch(self.url, offline=offline)
        record["request"]["url"] = "https://other.invalid"
        (directory / "request.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "request"):
            self.fetch(self.url, offline=True)
        self.endpoint.assert_called_once()

    def test_offline_ignores_legacy_caches_and_never_opens_a_connection(self):
        for name in ("usdc-weth-sync-swap-0xa-0xb.json", "block-0xa.json", "ETHUSDC-1s-0-1.json"):
            (self.cache / name).write_text("[]")
        with self.assertRaisesRegex(RuntimeError, "no complete"):
            self.fetch(self.url, rpc_request(), offline=True)
        self.endpoint.assert_not_called()
        self.assertEqual(len(list(self.cache.iterdir())), 3)

    def test_refresh_and_disputed_pages_keep_both_replies(self):
        query = rpc_request("eth_blockNumber")
        first, later = b'{"id":1,"result":"0x10"}', b'{"id":2,"result":"0x11"}'
        self.endpoint.side_effect = [response(first), response(later)]
        self.assertEqual(self.fetch(self.url, query)["result"], "0x10")
        evidence.retry_on_resume(self.url, query, data_dir=self.cache)
        self.assertEqual(self.fetch(self.url, query, refresh=True, offline=True)["result"], "0x10")
        self.assertEqual(self.fetch(self.url, {**query, "id": 2})["result"], "0x11")
        directory, record = self.record(self.url, query)
        self.assertEqual([a["attempt"] for a in record["attempts"]], [1, 2])
        self.assertEqual((directory / "attempt-001.body").read_bytes(), first)
        self.assertEqual((directory / "attempt-002.body").read_bytes(), later)
        self.endpoint.side_effect = [response(b'{"id":3,"result":"0x12"}')]
        self.assertEqual(self.fetch(self.url, {**query, "id": 3}, refresh=True)["result"], "0x12")
        self.assertEqual(self.fetch(self.url, query, offline=True)["result"], "0x12")


if __name__ == "__main__":
    unittest.main()
