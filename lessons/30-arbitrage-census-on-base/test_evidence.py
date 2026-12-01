"""Hand-made HTTP responses for saving, resuming and replaying RPC batches."""

import gzip
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

from evidence import Rpc


URL = "https://rpc.example"
BLOCK = [("eth_getBlockByNumber", ["0x2", False])]
FINAL = [("eth_getBlockByNumber", ["finalized", False])]
WIRE = b' { "jsonrpc" : "2.0", "id": 1, "result": {"number":"0x2"} }\n'


def stream(body, headers=None):
    result = io.BytesIO(body)
    result.status, result.headers = 200, headers or {}
    return result


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.online = Rpc(self.root, URL)
        self.offline = Rpc(self.root, URL, offline=True)
        self.open = self.enter_patch("evidence.open_request")
        self.sleep = self.enter_patch("evidence.time.sleep")

    def enter_patch(self, target):
        context = patch(target)
        self.addCleanup(context.stop)
        return context.start()

    def records(self):
        return sorted((self.root / "raw").rglob("request.json"))

    def test_replay_checks_exact_error_and_success_bodies(self):
        raw = gzip.compress(WIRE, mtime=0)
        limited = b" Please retry later.\r\n"
        self.open.side_effect = [
            HTTPError(URL, 429, "", {"Retry-After": "7"}, io.BytesIO(limited)),
            stream(raw, {"Content-Encoding": "gzip", "Set-Cookie": "ignored"}),
        ]
        online = self.online.batch(BLOCK)
        self.assertEqual(online, [{"number": "0x2"}])
        self.assertEqual(self.online.network_requests, 2)
        self.assertEqual(self.sleep.call_args_list, [call(0.3), call(7), call(0.3)])
        path, = self.records()
        record = json.loads(path.read_bytes())
        self.assertNotIn(b"ignored", path.read_bytes())
        self.assertEqual(record["identity"], {
            "provider": "rpc.example", "url": URL, "request": {
                "jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByNumber", "params": ["0x2", False],
            }})
        self.assertEqual(record["outcome"], "success")
        self.assertEqual([a["http_status"] for a in record["attempts"]], [429, 200])
        self.assertEqual([a["retry_after"] for a in record["attempts"]], ["7", None])
        for number, (attempt, wire) in enumerate(zip(record["attempts"], [limited, raw]), 1):
            self.assertEqual(attempt["number"], number)
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).tzinfo, timezone.utc)
            self.assertEqual(attempt["sha256"], hashlib.sha256(wire).hexdigest())
            self.assertEqual(gzip.decompress((path.parent / f"{number}.body.gz").read_bytes()), wire)
        self.open.side_effect = AssertionError("network used")
        self.assertEqual(self.offline.batch(BLOCK), online)
        self.assertEqual(self.offline.network_requests, 0)
        self.assertEqual(self.online.batch(BLOCK), online)
        self.assertEqual(self.online.network_requests, 2)
        (path.parent / "1.body.gz").write_bytes(gzip.compress(b"changed retry body"))
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.offline.batch(BLOCK)

    def test_request_and_provider_are_both_required(self):
        self.open.return_value = stream(WIRE)
        self.online.batch(BLOCK)
        self.open.side_effect = AssertionError("network used")
        for client, calls in [
            (Rpc(self.root, "https://other.example", offline=True), BLOCK),
            (self.offline, [("eth_getBlockByNumber", ["0x3", False])]),
            (self.offline, [("eth_getBlockByNumber", ["0x2", True])]),
        ]:
            with self.assertRaisesRegex(FileNotFoundError, "missing complete"):
                client.batch(calls)
        path, = self.records()
        record = json.loads(path.read_bytes())
        record["identity"]["request"]["id"] = True
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "wrong saved request"):
            self.offline.batch(BLOCK)

    def test_finalized_refetched_and_each_sample_kept(self):
        later = WIRE.replace(b"0x2", b"0x3")
        self.open.side_effect = [stream(WIRE), stream(later)]
        self.assertEqual(self.online.batch(FINAL), [{"number": "0x2"}])
        newest = self.online.batch(FINAL)
        self.assertEqual(newest, [{"number": "0x3"}])
        self.assertEqual(len(self.records()), 2)
        self.assertEqual(self.offline.batch(FINAL), newest)
        self.assertEqual(self.offline.network_requests, 0)

    def test_failed_read_replays_and_resume_preserves_both_exchanges(self):
        self.open.side_effect = [
            HTTPError(URL, 403, "", {}, io.BytesIO(b"denied")),
            stream(WIRE),
        ]
        for rpc in (self.online, self.offline):
            with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                rpc.batch(BLOCK)
        self.assertEqual(self.online.batch(BLOCK), [{"number": "0x2"}])
        self.assertEqual(len(self.records()), 2)
        self.assertEqual(self.offline.batch(BLOCK), [{"number": "0x2"}])
        self.assertEqual(self.open.call_count, 2)

    def test_reuses_complete_batch_after_interrupted_exchange(self):
        self.open.side_effect = [KeyboardInterrupt, stream(WIRE)]
        with self.assertRaises(KeyboardInterrupt):
            self.online.batch(BLOCK)
        with self.assertRaisesRegex(FileNotFoundError, "missing complete"):
            self.offline.batch(BLOCK)
        value = self.online.batch(BLOCK)
        self.assertEqual(self.offline.batch(BLOCK), value)
        states = [json.loads(p.read_bytes())["outcome"] for p in self.records()]
        self.assertCountEqual(states, ["incomplete", "success"])

    def test_bad_urls_and_non_read_methods_leave_no_evidence(self):
        for url in ("http://rpc.example", "https://u@rpc.example",
                    "https://rpc.example/key", "https://rpc.example?key=x",
                    "https://rpc.example/#fragment", "https://../"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                Rpc(self.root, url)
        with self.assertRaisesRegex(ValueError, "supported RPC reads"):
            self.online.batch([("eth_sendTransaction", [])])
        self.assertEqual(list(self.root.iterdir()), [])
        self.open.assert_not_called()

    def test_unordered_batch_and_invalid_ids(self):
        def message(identifier):
            return {"id": identifier, "jsonrpc": "2.0", "result": str(identifier)}

        self.open.side_effect = [stream(json.dumps(items).encode()) for items in (
            [message(2), message(1)], [message(2), message(2)], [message(True), message(2)])]
        calls = [("eth_chainId", []), ("eth_chainId", [])]
        self.assertEqual(self.online.batch(calls), ["1", "2"])
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                self.online.batch(calls)
        self.assertEqual(self.offline.batch(calls), ["1", "2"])


if __name__ == "__main__":
    unittest.main()
