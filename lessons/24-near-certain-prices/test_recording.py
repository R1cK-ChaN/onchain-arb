import gzip
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from recording import GAMMA, POLYGON, Recording


class RecordingTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sleep = self.enterContext(patch("recording.time.sleep"))
        self.enterContext(patch("sys.stderr"))

    def test_exact_entity_request_and_attempts_survive_retry_and_replay(self):
        # Deliberately vary whitespace and gzip header bytes. Neither JSON
        # serialization nor recompression would reproduce the entity.
        raw = gzip.compress(b' { "markets" : [] }\r\n', mtime=75)
        busy = b"too many reads\n"
        limited = HTTPError(GAMMA, 429, "busy", {"Retry-After": "9"}, BytesIO(busy))
        accepted = BytesIO(raw)
        accepted.status = 200
        accepted.headers = {"Content-Encoding": "gzip", "Retry-After": "3", "Set-Cookie": "synthetic"}
        query = {"end_date_min": "2026-11-24T16:00:00Z", "ascending": "true"}
        online = Recording(self.directory, False)
        with patch("recording.urlopen", side_effect=[limited, accepted]) as fetch:
            self.assertEqual(online.read(GAMMA, query=query), {"markets": []})
            url = fetch.call_args.args[0].full_url
        self.assertEqual(online.network_requests, 2)
        self.sleep.assert_any_call(9)
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        self.assertEqual(record["request"], {
            "url": url, "method": "GET", "provider": "gamma-api.polymarket.com", "body": None,
        })
        self.assertNotIn(b"synthetic", path.read_bytes())
        attempts = record["attempts"]
        self.assertEqual([item["http_status"] for item in attempts], [429, 200])
        self.assertEqual([item["retry_after"] for item in attempts], ["9", "3"])
        for number, (attempt, expected) in enumerate(zip(attempts, (busy, raw), strict=True), 1):
            self.assertEqual(attempt["attempt"], number)
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
            self.assertEqual(attempt["sha256"], hashlib.sha256(expected).hexdigest())
            self.assertEqual(gzip.decompress((path.parent / f"attempt-{number:03}.body.gz").read_bytes()), expected)
        with patch("recording.urlopen", side_effect=AssertionError("unexpected network read")):
            for offline in (False, True):
                source = Recording(self.directory, offline)
                self.assertEqual(source.read(GAMMA, query=query), {"markets": []})
                self.assertEqual(source.read_times, online.read_times)
                self.assertEqual(source.network_requests, 0)
            (path.parent / "attempt-001.body.gz").write_bytes(gzip.compress(b"different"))
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                Recording(self.directory, True).read(GAMMA, query=query)

    def test_request_identity_and_transport_failure(self):
        body = {"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs", "params": [{"fromBlock": "0x1"}]}
        stopped = HTTPError(POLYGON, 403, "forbidden", {}, BytesIO(b"denied"))
        with patch("recording.urlopen", side_effect=[URLError("offline"), stopped]):
            with self.assertRaisesRegex(ValueError, "HTTP 403"):
                Recording(self.directory, False).read(POLYGON, body=body)
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        self.assertEqual(record["request"]["body"], body)
        self.assertEqual(record["request"]["method"], "POST")
        first, second = record["attempts"]
        self.assertIsNone(first["http_status"])
        self.assertIsNone(first["sha256"])
        self.assertEqual(first["transport_error"], "URLError")
        self.assertEqual(second["http_status"], 403)
        with patch("recording.urlopen", side_effect=AssertionError("unexpected network read")):
            with self.assertRaisesRegex(ValueError, "HTTP 403"):
                Recording(self.directory, True).read(POLYGON, body=body)
            record["request"]["body"]["params"] = []
            path.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError, "identity mismatch"):
                Recording(self.directory, True).read(POLYGON, body=body)

    def test_rpc_envelope_and_log_type_checked_live_and_offline(self):
        request = {"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs", "params": [{}]}
        valid = {"jsonrpc": "2.0", "id": 1, "result": []}
        cases = (({"id": 2}, "response ID"), ({"id": True}, "response ID"),
                 ({"jsonrpc": "1.0"}, "version"), ({"result": {}}, "list"))
        for index, (change, message) in enumerate(cases):
            directory = self.directory / str(index)
            response = BytesIO(json.dumps(valid | change).encode())
            response.status = 200
            response.headers = {}
            with self.subTest(change=change), patch("recording.urlopen", side_effect=[response]) as fetch:
                for offline in (False, True):
                    with self.assertRaisesRegex(ValueError, message):
                        Recording(directory, offline).read(POLYGON, body=request)
                fetch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
