"""Offline checks for RPC recording, validation, retries and resuming by request."""

import gzip
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

from rpc_evidence import Rpc


def response(body, **headers):
    reply = io.BytesIO(body)
    reply.status = 200
    reply.headers = headers
    return reply


OK = b'  { "id" : 1, "jsonrpc": "2.0", "result" : "0x1" }\n'
BLOCK = ["0x1", False]


@patch("rpc_evidence.time.sleep")
@patch("rpc_evidence.open_request")
class RpcTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.url = "https://archive.example.invalid/archive"
        self.rpc = Rpc(self.url, self.directory)
        self.offline = Rpc(self.url, self.directory, offline=True)

    def test_http_429_waits_for_retry_after(self, open_url, sleep):
        cases = [("120", 120), ("Thu, 01 Jan 1970 00:02:00 GMT", 120), ("1", 2), ("invalid", 2)]
        for index, (header, delay) in enumerate(cases, 1):
            with self.subTest(header=header), patch("rpc_evidence.time.time", return_value=0):
                sleep.reset_mock()
                limited = HTTPError(self.url, 429, "limited", {"Retry-After": header}, io.BytesIO(b"busy"))
                open_url.side_effect = [limited, response(OK)]
                self.assertEqual(self.rpc.call("eth_getBlockByNumber", [hex(index), False]), "0x1")
                sleep.assert_called_once_with(delay)

    def test_exact_bodies_metadata_and_no_network_for_replay_or_resume(self, open_url, sleep):
        busy = b'rate limited\n'
        limited = HTTPError(self.url, 429, "rate limited", {"Retry-After": "3"}, io.BytesIO(busy))
        wire = gzip.compress(OK)
        open_url.side_effect = [limited, response(wire, **{"Content-Encoding": "gzip", "Set-Cookie": "omit"})]
        self.assertEqual(self.rpc.call("eth_getBlockByNumber", BLOCK), "0x1")
        sleep.assert_called_once_with(3)
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        self.assertEqual(record["provider_host"], "archive.example.invalid")
        self.assertEqual(record["endpoint"], self.url)
        posted = json.loads(open_url.call_args.args[0].data)
        self.assertEqual(record["request"], posted)
        self.assertEqual(posted, {"jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByNumber", "params": BLOCK})
        self.assertNotIn("Cookie", path.read_text())
        attempts = record["attempts"]
        self.assertEqual([(a["attempt"], a["http_status"], a["retry_after"]) for a in attempts],
                         [(1, 429, "3"), (2, 200, None)])
        for attempt, original in zip(attempts, (busy, wire)):
            stamp = datetime.fromisoformat(attempt["utc"])
            self.assertEqual(stamp.utcoffset(), timedelta(0))
            self.assertEqual(gzip.decompress((path.parent / attempt["body"]).read_bytes()), original)
            self.assertEqual(attempt["sha256"], hashlib.sha256(original).hexdigest())

        open_url.reset_mock()
        open_url.side_effect = AssertionError("unexpected network access")
        self.assertEqual(self.offline.call("eth_getBlockByNumber", BLOCK), "0x1")
        self.assertEqual(self.rpc.call("eth_getBlockByNumber", BLOCK), "0x1")
        self.assertEqual((self.rpc.network_requests, self.offline.network_requests), (2, 0))
        open_url.assert_not_called()

    def test_checks_saved_identity_and_body(self, open_url, sleep):
        open_url.return_value = response(OK)
        self.rpc.call("eth_getBlockByNumber", BLOCK)
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        open_url.reset_mock()
        for field, wrong in (("provider_host", "other.invalid"), ("endpoint", self.url + "/other"),
                             ("request", {**record["request"], "params": ["0x2", False]})):
            with self.subTest(field=field):
                path.write_text(json.dumps({**record, field: wrong}))
                with self.assertRaisesRegex(ValueError, "identity mismatch"):
                    self.offline.call("eth_getBlockByNumber", BLOCK)
        path.write_text(json.dumps(record))
        raw = OK.replace(b'"id" : 1', b'"id" : 2')
        (path.parent / record["attempts"][0]["body"]).write_bytes(gzip.compress(raw))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.offline.call("eth_getBlockByNumber", BLOCK)
        record["attempts"][0]["sha256"] = hashlib.sha256(raw).hexdigest()
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(RuntimeError, "ID does not match"):
            self.offline.call("eth_getBlockByNumber", BLOCK)
        open_url.assert_not_called()

    def test_rejects_wrong_response_id(self, open_url, sleep):
        open_url.return_value = response(OK.replace(b'"id" : 1', b'"id" : 999'))
        with self.assertRaisesRegex(RuntimeError, "ID does not match"):
            self.rpc.call("eth_chainId", [])
        sleep.assert_not_called()

    def test_rpc_429_retries_same_request(self, open_url, sleep):
        limited = b'{"jsonrpc":"2.0","id":1,"error":{"code":429,"message":"busy"}}'
        open_url.side_effect = [response(limited), response(OK)]
        self.assertEqual(self.rpc.call("eth_chainId", []), "0x1")
        self.assertEqual(open_url.call_args_list[0].args[0].data, open_url.call_args_list[1].args[0].data)
        sleep.assert_called_once_with(2)

    def test_rpc_rate_limit_exhaustion_can_resume(self, open_url, sleep):
        limited = b'{"jsonrpc":"2.0","id":1,"error":{"code":-32000,"message":"Too many requests"}}'
        open_url.side_effect = [response(limited) for _ in range(4)]
        with self.assertRaisesRegex(RuntimeError, "Too many requests"):
            self.rpc.call("eth_chainId", [])
        self.assertEqual(sleep.call_args_list, [call(2), call(4), call(8)])
        with self.assertRaisesRegex(RuntimeError, "Too many requests"):
            self.offline.call("eth_chainId", [])
        self.assertEqual(open_url.call_count, 4)
        open_url.side_effect = [response(OK)]
        self.assertEqual(self.rpc.call("eth_chainId", []), "0x1")
        self.assertEqual(len(list(self.directory.rglob("*.body.gz"))), 5)
        self.assertEqual(self.offline.call("eth_chainId", []), "0x1")

    def test_other_rpc_error_fails_immediately(self, open_url, sleep):
        open_url.return_value = response(b'{"id":1,"jsonrpc":"2.0","error":{"code":-32602,"message":"Invalid params"}}')
        with self.assertRaisesRegex(RuntimeError, "Invalid params"):
            self.rpc.call("eth_chainId", [])
        with self.assertRaisesRegex(RuntimeError, "Invalid params"):
            self.offline.call("eth_chainId", [])
        open_url.assert_called_once()
        sleep.assert_not_called()

    def test_missing_provider_or_request_never_contacts_network_offline(self, open_url, sleep):
        open_url.return_value = response(OK)
        self.rpc.call("eth_getBlockByNumber", BLOCK)
        open_url.reset_mock()
        for rpc, params in ((Rpc("https://other.invalid", self.directory, True), BLOCK),
                            (self.offline, ["0x2", False])):
            with self.assertRaisesRegex(RuntimeError, "missing complete offline"):
                rpc.call("eth_getBlockByNumber", params)
        open_url.assert_not_called()

    def test_preserves_moving_block_replies_and_replays_latest(self, open_url, sleep):
        open_url.side_effect = [response(OK), response(OK.replace(b"0x1", b"0x2"))]
        self.assertEqual(self.rpc.call("eth_blockNumber", []), "0x1")
        self.assertEqual(self.rpc.call("eth_blockNumber", []), "0x2")
        self.assertEqual(self.offline.call("eth_blockNumber", []), "0x2")
        self.assertEqual(len(list(self.directory.rglob("request.json"))), 2)

    def test_pinned_null_is_replayed_and_online_resume_can_recover(self, open_url, sleep):
        missing = OK.replace(b'"0x1"', b'null')
        open_url.side_effect = [response(missing), response(OK)]
        self.assertIsNone(self.rpc.call("eth_getBlockByNumber", BLOCK))
        self.assertIsNone(self.offline.call("eth_getBlockByNumber", BLOCK))
        first_path, = self.directory.rglob("request.json")
        first_metadata = first_path.read_bytes()
        self.assertEqual(self.rpc.call("eth_getBlockByNumber", BLOCK), "0x1")
        self.assertEqual(self.offline.call("eth_getBlockByNumber", BLOCK), "0x1")
        self.assertEqual(self.rpc.call("eth_getBlockByNumber", BLOCK), "0x1")
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(len(list(self.directory.rglob("request.json"))), 2)
        self.assertEqual(first_path.read_bytes(), first_metadata)
        self.assertEqual(gzip.decompress((first_path.parent / "1.body.gz").read_bytes()), missing)

    def test_rejects_secret_bearing_urls_and_write_methods_before_saving(self, open_url, sleep):
        for url in ("", "https://", "https://../", "https://example.invalid/../../archive",
                    "https://user:password@example.invalid", "https://example.invalid/?key=value",
                    "https://example.invalid/token", "https://example.invalid/#fragment"):
            with self.assertRaises(ValueError):
                Rpc(url, self.directory)
        with self.assertRaises(ValueError):
            self.rpc.call("eth_sendTransaction", [])
        open_url.assert_not_called()
        self.assertEqual(list(self.directory.iterdir()), [])
