import gzip
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from evidence import RpcEvidence


class Response(io.BytesIO):
    status = 200
    headers = {"Set-Cookie": "test-only-cookie"}


SUCCESS = b'{\n "id":1, "jsonrpc":"2.0", "result": "0x2a" }\r\n'


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.online = RpcEvidence(self.directory, "https://node.example/public")
        self.offline = RpcEvidence(self.directory, self.online.url, offline=True)
        for name in ("sleep", "open_request"):
            mock = patch("evidence." + ("time.sleep" if name == "sleep" else name))
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def exchanges(self):
        return sorted(self.directory.rglob("request.json"))

    def test_keeps_original_success_and_429_bytes_then_replays_every_attempt(self):
        method, params = "eth_getBlockByNumber", ["0x2a", False]
        refused = HTTPError(self.online.url, 429, "slow down", {"Retry-After": "90"},
                            io.BytesIO(b" throttled\r\n"))
        self.open_request.side_effect = [refused, Response(SUCCESS)]
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.online.call(method, params), "0x2a")
        self.assertEqual(self.online.network_requests, 2)
        self.sleep.assert_any_call(90)
        path, = self.exchanges()
        record = json.loads(path.read_text())
        self.assertEqual(record["provider"], "node.example")
        request = json.loads(self.open_request.call_args.args[0].data)
        self.assertEqual(record["request"], request)
        self.assertEqual((request["method"], request["params"]), (method, params))
        self.assertNotIn("test-only-cookie", path.read_text())
        self.assertTrue(record["complete"])
        for number, (body, status, delay) in enumerate(
            [(b" throttled\r\n", 429, "90"), (SUCCESS, 200, None)], 1
        ):
            attempt = record["attempts"][number - 1]
            self.assertEqual(attempt["number"], number)
            self.assertEqual((attempt["http_status"], attempt["retry_after"]), (status, delay))
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
            self.assertEqual(gzip.decompress((path.parent / attempt["body"]).read_bytes()), body)
        self.open_request.reset_mock()
        self.assertEqual(self.offline.call(method, params), "0x2a")
        self.open_request.assert_not_called()
        # Offline also examines the first, unsuccessful attempt.
        record["attempts"][0]["http_status"] = 403
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "HTTP 403"):
            self.offline.call(method, params)
        self.open_request.assert_not_called()

    def test_timeout_http_408_and_rpc_rate_limit_survive_resume(self):
        limited = b'{"jsonrpc":"2.0","id":1,"error":{"code":-32005,"message":"busy"}}'
        timeout = HTTPError(self.online.url, 408, "request timeout", {}, io.BytesIO(b"timeout"))
        self.open_request.side_effect = [TimeoutError(), timeout, Response(limited), Response(SUCCESS)]
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.online.call("eth_chainId", []), "0x2a")
        path, = self.exchanges()
        record = json.loads(path.read_text())
        self.assertEqual([attempt["http_status"] for attempt in record["attempts"]], [None, 408, 200, 200])
        self.assertEqual(record["attempts"][0]["transport_error"], "TimeoutError")
        self.assertIsNone(record["attempts"][0]["body"])
        self.assertEqual(gzip.decompress((path.parent / "2.body.gz").read_bytes()), b"timeout")
        self.assertEqual(gzip.decompress((path.parent / "3.body.gz").read_bytes()), limited)
        self.assertEqual(self.offline.call("eth_chainId", []), "0x2a")
        self.assertEqual(self.online.call("eth_chainId", []), "0x2a")
        self.assertEqual(self.open_request.call_count, 4)

    def test_rejects_bad_batch_before_marking_complete(self):
        def decode(value):
            if value != "0x2a":
                raise ValueError("bad batch")
            return 42

        bad = SUCCESS.replace(b'0x2a', b'0x00')
        self.open_request.side_effect = [Response(bad), Response(SUCCESS)]
        with self.assertRaisesRegex(ValueError, "bad batch"):
            self.online.call("eth_call", [], decode=decode)
        first, = self.exchanges()
        self.assertFalse(json.loads(first.read_text())["complete"])
        self.assertEqual(gzip.decompress((first.parent / "1.body.gz").read_bytes()), bad)
        with self.assertRaisesRegex(RuntimeError, "missing complete offline evidence"):
            self.offline.call("eth_call", [], decode=decode)
        self.assertEqual(self.online.call("eth_call", [], decode=decode), 42)
        self.assertEqual(self.offline.call("eth_call", [], decode=decode), 42)
        self.assertEqual(self.open_request.call_count, 2)
        self.assertEqual(len(self.exchanges()), 2)

    def test_rejects_changed_raw_response_on_replay_and_repairs_online(self):
        self.open_request.side_effect = [Response(SUCCESS), Response(SUCCESS)]
        self.online.call("eth_chainId", [])
        path, = self.exchanges()
        bad_id = SUCCESS.replace(b'"id":1', b'"id":9')
        (path.parent / "1.body.gz").write_bytes(gzip.compress(bad_id))
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.offline.call("eth_chainId", [])
        record = json.loads(path.read_text())
        record["attempts"][0]["sha256"] = hashlib.sha256(bad_id).hexdigest()
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "response ID"):
            self.offline.call("eth_chainId", [])
        self.assertEqual(self.online.call("eth_chainId", []), "0x2a")
        self.assertEqual(self.offline.call("eth_chainId", []), "0x2a")
        self.assertEqual(self.open_request.call_count, 2)

    def test_finalized_bound_and_endpoint_do_not_leak_across_requests(self):
        params = ["finalized", False]
        self.open_request.return_value = Response(SUCCESS)
        self.online.call("eth_getBlockByNumber", params, scope="first-window")
        for endpoint, scope, requested in (
            (self.online.url, "later-window", params),
            ("https://node.example/other", "first-window", params),
            ("https://second.example", "first-window", params),
            (self.online.url, "first-window", ["0x2a", False]),
        ):
            with self.subTest(endpoint=endpoint, scope=scope, requested=requested):
                client = RpcEvidence(self.directory, endpoint, offline=True)
                with self.assertRaisesRegex(RuntimeError, "missing complete offline evidence"):
                    client.call("eth_getBlockByNumber", requested, scope=scope)
        self.assertEqual(self.open_request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
