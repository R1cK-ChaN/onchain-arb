"""Exercise evidence capture and replay without contacting a provider."""

import gzip
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from rpc_evidence import EvidenceError, Rpc


def reply(raw, **headers):
    response = io.BytesIO(raw)
    response.headers = headers
    response.status = 200
    return response


class RpcEvidenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.calls = [
            ("eth_getBlockByNumber", ["0x64", True]),
            ("eth_getBlockByNumber", ["0x65", True]),
        ]
        self.single = [self.calls[0]]
        self.online = Rpc(self.directory)
        self.offline = Rpc(self.directory, offline=True)
        self.open = self.enter_patch("rpc_evidence.open_rpc")
        self.sleep = self.enter_patch("rpc_evidence.time.sleep")

    def enter_patch(self, path):
        patcher = patch(path)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_429_and_wire_gzip_survive_replay_byte_for_byte(self):
        payload = gzip.compress(b' [ { "id":1, "result":"b" }, { "id":0,"result":"a"} ]\n')
        detail = b' Too many requests \n'
        self.open.side_effect = [
            urllib.error.HTTPError("", 429, "", {"Retry-After": "17"}, io.BytesIO(detail)),
            reply(payload, **{"Content-Encoding": "gzip", "Set-Cookie": "omit"}),
        ]
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.online.batch(self.calls), ["a", "b"])
        self.sleep.assert_called_once_with(17)
        self.assertEqual(self.online.network_requests, 2)
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        posts = [call.args[0] for call in self.open.call_args_list]
        self.assertEqual(posts[0].data, posts[1].data)
        self.assertEqual(hashlib.sha256(posts[0].data).hexdigest(), path.parents[1].name)
        self.assertEqual(record["request"], json.loads(posts[0].data))
        self.assertEqual(record["provider"], "ethereum-rpc.publicnode.com")
        self.assertEqual(record["outcome"], "ok")
        self.assertNotIn("Set-Cookie", path.read_text())
        attempts = record["attempts"]
        self.assertEqual([a["number"] for a in attempts], [1, 2])
        self.assertEqual([a["http_status"] for a in attempts], [429, 200])
        self.assertEqual([a["retry_after"] for a in attempts], ["17", None])
        for a, expected in zip(attempts, (detail, payload)):
            self.assertEqual(datetime.fromisoformat(a["utc"]).tzinfo, timezone.utc)
            self.assertEqual(gzip.decompress((path.parent / a["body"]).read_bytes()), expected)
        self.open.side_effect = AssertionError("network disabled")
        self.assertEqual(self.offline.batch(self.calls), ["a", "b"])
        self.assertEqual(Rpc(self.directory).batch(self.calls), ["a", "b"])
        self.assertEqual(self.offline.network_requests, 0)
        self.sleep.assert_called_once()

    def test_missing_or_corrupt_record_fails_closed(self):
        raw = b'{"id":0,"result":42}'
        self.open.return_value = reply(raw)
        self.assertEqual(self.online.batch(self.single), [42])
        self.open.side_effect = AssertionError("network disabled")
        with self.assertRaisesRegex(EvidenceError, "missing offline evidence"):
            self.offline.batch(self.calls)
        with self.assertRaisesRegex(EvidenceError, "missing offline evidence"):
            Rpc(self.directory, "https://eth.drpc.org", offline=True).batch(self.single)
        path, = self.directory.rglob("1.body.gz")
        path.write_bytes(gzip.compress(raw.replace(b"42", b"43")))
        with self.assertRaisesRegex(EvidenceError, "hash differs"):
            self.offline.batch(self.single)
        path.unlink()
        with self.assertRaisesRegex(EvidenceError, "cannot replay"):
            self.offline.batch(self.single)

    def test_malformed_batch_is_rejected_online_and_offline(self):
        duplicate = b'[{"id":0,"result":11},{"id":0,"result":12}]'
        self.open.side_effect = [reply(duplicate) for _ in range(4)]
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "unexpected RPC reply ID"):
            self.online.batch(self.calls)
        self.open.side_effect = AssertionError("network disabled")
        with self.assertRaisesRegex(RuntimeError, "unexpected RPC reply ID"):
            self.offline.batch(self.calls)
        self.assertEqual(self.online.network_requests, 4)
        self.assertEqual(self.offline.network_requests, 0)

    def test_transport_failure_and_refused_requests_are_retained(self):
        self.open.side_effect = [
            TimeoutError(), urllib.error.HTTPError("", 403, "", {}, io.BytesIO(b"forbidden")),
        ]
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            self.online.batch(self.single)
        path, = self.directory.rglob("request.json")
        first, second = json.loads(path.read_bytes())["attempts"]
        self.assertEqual(first["transport_error"], "TimeoutError")
        self.assertIsNone(first["body"])
        self.assertIsNone(first["http_status"])
        self.assertEqual(second["http_status"], 403)
        self.open.side_effect = AssertionError("network disabled")
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            self.offline.batch(self.single)

    def test_pending_or_failed_exchange_can_be_resumed(self):
        self.open.side_effect = [KeyboardInterrupt(), reply(b'{"id":0,"result":12}')]
        with self.assertRaises(KeyboardInterrupt):
            self.online.batch(self.single)
        with self.assertRaisesRegex(EvidenceError, "missing offline evidence"):
            self.offline.batch(self.single)
        self.assertEqual(self.online.batch(self.single), [12])
        self.assertEqual(self.offline.batch(self.single), [12])
        outcomes = sorted(json.loads(p.read_bytes())["outcome"]
                          for p in self.directory.rglob("request.json"))
        self.assertEqual(outcomes, ["ok", "pending"])

    def test_online_retries_a_null_pinned_result_and_rechecks_anchors(self):
        self.open.side_effect = [reply(b'{"id":0,"result":null}'),
                                 reply(b'{"id":0,"result":12}'),
                                 reply(b'{"id":0,"result":"old"}'),
                                 reply(b'{"id":0,"result":"new"}')]
        self.assertEqual(self.online.batch(self.single), [None])
        self.assertEqual(self.online.batch(self.single), [12])
        self.assertEqual(self.offline.batch(self.single), [12])
        for expected in ("old", "new"):
            self.assertEqual(self.online.call("eth_getBlockByNumber", ["0x64", False]), expected)
        self.assertEqual(self.offline.call("eth_getBlockByNumber", ["0x64", False]), "new")
        self.assertEqual(self.online.network_requests, 4)

    def test_only_public_endpoints_and_read_methods(self):
        for url in ("https://example.test/api/123", "https://user@eth.drpc.org",
                    "https://eth.drpc.org/?key=example", "http://eth.drpc.org"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                Rpc(self.directory, url)
        with self.assertRaises(ValueError):
            self.online.call("eth_sendTransaction", [])
        self.open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
