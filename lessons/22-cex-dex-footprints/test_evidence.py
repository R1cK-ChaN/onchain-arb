import gzip
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from evidence import Evidence, MissingEvidence, Unavailable


def response(body, headers=None):
    reply = io.BytesIO(body)
    reply.status = 200
    reply.headers = headers or {}
    return reply


class EvidenceTest(unittest.TestCase):
    url = "https://one.invalid/eth"
    rpc = {"jsonrpc": "2.0", "id": 0, "method": "eth_getBlockReceipts", "params": ["0x10"]}

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.online = Evidence(self.root, False)
        self.offline = Evidence(self.root, True)

    def journal(self):
        path, = self.root.rglob("request.json")
        return path.parent, json.loads(path.read_bytes())

    def test_http_retry_journals_exact_bodies_and_replays_success(self):
        limited = b' {"error": "too many"}\n'
        final = b'[ \r\n {"id":0, "result":[]} ]\r\n'
        error = urllib.error.HTTPError(self.url, 429, "busy", {"Retry-After": "15"}, io.BytesIO(limited))
        with patch("evidence.open_request", side_effect=[error, response(final)]), patch("time.sleep") as wait:
            result = self.online.request_json(self.url, self.rpc)
        wait.assert_called_once_with(15)
        directory, record = self.journal()
        self.assertEqual(directory.parent.name, "one.invalid")
        self.assertEqual(record["request"], {"method": "POST", "provider": "one.invalid", "url": self.url,
                                             "body": self.rpc})
        self.assertEqual(self.online.network_requests, 2)
        for n, (raw, status, retry_after) in enumerate(((limited, 429, "15"), (final, 200, None)), 1):
            entry = record["attempts"][n - 1]
            self.assertEqual((entry["attempt"], entry["http_status"], entry["retry_after"]),
                             (n, status, retry_after))
            self.assertEqual(datetime.fromisoformat(entry["utc"]).utcoffset(), timedelta())
            self.assertEqual(gzip.decompress((directory / f"attempt-{n:03}.body.gz").read_bytes()), raw)
            self.assertEqual(entry["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result, [{"id": 0, "result": []}])
        with patch("evidence.open_request", side_effect=AssertionError):
            self.assertEqual(self.offline.request_json(self.url, self.rpc), result)
            self.assertEqual(self.online.request_json(self.url, self.rpc), result)
        self.assertEqual(self.offline.network_requests, 0)

    def test_retry_after_http_date_and_invalid_header(self):
        for value, delay in (("Thu, 01 Jan 1970 00:02:00 GMT", 120),
                             ("Thu, 01 Jan 1970 00:00:01 GMT", 2), ("invalid", 2)):
            url = self.url + "?n=" + str(delay) + value[:3]
            limited = urllib.error.HTTPError(url, 429, "busy", {"Retry-After": value}, None)
            with self.subTest(value=value), patch("time.time", return_value=0), patch("time.sleep") as wait, \
                 patch("evidence.open_request", side_effect=[limited, response(b"[]")]):
                self.assertEqual(self.online.request_json(url), [])
                wait.assert_called_once_with(delay)

    def test_json_rpc_rate_limit_is_recorded_and_retried(self):
        failed = b'{"id":0,"error":{"code":429,"message":"busy"}}'
        with patch("time.sleep") as wait, patch("evidence.open_request", side_effect=[
                response(failed), response(b'{"id":0, "result":"ok"}')]):
            self.assertEqual(self.online.request_json(self.url, self.rpc), {"id": 0, "result": "ok"})
        wait.assert_called_once_with(2)
        directory, record = self.journal()
        self.assertEqual([entry["http_status"] for entry in record["attempts"]], [200, 200])
        self.assertEqual(gzip.decompress((directory / "attempt-001.body.gz").read_bytes()), failed)

    def test_provider_method_and_query_are_part_of_request_identity(self):
        for url, body in ((self.url, None), (self.url, self.rpc), (self.url + "?slot=1", None),
                          (self.url, dict(self.rpc, params=["0x11"])), ("https://two.invalid/eth", self.rpc)):
            with self.subTest(url=url, body=body), patch("evidence.open_request", return_value=response(b'{}')):
                self.online.request_json(url, body)
        self.assertEqual(len(list(self.root.rglob("request.json"))), 5)
        with patch("evidence.open_request", side_effect=AssertionError), self.assertRaises(MissingEvidence):
            self.offline.request_json(self.url + "?slot=2")

    def test_offline_replays_recorded_failure_and_online_resume_can_recover(self):
        failed = b'{"error": "unavailable"}'
        error = urllib.error.HTTPError(self.url, 404, "not found", {}, io.BytesIO(failed))
        with patch("evidence.open_request", side_effect=error), self.assertRaisesRegex(Unavailable, "HTTP 404"):
            self.online.request_json(self.url)
        with patch("evidence.open_request", side_effect=AssertionError), self.assertRaisesRegex(Unavailable, "HTTP 404"):
            self.offline.request_json(self.url)
        with patch("evidence.open_request", return_value=response(b'{"data": 3}')):
            value = Evidence(self.root, False).request_json(self.url)
        directory, record = self.journal()
        self.assertEqual([entry["http_status"] for entry in record["attempts"]], [404, 200])
        self.assertEqual(gzip.decompress((directory / "attempt-001.body.gz").read_bytes()), failed)
        with patch("evidence.open_request", side_effect=AssertionError):
            self.assertEqual(self.offline.request_json(self.url), value)

    def test_failure_without_http_response_has_no_invented_status_or_body(self):
        with patch("evidence.open_request", side_effect=TimeoutError("timed out")), patch("time.sleep"), \
             self.assertRaisesRegex(Unavailable, "timed out"):
            self.online.request_json(self.url)
        directory, record = self.journal()
        self.assertEqual(len(record["attempts"]), 5)
        self.assertEqual(list(directory.glob("*.gz")), [])
        for attempt in record["attempts"]:
            self.assertIsNone(attempt["http_status"])
            self.assertIsNone(attempt["sha256"])
        with patch("evidence.open_request", side_effect=AssertionError), self.assertRaisesRegex(Unavailable, "timed out"):
            self.offline.request_json(self.url)

    def test_corrupt_or_missing_body_is_never_used_as_provider_failure(self):
        with patch("evidence.open_request", return_value=response(b'{"slot":1}')):
            self.online.request_json(self.url)
        directory, _ = self.journal()
        path = directory / "attempt-001.body.gz"
        path.write_bytes(gzip.compress(b'{"slot":2}'))
        with self.assertRaisesRegex(MissingEvidence, "digest mismatch"):
            self.offline.request_json(self.url)
        path.unlink()
        with self.assertRaisesRegex(MissingEvidence, "unreadable"):
            self.offline.request_json(self.url)

    def test_interrupted_request_is_incomplete_offline_and_resumes_online(self):
        with patch("evidence.open_request", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.online.request_json(self.url)
        with patch("evidence.open_request", side_effect=AssertionError), self.assertRaises(MissingEvidence):
            self.offline.request_json(self.url)
        with patch("evidence.open_request", return_value=response(b'{"slot": 42}')):
            self.assertEqual(Evidence(self.root, False).request_json(self.url), {"slot": 42})
        _, record = self.journal()
        self.assertEqual([a["complete"] for a in record["attempts"]], [False, True])
        self.assertEqual(self.offline.request_json(self.url), {"slot": 42})

    def test_http_content_encoding_keeps_wire_bytes(self):
        encoded = gzip.compress(b'{"slot": 12}\r\n')
        with patch("evidence.open_request", return_value=response(encoded, {"Content-Encoding": "gzip"})):
            self.assertEqual(self.online.request_json(self.url), {"slot": 12})
        directory, _ = self.journal()
        self.assertEqual(gzip.decompress((directory / "attempt-001.body.gz").read_bytes()), encoded)
        with patch("evidence.open_request", side_effect=AssertionError):
            self.assertEqual(self.offline.request_json(self.url), {"slot": 12})
