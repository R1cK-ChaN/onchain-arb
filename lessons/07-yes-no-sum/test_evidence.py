"""The transport records and checks exact bytes, including failed attempts."""

import gzip
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from evidence import Evidence, MissingEvidence, Unavailable, retry_delay


LISTING = "https://gamma-api.polymarket.com/markets?limit=1&offset=0"
BOOKS = "https://clob.polymarket.com/books"
TOKENS = [{"token_id": "12"}]


class Response(io.BytesIO):
    status = 200

    def __init__(self, raw, headers=None):
        super().__init__(raw)
        self.headers = headers or {}


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_raw_bytes_retries_and_offline_replay(self):
        error = HTTPError(BOOKS, 429, "Too Many Requests", {"Retry-After": "8"}, io.BytesIO(b"busy\n"))
        raw = b'[ { "rate" : 0.123456789012345678 } ]\n'
        store = Evidence(self.root)
        with patch("evidence.open_request", side_effect=[error, Response(raw)]) as send:
            with patch("evidence.time.sleep") as sleep:
                data = store.request_json("books-1", BOOKS, TOKENS)
        sleep.assert_called_once_with(8)
        self.assertEqual(send.call_count, store.network_requests)
        self.assertEqual(data[0]["rate"], Decimal("0.123456789012345678"))
        path = self.root / "raw/clob.polymarket.com/books-1"
        record = json.loads((path / "request.json").read_bytes())
        self.assertEqual(record["request"]["method"], "POST")
        self.assertEqual(record["request"]["body"], TOKENS)
        self.assertEqual([a["http_status"] for a in record["attempts"]], [429, 200])
        self.assertEqual([a["retry_after"] for a in record["attempts"]], ["8", None])
        self.assertEqual(gzip.decompress((path / "attempt-001.body.gz").read_bytes()), b"busy\n")
        self.assertEqual(gzip.decompress((path / "attempt-002.body.gz").read_bytes()), raw)
        offline = Evidence(self.root, offline=True)
        with patch("evidence.open_request", side_effect=AssertionError("network access")):
            self.assertEqual(offline.request_json("books-1", BOOKS, TOKENS), data)
            self.assertEqual(offline.last_started_utc, store.last_started_utc)
            self.assertEqual(offline.last_ended_utc, store.last_ended_utc)
            self.assertEqual(offline.network_requests, 0)
            with self.assertRaises(MissingEvidence):
                offline.request_json("books-1", BOOKS, [{"token_id": "24"}])
            with self.assertRaises(MissingEvidence):
                offline.request_json("books-2", BOOKS, TOKENS)
            with self.assertRaises(MissingEvidence):
                store.request_json("books-2", BOOKS, TOKENS, cached_only=True)
            (path / "attempt-001.body.gz").write_bytes(gzip.compress(b"altered retry body"))
            with self.assertRaises(MissingEvidence):
                offline.request_json("books-1", BOOKS, TOKENS)

    def test_transport_error_and_provider_encoding(self):
        raw = gzip.compress(b'[{"id":"1"}]')
        store = Evidence(self.root)
        responses = [TimeoutError(), Response(raw, {"Content-Encoding": "gzip", "Set-Cookie": "test-only"})]
        with patch("evidence.open_request", side_effect=responses), patch("evidence.time.sleep"):
            self.assertEqual(store.request_json("listing-0", LISTING), [{"id": "1"}])
        path = self.root / "raw/gamma-api.polymarket.com/listing-0"
        metadata = (path / "request.json").read_text()
        self.assertNotIn("test-only", metadata)
        record = json.loads(metadata)
        self.assertIsNone(record["attempts"][0]["http_status"])
        self.assertIsNone(record["attempts"][0]["sha256"])
        self.assertEqual(record["attempts"][0]["transport_error"], "TimeoutError")
        self.assertEqual(gzip.decompress((path / "attempt-002.body.gz").read_bytes()), raw)
        with patch("evidence.open_request", side_effect=AssertionError("duplicate network access")):
            resumed = Evidence(self.root)
            self.assertEqual(resumed.request_json("listing-0", LISTING), [{"id": "1"}])
            self.assertEqual(resumed.network_requests, 0)

    def test_replay_applies_same_json_checks_to_unsuccessful_response(self):
        with patch("evidence.open_request", return_value=Response(b"invalid")):
            with self.assertRaises(Unavailable):
                Evidence(self.root).request_json("listing-0", LISTING)
        with patch("evidence.open_request", side_effect=AssertionError("network access")):
            with self.assertRaises(Unavailable):
                Evidence(self.root, True).request_json("listing-0", LISTING)

    def test_retry_after_http_date(self):
        with patch("evidence.time.time", return_value=10):
            self.assertEqual(retry_delay("Thu, 01 Jan 1970 00:00:45 GMT", 1), 35)

    def test_resume_honors_unexpired_retry_after(self):
        busy = [HTTPError(BOOKS, 429, "busy", {"Retry-After": "45"}, io.BytesIO(b"busy"))
                for _ in range(4)]
        with patch("evidence.open_request", side_effect=busy), patch("evidence.time.sleep"):
            with self.assertRaises(Unavailable):
                Evidence(self.root).request_json("books-1", BOOKS, TOKENS)
        with patch("evidence.open_request", return_value=Response(b"[]")):
            with patch("evidence.time.sleep") as sleep:
                self.assertEqual(Evidence(self.root).request_json("books-1", BOOKS, TOKENS), [])
        sleep.assert_called_once()
        self.assertGreater(sleep.call_args.args[0], 0)
        self.assertLessEqual(sleep.call_args.args[0], 45)
