"""Exercise archived HTTP exchanges without contacting an endpoint."""

import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from evidence import Evidence, PUBLIC_RPCS, retry_delay
from snapshot import BLOCK, RPC, snapshot


def response(body):
    reply = BytesIO(body)
    reply.status = 200
    reply.headers = {}
    return reply


class EvidenceTest(unittest.TestCase):
    def test_save_retry_and_replay_original_bytes(self):
        params = [hex(BLOCK), False]
        busy_body = b"  crowded\n"
        busy = HTTPError(RPC, 429, "rate limited", {"Retry-After": "12"}, BytesIO(busy_body))
        success = b'{ "result" : "ok", "jsonrpc" : "2.0", "id": 1 }\r\n'
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            online = Evidence(RPC, data)
            with patch("evidence.build_opener") as build, patch("evidence.time.sleep") as sleep:
                build.return_value.open.side_effect = [busy, response(success)]
                self.assertEqual(online.call("eth_getBlockByNumber", params), "ok")
                sleep.assert_called_once_with(12)
            self.assertEqual(online.network_requests, 2)
            body, = online.raw_paths
            self.assertEqual(body.read_bytes(), success)
            record_path = body.with_name("request.json")
            record = json.loads(record_path.read_bytes())
            self.assertEqual(record["provider"], "eth.drpc.org")
            self.assertEqual(record["request"], {
                "jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByNumber", "params": params,
            })
            for i, (expected, raw, status, retry) in enumerate(
                ((1, busy_body, 429, "12"), (2, success, 200, None))
            ):
                attempt = record["attempts"][i]
                self.assertEqual((attempt["number"], attempt["http_status"], attempt["retry_after"]),
                                 (expected, status, retry))
                self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset().total_seconds(), 0)
                self.assertEqual((record_path.parent / attempt["body"]).read_bytes(), raw)

            with patch("evidence.build_opener", side_effect=AssertionError("offline network")):
                cached = Evidence(RPC, data, offline=True)
                self.assertEqual(cached.call("eth_getBlockByNumber", params), "ok")
                self.assertEqual(cached.raw_paths, online.raw_paths)
                self.assertEqual(cached.network_requests, 0)
                with self.assertRaises(FileNotFoundError):
                    Evidence(PUBLIC_RPCS[1], data, offline=True).call("eth_getBlockByNumber", params)
                with self.assertRaises(FileNotFoundError):
                    cached.call("eth_getBlockByNumber", [hex(BLOCK - 1), False])
                record["request"]["params"][-1] = 0
                record_path.write_text(json.dumps(record))
                with self.assertRaisesRegex(ValueError, "saved request differs"):
                    cached.call("eth_getBlockByNumber", params)
                record["request"]["params"][-1] = False
                record_path.write_text(json.dumps(record))
                corrupted = success.replace(b'"id": 1', b'"id": 2')
                body.write_bytes(corrupted)
                with self.assertRaisesRegex(ValueError, "checksum"):
                    cached.call("eth_getBlockByNumber", params)
                record["attempts"][-1]["sha256"] = hashlib.sha256(corrupted).hexdigest()
                record_path.write_text(json.dumps(record))
                with self.assertRaisesRegex(ValueError, "response ID"):
                    cached.call("eth_getBlockByNumber", params)

    def test_retry_after_http_date(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, delay in (("120", 0, 120), (date, 0, 120), (date, 30, 90),
                                   (date, 125, 2), ("invalid", 0, 2)):
            with self.subTest(header=header, now=now), patch("evidence.time.time", return_value=now):
                self.assertEqual(retry_delay(header, 1), delay)

    def test_invalid_pinned_header_is_saved_and_retryable(self):
        bad = b'{"jsonrpc":"2.0","id":1,"result":{"number":"0x1","hash":"wrong"}}'
        with tempfile.TemporaryDirectory() as directory, patch("evidence.build_opener") as build:
            data = Path(directory)
            build.return_value.open.side_effect = [response(bad), response(bad)]
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "unexpected header"):
                    snapshot(data=data)
            self.assertEqual(build.return_value.open.call_count, 2)
            paths = list(data.rglob("request.json"))
            self.assertEqual(len(paths), 2)
            for path in paths:
                record = json.loads(path.read_bytes())
                self.assertFalse(record["complete"])
                self.assertEqual((path.parent / record["attempts"][0]["body"]).read_bytes(), bad)
            with self.assertRaises(FileNotFoundError):
                snapshot(data=data, offline=True)

    def test_no_unknown_endpoints_or_state_changing_calls(self):
        with tempfile.TemporaryDirectory() as directory:
            for url in (RPC + "/?id=example", "https://example@" + RPC[8:], RPC + "/example"):
                with self.subTest(url=url), self.assertRaisesRegex(ValueError, "account-free"):
                    Evidence(url, directory)
            with self.assertRaisesRegex(ValueError, "unsupported"):
                Evidence(RPC, directory).call("eth_sendTransaction", [])
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
