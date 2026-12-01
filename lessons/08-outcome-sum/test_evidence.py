"""Test exact wire bodies, request binding, retries and network-free replay."""

import gzip
import io
import json
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from evidence import Evidence, Unavailable, retry_delay


def response(raw, status=200, **headers):
    result = io.BytesIO(raw)
    result.status = status
    result.headers = headers
    return result


class EvidenceTest(unittest.TestCase):
    url = "https://clob.polymarket.com/books"
    payload = [{"token_id": "123"}]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "raw" / "clob.polymarket.com" / "poll-01"

    def test_retry_then_replay_checks_both_bodies_and_uses_recorded_time(self):
        wire = gzip.compress(b' [0.123456789012345678] \n')
        busy = HTTPError(self.url, 429, "busy", {"Retry-After": "7"}, io.BytesIO(b"try later"))
        replies = [busy, response(wire, **{"Content-Encoding": "gzip", "Set-Cookie": "discard=1"})]
        live = Evidence(self.root)
        with patch("evidence.open_request", side_effect=replies) as send, patch("evidence.time.sleep") as sleep:
            result = live.json("poll-01", self.url, self.payload)
            self.assertEqual(result, [Decimal("0.123456789012345678")])
            self.assertEqual(send.call_count, 2)
            sleep.assert_called_once_with(7)
        meta = json.loads((self.path / "request.json").read_bytes())
        self.assertEqual(meta["request"], {"url": self.url, "provider": "clob.polymarket.com",
                                         "method": "POST", "body": self.payload})
        first, last = meta["attempts"]
        self.assertEqual((first["attempt"], first["http_status"], first["retry_after"]), (1, 429, "7"))
        self.assertEqual((last["attempt"], last["http_status"], last["retry_after"]), (2, 200, None))
        self.assertNotIn("discard=1", str(meta))
        self.assertLessEqual(datetime.fromisoformat(first["utc"]), datetime.fromisoformat(last["end_utc"]))
        self.assertEqual(gzip.decompress((self.path / "attempt-001.body.gz").read_bytes()), b"try later")
        self.assertEqual(gzip.decompress((self.path / "attempt-002.body.gz").read_bytes()), wire)
        for offline in (True, False):
            replay = Evidence(self.root, offline=offline)
            with patch("evidence.open_request", side_effect=AssertionError("network access")):
                self.assertEqual(replay.json("poll-01", self.url, self.payload), result)
                self.assertEqual(replay.network_requests, 0)
                self.assertEqual(replay.window("poll-01", self.url, self.payload),
                                 (first["utc"], last["end_utc"]))
        (self.path / "attempt-001.body.gz").write_bytes(gzip.compress(b"other"))
        with self.assertRaisesRegex(ValueError, "digest"):
            replay.json("poll-01", self.url, self.payload)

    def test_offline_rejects_missing_changed_and_failed_requests(self):
        replay = Evidence(self.root, offline=True)
        with patch("evidence.open_request", side_effect=AssertionError("network access")):
            with self.assertRaises(FileNotFoundError):
                replay.json("poll-01", self.url, self.payload)
        with patch("evidence.open_request", return_value=response(b"not found", 404)):
            with self.assertRaisesRegex(Unavailable, "404"):
                Evidence(self.root).json("poll-01", self.url, self.payload)
        with patch("evidence.open_request", side_effect=AssertionError("network access")):
            with self.assertRaisesRegex(Unavailable, "404"):
                replay.json("poll-01", self.url, self.payload)
            with self.assertRaisesRegex(ValueError, "identity"):
                replay.json("poll-01", self.url, [{"token_id": "124"}])

    def test_retry_after_http_date(self):
        with patch("evidence.time.time", return_value=0):
            self.assertEqual(retry_delay("Thu, 01 Jan 1970 00:00:12 GMT", 1), 12)
            self.assertEqual(retry_delay("invalid", 2), 4)

    def test_resume_honors_remaining_retry_after(self):
        busy = HTTPError(self.url, 429, "busy", {"Retry-After": "7"}, io.BytesIO(b"try later"))
        with patch("evidence.open_request", side_effect=busy), patch("evidence.time.sleep", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                Evidence(self.root).json("poll-01", self.url, self.payload)
        first = json.loads((self.path / "request.json").read_bytes())["attempts"][0]
        resumed = datetime.fromisoformat(first["end_utc"]).timestamp() + 3
        with patch("evidence.time.time", return_value=resumed), patch("evidence.time.sleep") as sleep:
            with patch("evidence.open_request", return_value=response(b"[]")):
                self.assertEqual(Evidence(self.root).json("poll-01", self.url, self.payload), [])
            sleep.assert_called_once_with(4)


if __name__ == "__main__":
    unittest.main()
