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

from evidence import EvidenceRpc


URL = "https://rpc.example.org"
METHOD = "eth_getBlockByNumber"
PARAMS = ["0x17", False]


class Response(io.BytesIO):
    status = 200
    headers = {}


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.rpc = EvidenceRpc(URL, self.directory)

    def offline(self, url=URL):
        return EvidenceRpc(url, self.directory, offline=True)

    def test_retry_raw_bodies_and_separate_header_confirmations(self):
        error_body = b"try later\n"
        error = urllib.error.HTTPError(
            URL, 429, "slow down", {"Retry-After": "7", "Set-Cookie": "omit-test-header"},
            io.BytesIO(error_body),
        )
        first = b' { "jsonrpc":"2.0", "id":1, "result":{"hash":"one"} }\n'
        second = b'{"jsonrpc":"2.0","id":1,"result":{"hash":"two"}}\r\n'
        with patch("evidence.open_request", side_effect=[error, Response(first), Response(second)]), \
                patch("time.sleep") as sleep:
            self.assertEqual(self.rpc.call(METHOD, PARAMS), {"hash": "one"})
            self.assertEqual(self.rpc.call(METHOD, PARAMS), {"hash": "two"})
            sleep.assert_called_once_with(7)
        self.assertEqual(self.rpc.network_requests, 3)
        paths = sorted(self.directory.rglob("request.json.gz"))
        self.assertEqual(len(paths), 2)
        expected_bodies = [[error_body, first], [second]]
        for occurrence, (path, bodies) in enumerate(zip(paths, expected_bodies), 1):
            raw_record = gzip.decompress(path.read_bytes())
            self.assertNotIn(b"omit-test-header", raw_record)
            record = json.loads(raw_record)
            self.assertEqual(record["provider"], "rpc.example.org")
            self.assertEqual(record["request"], {"jsonrpc": "2.0", "id": 1, "method": METHOD, "params": PARAMS})
            self.assertEqual(record["occurrence"], occurrence)
            self.assertTrue(record["complete"])
            self.assertEqual(len(record["attempts"]), len(bodies))
            for number, (attempt, body) in enumerate(zip(record["attempts"], bodies), 1):
                self.assertEqual(attempt["number"], number)
                self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
                self.assertEqual(attempt["http_status"], 429 if body == error_body else 200)
                self.assertEqual(attempt["retry_after"], "7" if body == error_body else None)
                self.assertEqual(gzip.decompress(path.with_name(f"{number}.body.gz").read_bytes()), body)
                self.assertEqual(attempt["sha256"], hashlib.sha256(body).hexdigest())

        with patch("evidence.open_request", side_effect=AssertionError("unexpected network")), \
                patch("time.sleep", side_effect=AssertionError("unexpected backoff")):
            offline = self.offline()
            self.assertEqual(offline.call(METHOD, PARAMS), {"hash": "one"})
            self.assertEqual(offline.call(METHOD, PARAMS), {"hash": "two"})
            self.assertEqual(offline.network_requests, 0)
            with self.assertRaisesRegex(ValueError, "Missing complete offline evidence"):
                offline.call(METHOD, PARAMS)

    def test_resume_reuses_finished_calls_and_preserves_the_failed_reply(self):
        raw = b'{"jsonrpc":"2.0","id":1,"result":42}'
        bad = b'{"jsonrpc":"2.0","id":false,"result":321}'
        with patch("evidence.open_request", side_effect=[Response(raw), Response(bad)]):
            self.assertEqual(self.rpc.call(METHOD, PARAMS), 42)
            with self.assertRaisesRegex(RuntimeError, "response ID"):
                self.rpc.call("eth_call", [])
        resumed = EvidenceRpc(URL, self.directory)
        with patch("evidence.open_request", return_value=Response(raw)) as fetch:
            self.assertEqual(resumed.call(METHOD, PARAMS), 42)
            self.assertEqual(resumed.call("eth_call", []), 42)
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual(resumed.network_requests, 1)
        self.assertEqual(len(list(self.directory.rglob("request.json.gz"))), 3)
        bodies = [gzip.decompress(path.read_bytes()) for path in self.directory.rglob("*.body.gz")]
        self.assertCountEqual(bodies, [raw, bad, raw])
        with patch("evidence.open_request", side_effect=AssertionError("unexpected network")):
            offline = self.offline()
            self.assertEqual(offline.call(METHOD, PARAMS), 42)
            self.assertEqual(offline.call("eth_call", []), 42)
            for other in (self.offline("https://other.example.org"), self.offline(URL + "/archive")):
                with self.assertRaisesRegex(ValueError, "Missing complete offline evidence"):
                    other.call(METHOD, PARAMS)
            with self.assertRaisesRegex(ValueError, "Missing complete offline evidence"):
                self.offline().call(METHOD, ["0x18", False])

    def test_repair_requires_a_confirmation_after_the_recovered_batch(self):
        raw = b'{"jsonrpc":"2.0","id":1,"result":42}'
        with patch("evidence.open_request", side_effect=lambda _: Response(raw)):
            self.rpc.call(METHOD, PARAMS)
            self.rpc.call(METHOD, PARAMS, confirm_after_reads=True)
            # Simulate an interruption after a missing batch was restored.
            repair = EvidenceRpc(URL, self.directory)
            repair.call(METHOD, PARAMS)
            repair.call("eth_call", [])
        with patch("evidence.open_request", side_effect=AssertionError("unexpected network")):
            offline = self.offline()
            offline.call(METHOD, PARAMS)
            offline.call("eth_call", [])
            with self.assertRaisesRegex(ValueError, "Missing complete offline evidence"):
                offline.call(METHOD, PARAMS, confirm_after_reads=True)
        with patch("evidence.open_request", return_value=Response(raw)) as fetch:
            resumed = EvidenceRpc(URL, self.directory)
            resumed.call(METHOD, PARAMS)
            resumed.call("eth_call", [])
            resumed.call(METHOD, PARAMS, confirm_after_reads=True)
            fetch.assert_called_once()
        with patch("evidence.open_request", side_effect=AssertionError("unexpected network")):
            offline = self.offline()
            offline.call(METHOD, PARAMS)
            offline.call("eth_call", [])
            self.assertEqual(offline.call(METHOD, PARAMS, confirm_after_reads=True), 42)

    def test_offline_checks_request_identity_body_digest_and_response_id(self):
        with patch("evidence.open_request", return_value=Response(b'{"jsonrpc":"2.0","id":1,"result":42}')):
            self.rpc.call(METHOD, PARAMS)
        path, = self.directory.rglob("request.json.gz")
        record = json.loads(gzip.decompress(path.read_bytes()))
        record["request"]["params"] = []
        path.write_bytes(gzip.compress(json.dumps(record).encode()))
        with patch("evidence.open_request", side_effect=AssertionError("unexpected network")):
            with self.assertRaisesRegex(ValueError, "request differs"):
                self.offline().call(METHOD, PARAMS)
            record["request"]["params"] = PARAMS
            path.write_bytes(gzip.compress(json.dumps(record).encode()))
            corrupt = b'{"jsonrpc":"2.0","id":2,"result":42}'
            path.with_name("1.body.gz").write_bytes(gzip.compress(corrupt))
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                self.offline().call(METHOD, PARAMS)
            record["attempts"][0]["sha256"] = hashlib.sha256(corrupt).hexdigest()
            path.write_bytes(gzip.compress(json.dumps(record).encode()))
            with self.assertRaisesRegex(RuntimeError, "response ID"):
                self.offline().call(METHOD, PARAMS)


if __name__ == "__main__":
    unittest.main()
