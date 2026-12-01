"""Hand-made HTTP exchanges for the read-only RPC evidence cache."""

import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.response import addinfourl

from rpc_evidence import Rpc


class Response(io.BytesIO):
    status = 200
    headers = {}


class EvidenceTest(unittest.TestCase):
    url = "https://rpc.example/archive"
    method = "eth_getBlockByNumber"
    params = ["0x2a", False]

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.cache = Path(temporary.name)
        self.rpc = Rpc(self.url, self.cache)

    def replay(self):
        with patch("rpc_evidence.open_request", side_effect=AssertionError("network used")):
            return Rpc(self.url, self.cache, offline=True).call(self.method, self.params)

    def test_every_attempt_is_saved_and_replayed(self):
        busy = b'  busy\n'
        limited = HTTPError(self.url, 429, "Too Many Requests",
                            {"Retry-After": "3", "Set-Cookie": "dummy"}, io.BytesIO(busy))
        raw = b'{ "id" : 1, "jsonrpc":"2.0", "result" : { "number": "0x2a" } }\n'
        with (patch("rpc_evidence.open_request", side_effect=[limited, Response(raw)]) as send,
              patch("rpc_evidence.datetime") as clock, patch("time.sleep") as sleep):
            clock.now.side_effect = [datetime.fromtimestamp(t, timezone.utc) for t in (1, 4)]
            result = self.rpc.call(self.method, self.params)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(self.rpc.network_requests, 2)
        sleep.assert_called_once_with(3)
        path, = self.cache.rglob("request.json")
        metadata = json.loads(path.read_bytes())
        self.assertTrue(metadata["complete"])
        self.assertEqual(metadata["provider"], "rpc.example")
        self.assertEqual(metadata["request"], json.loads(send.call_args.args[0].data))
        self.assertNotIn("dummy", path.read_text())
        self.assertNotIn(self.url, path.read_text())
        for number, (attempt, expected, status, after) in enumerate(
            zip(metadata["attempts"], [busy, raw], [429, 200], ["3", None], strict=True), 1
        ):
            self.assertEqual(attempt["number"], number)
            self.assertEqual(attempt["http_status"], status)
            self.assertEqual(attempt["retry_after"], after)
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).tzinfo, timezone.utc)
            self.assertEqual((path.parent / attempt["body"]).read_bytes(), expected)
            self.assertEqual(attempt["sha256"], hashlib.sha256(expected).hexdigest())
        self.assertEqual(self.replay(), result)
        with patch("rpc_evidence.open_request", side_effect=AssertionError("repeated pinned request")):
            self.assertEqual(self.rpc.call(self.method, self.params), result)

        # Replaying a retry must check its body too.
        (path.parent / "1.body").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.replay()

    def test_offline_checks_recorded_retry_times(self):
        raw = b'{"id":1,"jsonrpc":"2.0","result":42}'
        busy = HTTPError(self.url, 429, "Busy", {"Retry-After": "3"}, io.BytesIO(b"busy"))
        limited = Response(b'{"id":1,"jsonrpc":"2.0","error":{"code":429}}')
        starts = [datetime.fromtimestamp(t, timezone.utc) for t in (10, 13, 15)]
        with (patch("rpc_evidence.open_request", side_effect=[busy, limited, Response(raw)]),
              patch("rpc_evidence.datetime") as clock, patch("time.sleep")):
            clock.now.side_effect = starts
            self.rpc.call(self.method, self.params)
        path, = self.cache.rglob("request.json")
        record = json.loads(path.read_bytes())
        for header in ("3", "Thu, 01 Jan 1970 00:00:13 GMT"):
            record["attempts"][0]["retry_after"] = header
            for retry, early in [(1, 12), (2, 14)]:
                with self.subTest(header=header, retry=retry):
                    record["attempts"][retry]["utc"] = datetime.fromtimestamp(early, timezone.utc).isoformat()
                    path.write_text(json.dumps(record))
                    with self.assertRaisesRegex(ValueError, "too early"):
                        self.replay()
                    record["attempts"][retry]["utc"] = starts[retry].isoformat()
                    path.write_text(json.dumps(record))
                    self.assertEqual(self.replay(), 42)

    def test_offline_checks_envelope_and_saved_request(self):
        raw = b'{"jsonrpc":"2.0","id":1,"result":"0x2a"}'
        with patch("rpc_evidence.open_request", return_value=Response(raw)):
            self.rpc.call(self.method, self.params)
        path, = self.cache.rglob("request.json")
        original = json.loads(path.read_bytes())
        for field, value, expected in (
            ("id", True, "ID"), ("id", 2, "ID"), ("jsonrpc", "1.0", "version"),
        ):
            with self.subTest(field=field, value=value):
                reply = json.loads(raw)
                reply[field] = value
                tampered = json.dumps(reply).encode()
                (path.parent / "1.body").write_bytes(tampered)
                original["attempts"][0]["sha256"] = hashlib.sha256(tampered).hexdigest()
                path.write_text(json.dumps(original))
                with self.assertRaisesRegex(RuntimeError, expected):
                    self.replay()
        original["request"]["params"] = ["0x99", False]
        path.write_text(json.dumps(original))
        with self.assertRaisesRegex(ValueError, "request"):
            self.replay()

    def test_failure_is_kept_and_resume_uses_a_new_exchange(self):
        bad = b'{"id":1,"jsonrpc":"2.0","error":{"code":-32602,"message":"bad parameters"}}'
        with patch("rpc_evidence.open_request", return_value=Response(bad)):
            with self.assertRaisesRegex(RuntimeError, "-32602"):
                self.rpc.call(self.method, self.params)
        with self.assertRaisesRegex(RuntimeError, "offline evidence"):
            self.replay()
        path, = self.cache.rglob("request.json")
        self.assertFalse(json.loads(path.read_bytes())["complete"])
        self.assertEqual((path.parent / "1.body").read_bytes(), bad)

        good = b'{"id":2,"jsonrpc":"2.0","result":"0x2a"}'
        with patch("rpc_evidence.open_request", return_value=Response(good)):
            self.assertEqual(self.rpc.call(self.method, self.params), "0x2a")
        self.assertEqual(len(list(self.cache.rglob("request.json"))), 2)
        self.assertEqual(self.replay(), "0x2a")

    def test_redirect_is_recorded_without_an_untracked_request(self):
        raw = b"Moved\n"
        redirect = addinfourl(io.BytesIO(raw), {"Location": "https://other.example/"}, self.url, 302)
        redirect.msg = "Found"
        with (patch("urllib.request.HTTPSHandler.https_open", return_value=redirect) as send,
              self.assertRaisesRegex(RuntimeError, "HTTP 302")):
            self.rpc.call(self.method, self.params)
        send.assert_called_once()
        path, = self.cache.rglob("request.json")
        self.assertEqual(json.loads(path.read_bytes())["attempts"][0]["http_status"], 302)
        self.assertEqual((path.parent / "1.body").read_bytes(), raw)

    def test_distinct_provider_or_request_cannot_reuse_a_reply(self):
        with patch("rpc_evidence.open_request", return_value=Response(b'{"id":1,"jsonrpc":"2.0","result":42}')):
            self.rpc.call(self.method, self.params)
        for url, params in [
            ("https://rpc.example/", self.params),
            ("https://other.example/archive", self.params),
            (self.url, ["0x2b", False]),
        ]:
            with (self.subTest(url=url, params=params),
                  patch("rpc_evidence.open_request", side_effect=AssertionError("network used")),
                  self.assertRaisesRegex(RuntimeError, "offline evidence")):
                Rpc(url, self.cache, offline=True).call(self.method, params)

    def test_refresh_and_moving_head_keep_each_exchange(self):
        for method, params, refresh in [
            (self.method, self.params, True),
            ("eth_blockNumber", [], False),
        ]:
            rpc = Rpc(self.url, self.cache)
            replies = [Response(json.dumps({"jsonrpc": "2.0", "id": i, "result": i}).encode())
                       for i in (1, 2)]
            with patch("rpc_evidence.open_request", side_effect=replies) as send:
                self.assertEqual(rpc.call(method, params, refresh=refresh), 1)
                self.assertEqual(rpc.call(method, params, refresh=refresh), 2)
            self.assertEqual(send.call_count, 2)
            with patch("rpc_evidence.open_request", side_effect=AssertionError("network used")):
                self.assertEqual(Rpc(self.url, self.cache, offline=True).call(method, params), 2)
        self.assertEqual(len(list(self.cache.rglob("request.json"))), 4)
