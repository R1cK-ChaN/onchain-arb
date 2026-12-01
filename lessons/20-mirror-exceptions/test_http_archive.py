"""Small HTTP recordings with exact bytes, retries and no network on replay."""

import gzip
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import Mock, patch

import http_archive


URL = "https://clob.polymarket.com/books"
BATCH = [{"token_id": "123"}]


def response(raw, status=200, headers=None):
    stream = io.BytesIO(raw)
    stream.status = status
    stream.headers = headers or {}
    return stream


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.archive = http_archive.Archive(self.directory)
        self.request = self.directory / http_archive.CLOB / "scan-1" / "request.json"

    def run_fetch(self, archive, key="scan-1", body=BATCH):
        clock = iter(range(10, 60))
        return archive.fetch(URL, body, lambda: next(clock), key=key)

    def offline(self):
        archive = http_archive.Archive(self.directory, offline=True)
        with patch.object(http_archive, "open_request", side_effect=AssertionError("network")):
            value = self.run_fetch(archive)
            archive.finish()
        self.assertEqual(archive.network_requests, 0)
        return value

    def test_rate_limit_then_gzipped_json_is_saved_and_replayed(self):
        raw = gzip.compress(b'[  {"asset_id": "123"} ]\n', mtime=0)
        limited = urllib.error.HTTPError(URL, 429, "slow", {"Retry-After": "7"},
                                         io.BytesIO(b"slow down\n"))
        good = response(raw, headers={"Content-Encoding": "gzip", "Set-Cookie": "omit",
                                      "Date": "Mon, 30 Nov 2026 12:00:00 GMT"})
        with (patch.object(http_archive, "open_request", side_effect=[limited, good]) as send,
              patch.object(http_archive.time, "sleep") as pause):
            observed = self.run_fetch(self.archive)
            self.archive.finish()
        self.assertEqual(json.loads(send.call_args.args[0].data), BATCH)
        pause.assert_called_once_with(7)
        self.assertEqual(self.archive.network_requests, 2)
        self.assertEqual(observed[0], [{"asset_id": "123"}])
        self.assertEqual((observed[1]["start_ns"], observed[1]["end_ns"]), (12, 13))
        self.assertEqual(observed[1]["retry_errors"], ["HTTP 429"])
        text = self.request.read_text()
        self.assertNotIn("Set-Cookie", text)
        record = json.loads(text)
        self.assertEqual(record["request"], {"provider": http_archive.CLOB, "method": "POST",
                                             "url": URL, "body": BATCH})
        for attempt, status, retry, body in zip(record["attempts"], [429, 200], ["7", None],
                                               [b"slow down\n", raw], strict=True):
            self.assertEqual((attempt["http_status"], attempt["retry_after"]), (status, retry))
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
            path = http_archive.body_path(self.request.parent, attempt["attempt"])
            self.assertEqual(gzip.decompress(path.read_bytes()), body)
        self.assertEqual(self.offline(), observed)

        # Even a retry's discarded error response is checked on offline replay.
        http_archive.body_path(self.request.parent, 1).write_bytes(gzip.compress(b"bad copy"))
        with self.assertRaisesRegex(ValueError, "digest differs"):
            self.offline()

    def test_transport_failure_and_partial_body(self):
        partial = response(b"")
        partial.read = Mock(side_effect=IncompleteRead(b"[0", 2))
        with (patch.object(http_archive, "open_request",
                           side_effect=[TimeoutError(), partial, response(b"{}", status=403)]),
              patch.object(http_archive.time, "sleep") as pause):
            observed = self.run_fetch(self.archive)
        self.assertEqual(observed[1]["error"], "HTTP 403")
        self.assertEqual(observed[1]["retry_errors"], ["TimeoutError", "incomplete HTTP body"])
        self.assertEqual([call.args[0] for call in pause.call_args_list], [1, 2])
        first, second, _ = json.loads(self.request.read_bytes())["attempts"]
        self.assertIsNone(first["http_status"])
        self.assertIsNone(first["sha256"])
        self.assertFalse(http_archive.body_path(self.request.parent, 1).exists())
        self.assertEqual(second["http_status"], 200)
        self.assertEqual(gzip.decompress(http_archive.body_path(self.request.parent, 2).read_bytes()),
                         b"[0")
        self.assertEqual(self.offline(), observed)

    def test_distinct_observations_and_incomplete_or_wrong_replay(self):
        with patch.object(http_archive, "open_request", side_effect=[response(b"1"), response(b"2")]):
            self.assertEqual(self.run_fetch(self.archive)[0], 1)
            self.assertEqual(self.run_fetch(self.archive, key="scan-2")[0], 2)
        with self.assertRaisesRegex(ValueError, "duplicate request"):
            self.run_fetch(self.archive)
        self.archive.finish()
        offline = http_archive.Archive(self.directory, True)
        with patch.object(http_archive, "open_request", side_effect=AssertionError("network")):
            self.assertEqual(self.run_fetch(offline)[0], 1)
            with self.assertRaisesRegex(ValueError, "requests differ"):
                offline.finish()
            with self.assertRaisesRegex(ValueError, "identity differs"):
                self.run_fetch(offline, key="scan-2", body=[{"token_id": "321"}])
            with self.assertRaisesRegex(ValueError, "missing request"):
                self.run_fetch(offline, key="scan-3")

    def test_completed_request_resumes_and_missing_body_is_fatal(self):
        with patch.object(http_archive, "open_request", return_value=response(b"1")):
            self.run_fetch(self.archive)
        resume = http_archive.Archive(self.directory)
        with patch.object(http_archive, "open_request", side_effect=AssertionError("network")):
            self.assertEqual(self.run_fetch(resume)[0], 1)
        self.assertEqual(resume.network_requests, 0)
        http_archive.body_path(self.request.parent, 1).unlink()
        with self.assertRaisesRegex(ValueError, "unreadable raw body"):
            self.offline()

    def test_limits_archive_to_public_read_routes(self):
        gamma = "https://gamma-api.polymarket.com/markets?limit=1"
        for url, body in ((gamma + "&api_key=omit", None),
                          (gamma.replace("https://", "https://user:pass@"), None),
                          (gamma.replace("https://", "http://"), None),
                          (URL, [{"token_id": "123", "signature": "omit"}]),
                          (URL.replace("/books", "/order"), {})):
            with self.subTest(url=url), self.assertRaises(ValueError):
                http_archive.request_identity(url, body)
        for key in ("..", "a/b", ".hidden", "../scan"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_fetch(self.archive, key=key)
        self.assertEqual(list(self.directory.iterdir()), [])
        self.assertEqual(http_archive.request_identity(gamma, None)["method"], "GET")


if __name__ == "__main__":
    unittest.main()
