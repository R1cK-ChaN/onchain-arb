"""Hand-made HTTP responses for capture, resume and disconnected replay."""

import gzip
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from rpc_evidence import RpcEvidence


class Response(io.BytesIO):
    def __init__(self, body):
        super().__init__(body)
        self.status = 200
        self.headers = {"Set-Cookie": "ignored-header"}


class EvidenceTest(unittest.TestCase):
    url = "https://example.invalid"
    method = "eth_getBlockByNumber"
    params = ["0x1", False]
    body = b' { "jsonrpc": "2.0", "id":1, "result": {"number":"0x1"} }\n'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def client(self, *, offline=False):
        return RpcEvidence(self.url, self.directory, offline=offline)

    def test_retry_and_offline_check_every_body(self):
        limited_body = b"too many requests\n"
        limited = HTTPError(self.url, 429, "busy", {"Retry-After": "12"}, io.BytesIO(limited_body))
        transport = self.client()
        with (
            patch("rpc_evidence.open_request", side_effect=[limited, Response(self.body)]) as send,
            patch("rpc_evidence.time.sleep") as sleep,
        ):
            result = transport.call(self.method, self.params)
        sleep.assert_called_once_with(12)
        self.assertEqual(transport.network_requests, 2)
        path, = self.directory.rglob("request.json.gz")
        record = json.loads(gzip.decompress(path.read_bytes()))
        self.assertEqual(record["request"], json.loads(send.call_args.args[0].data))
        self.assertEqual(record["provider"], "example.invalid")
        self.assertEqual(record["request"]["params"], self.params)
        self.assertTrue(record["complete"])
        self.assertNotIn("ignored-header", str(record))
        for number, (attempt, raw, status, retry) in enumerate(
            zip(record["attempts"], [limited_body, self.body], [429, 200], ["12", None]), 1
        ):
            self.assertEqual(attempt["number"], number)
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
            self.assertEqual(attempt["http_status"], status)
            self.assertEqual(attempt["retry_after"], retry)
            self.assertEqual(attempt["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(gzip.decompress((path.parent / f"{number}.body.gz").read_bytes()), raw)
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            for offline in (False, True):
                replay = self.client(offline=offline)
                self.assertEqual(replay.call(self.method, self.params), result)
                self.assertEqual(replay.network_requests, 0)
            (path.parent / "1.body.gz").write_bytes(gzip.compress(b"different bytes"))
            with self.assertRaisesRegex(ValueError, "digest"):
                self.client(offline=True).call(self.method, self.params)

    def test_different_provider_or_request_is_an_offline_miss(self):
        with patch("rpc_evidence.open_request", return_value=Response(self.body)):
            self.client().call(self.method, self.params)
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            for url, params in ((self.url, ["0x2", False]), ("https://other.invalid", self.params)):
                with self.subTest(url=url, params=params), self.assertRaisesRegex(RuntimeError, "offline"):
                    RpcEvidence(url, self.directory, offline=True).call(self.method, params)

    def test_wrong_reply_id_is_kept_but_never_supplies_a_result(self):
        with patch("rpc_evidence.open_request", return_value=Response(self.body.replace(b'"id":1', b'"id":2'))):
            with self.assertRaisesRegex(RuntimeError, "id"):
                self.client().call(self.method, self.params)
        path, = self.directory.rglob("request.json.gz")
        self.assertFalse(json.loads(gzip.decompress(path.read_bytes()))["complete"])
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                self.client(offline=True).call(self.method, self.params)

    def test_offline_rechecks_request_and_reply_id(self):
        with patch("rpc_evidence.open_request", return_value=Response(self.body)):
            self.client().call(self.method, self.params)
        path, = self.directory.rglob("request.json.gz")
        record = json.loads(gzip.decompress(path.read_bytes()))
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            record["request"]["params"] = ["0x2", False]
            path.write_bytes(gzip.compress(json.dumps(record).encode()))
            with self.assertRaisesRegex(ValueError, "request mismatch"):
                self.client(offline=True).call(self.method, self.params)
            record["request"]["params"] = self.params
            record["request"]["id"] = 99
            path.write_bytes(gzip.compress(json.dumps(record).encode()))
            with self.assertRaisesRegex(RuntimeError, "JSON-RPC id 99"):
                self.client(offline=True).call(self.method, self.params)

    def test_null_block_can_be_requested_again(self):
        missing = b'{"id":1,"jsonrpc":"2.0","result":null}'
        with patch("rpc_evidence.open_request", return_value=Response(missing)):
            with self.assertRaisesRegex(RuntimeError, "returned null"):
                self.client().call(self.method, self.params)
        with patch("rpc_evidence.open_request", return_value=Response(self.body)):
            self.assertEqual(self.client().call(self.method, self.params), {"number": "0x1"})

    def test_gzip_on_the_wire_is_kept_verbatim(self):
        wire_bytes = gzip.compress(self.body, mtime=123)
        response = Response(wire_bytes)
        response.headers["Content-Encoding"] = "gzip"
        with patch("rpc_evidence.open_request", return_value=response):
            self.assertEqual(self.client().call(self.method, self.params), {"number": "0x1"})
        path, = self.directory.rglob("1.body.gz")
        self.assertEqual(gzip.decompress(path.read_bytes()), wire_bytes)
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            self.assertEqual(self.client(offline=True).call(self.method, self.params), {"number": "0x1"})

    def test_transport_errors_and_partial_exchanges_are_retained(self):
        with (
            patch("rpc_evidence.open_request", side_effect=URLError("test outage")),
            patch("rpc_evidence.time.sleep"),
        ):
            with self.assertRaises(RuntimeError):
                self.client().call(self.method, self.params)
        path, = self.directory.rglob("request.json.gz")
        record = json.loads(gzip.decompress(path.read_bytes()))
        self.assertFalse(record["complete"])
        self.assertEqual(len(record["attempts"]), 6)
        for attempt in record["attempts"]:
            self.assertIsNone(attempt["http_status"])
            self.assertIsNone(attempt["sha256"])
            self.assertEqual(attempt["transport_error"], "URLError")
        with patch("rpc_evidence.open_request", return_value=Response(self.body)):
            self.client().call(self.method, self.params)
        self.assertEqual(len(list(self.directory.rglob("request.json.gz"))), 2)
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            self.assertEqual(self.client(offline=True).call(self.method, self.params), {"number": "0x1"})

    def test_current_head_is_fetched_afresh_then_replayed_offline(self):
        for number in (1, 2):
            raw = json.dumps({"jsonrpc": "2.0", "id": 1, "result": hex(number)}).encode()
            with patch("rpc_evidence.open_request", return_value=Response(raw)) as send:
                self.assertEqual(self.client().call("eth_blockNumber", []), hex(number))
            send.assert_called_once()
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network")):
            self.assertEqual(self.client(offline=True).call("eth_blockNumber", []), "0x2")


if __name__ == "__main__":
    unittest.main()
