import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import call, patch

from evidence import Rpc, RpcError, audit, delay


class EvidenceTest(unittest.TestCase):
    def test_retry_retains_both_raw_bodies_and_replays_without_transport(self):
        params = ["0x7", False]
        body = b' { "result":{"number":"0x7"}, "jsonrpc":"2.0", "id":1 }\n'
        attempts = [(429, "18", b"wait again\n"), (200, None, body)]
        with tempfile.TemporaryDirectory() as tmp:
            rpc = Rpc(tmp)
            with patch.object(rpc, "_post", side_effect=attempts), patch("evidence.time.sleep") as sleep:
                self.assertEqual(rpc.call("eth_getBlockByNumber", params), {"number": "0x7"})
            sleep.assert_called_once_with(18)
            with closing(sqlite3.connect(rpc.path)) as db:
                host, request = db.execute("SELECT provider,request FROM requests").fetchone()
                self.assertEqual(host, "eth.drpc.org")
                self.assertEqual(json.loads(request)["params"], params)
                rows = db.execute("SELECT attempt,http_status,retry_after,body_gz,utc FROM attempts ORDER BY attempt")
                stored = [(n, s, h, gzip.decompress(b), utc[-6:]) for n, s, h, b, utc in rows]
                self.assertEqual(stored, [(1, 429, "18", b"wait again\n", "+00:00"),
                                          (2, 200, None, body, "+00:00")])
            with patch.object(Rpc, "_post", side_effect=AssertionError("unexpected network read")):
                offline = Rpc(tmp, offline=True)
                self.assertEqual(offline.call("eth_getBlockByNumber", params), {"number": "0x7"})
                self.assertEqual(Rpc(tmp).call("eth_getBlockByNumber", params), {"number": "0x7"})
                with self.assertRaisesRegex(RpcError, "missing saved response"):
                    offline.call("eth_getBlockByNumber", ["0x8", False])
                with self.assertRaisesRegex(RpcError, "missing saved response"):
                    Rpc(tmp, provider="rpc.mevblocker.io", offline=True).call("eth_getBlockByNumber", params)
            with closing(sqlite3.connect(rpc.path)) as db, db:
                db.execute("UPDATE attempts SET sha256='bad' WHERE complete=1")
            with self.assertRaisesRegex(ValueError, "damaged"):
                offline.call("eth_getBlockByNumber", params)

    def test_invalid_reply_and_transport_failure_not_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            rpc = Rpc(tmp)
            with patch.object(rpc, "_post", return_value=(200, None, b'{"jsonrpc":"2.0","id":true,"result":"0x1"}')):
                with self.assertRaisesRegex(RpcError, "reply ID"):
                    rpc.call("eth_chainId", [])
            with patch.object(rpc, "_post", side_effect=TimeoutError), patch("evidence.time.sleep"):
                with self.assertRaises(TimeoutError):
                    rpc.call("eth_chainId", [])
            with closing(sqlite3.connect(rpc.path)) as db:
                self.assertEqual(db.execute("SELECT count(*),sum(complete) FROM attempts").fetchone(), (5, 0))
            with self.assertRaisesRegex(RpcError, "missing saved response"):
                Rpc(tmp, offline=True).call("eth_chainId", [])

    def test_closed_method_and_provider_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                Rpc(tmp, "example.org")
            with self.assertRaisesRegex(ValueError, "unsupported read"):
                Rpc(tmp, offline=True).call("eth_sendTransaction", [])
            self.assertFalse(list(Path(tmp).iterdir()))
        self.assertEqual(delay("not an HTTP date", 1), 10)
        with patch("evidence.time.time", return_value=1):
            self.assertEqual(delay("Thu, 1 Jan 1970 00:01:00 GMT", 0), 59)

    def test_prefetch_skips_known_reads_saves_wires_and_matches_reversed_reply_ids(self):
        calls = [("eth_getBalance", [f"0x{index:040x}", "0x7"]) for index in range(22)]
        wires = []

        def post(wire):
            req = json.loads(wire)
            if isinstance(req, list):
                self.assertLessEqual(len(req), 20)
                body = [{"id": x["id"], "result": x["params"][0], "jsonrpc": "2.0"} for x in reversed(req)]
            else:
                body = {"id": req["id"], "result": req["params"][0], "jsonrpc": "2.0"}
            raw = (json.dumps(body, indent=1) + "\n").encode()
            wires.append((wire, raw))
            return 200, None, raw

        with tempfile.TemporaryDirectory() as tmp:
            online = Rpc(tmp, "rpc.mevblocker.io")
            with patch.object(online, "_post", side_effect=post):
                online.call(*calls[0])
                online.prefetch([*calls, calls[-1]])
                online.prefetch(calls)
            self.assertEqual([len(json.loads(req)) for req, _ in wires[1:]], [20, 1])
            with closing(sqlite3.connect(online.path)) as db:
                rows = db.execute("""SELECT request,body_gz FROM attempts JOIN requests ON id=request_id
                    ORDER BY request_id""")
                self.assertEqual([(req, gzip.decompress(raw)) for req, raw in rows], wires)
            with patch.object(Rpc, "_post", side_effect=AssertionError("unexpected network request")):
                offline = Rpc(tmp, "rpc.mevblocker.io", offline=True)
                offline.prefetch(reversed(calls))
                for method, params in calls:
                    self.assertEqual(offline.call(method, params), params[0])

    def test_bad_batch_ids_and_member_errors_remain_unusable(self):
        calls = [("eth_getBlockByNumber", [hex(i), False]) for i in (17, 18)]
        item = {"jsonrpc": "2.0", "id": 1, "result": "a"}
        for bad in ([item, item], [item], [item, dict(item, id=True)], [dict(item, id=3), item],
                    [item, {"id": 2, "jsonrpc": "2.0", "error": {"message": "unavailable"}}]):
            with self.subTest(payload=bad), tempfile.TemporaryDirectory() as tmp:
                rpc = Rpc(tmp)
                raw = json.dumps(bad).encode()
                with patch.object(rpc, "_post", return_value=(200, None, raw)), self.assertRaises(RpcError):
                    rpc.prefetch(calls)
                with closing(sqlite3.connect(rpc.path)) as db:
                    packed, done = db.execute("SELECT body_gz,complete FROM attempts").fetchone()
                    self.assertEqual((gzip.decompress(packed), done), (raw, 0))
                with self.assertRaisesRegex(RpcError, "missing saved response"):
                    Rpc(tmp, offline=True).call(*calls[0])

    def test_batch_retries_throttled_and_server_errors_six_times(self):
        calls = [("eth_chainId", [])]
        replies = [(429, None, b"wait")] * 4 + [(503, "65", b"busy")]
        body = b'[{"id":1,"jsonrpc":"2.0","result":"0x1"}]'
        with tempfile.TemporaryDirectory() as tmp:
            rpc = Rpc(tmp)
            with patch.object(rpc, "_post", side_effect=[*replies, (200, None, body)]), patch("evidence.time.sleep") as sleep:
                rpc.prefetch(calls)
            self.assertEqual(sleep.call_args_list, [call(n) for n in (5, 10, 20, 40, 65)])
            self.assertEqual(Rpc(tmp, offline=True).call(*calls[0]), "0x1")

    def test_offline_audit_counts_each_attempt_and_detects_changes(self):
        response = b' [{"jsonrpc":"2.0","id":1,"result":"0x1"}]\n'
        with tempfile.TemporaryDirectory() as tmp:
            rpc = Rpc(tmp)
            replies = [TimeoutError(), (429, "22", b"wait\n"), (200, None, response)]
            with patch.object(rpc, "_post", side_effect=replies), patch("evidence.time.sleep"):
                rpc.prefetch([("eth_chainId", [])])
            summary = audit(tmp)
            self.assertEqual((summary["attempts"], summary["raw_bodies"]), (3, 2))
            self.assertEqual(summary["providers"], {
                "eth.drpc.org": {"http_status": {"429": 1, "200": 1}, "transport_error": {"TimeoutError": 1}},
            })
            self.assertEqual(summary, audit(tmp))
            with closing(sqlite3.connect(rpc.path)) as db, db:
                db.execute("UPDATE attempts SET retry_after='23' WHERE attempt=2")
            self.assertNotEqual(summary["manifest_sha256"], audit(tmp)["manifest_sha256"])
            with closing(sqlite3.connect(rpc.path)) as db, db:
                db.execute("UPDATE attempts SET sha256='bad' WHERE attempt=2")
            with self.assertRaisesRegex(ValueError, "damaged HTTP body"):
                audit(tmp)
            with closing(sqlite3.connect(rpc.path)) as db, db:
                db.execute("DELETE FROM attempts WHERE attempt=2")
            with self.assertRaisesRegex(ValueError, "nonconsecutive"):
                audit(tmp)

    def test_audit_rejects_a_missing_body_or_swapped_reply_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            rpc = Rpc(tmp)
            result = b'{"jsonrpc":"2.0","id":1,"result":"0x1"}'
            with patch.object(rpc, "_post", return_value=(200, None, result)):
                rpc.call("eth_chainId", [])
            with closing(sqlite3.connect(rpc.path)) as db, db:
                db.execute("UPDATE attempts SET body_gz=NULL")
            with self.assertRaisesRegex(ValueError, "missing HTTP body"):
                audit(tmp)
            wrong = result.replace(b'"id":1', b'"id":2')
            with closing(sqlite3.connect(rpc.path)) as db, db:
                db.execute("UPDATE attempts SET body_gz=?,sha256=?",
                           (gzip.compress(wrong), hashlib.sha256(wrong).hexdigest()))
            with self.assertRaisesRegex(RpcError, "reply ID"):
                audit(tmp)

    def test_interrupted_request_resumes_and_preserves_attempt_without_a_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            rpc = Rpc(tmp)
            with patch.object(rpc, "_post", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                rpc.call("eth_chainId", [])
            raw = b'{"id":1,"jsonrpc":"2.0","result":"0x1"}'
            with patch.object(rpc, "_post", return_value=(200, None, raw)):
                self.assertEqual(rpc.call("eth_chainId", []), "0x1")
            summary = audit(tmp)
            self.assertEqual((summary["attempts"], summary["raw_bodies"]), (2, 1))
            self.assertEqual(summary["providers"]["eth.drpc.org"]["transport_error"], {"NoRecordedResponse": 1})
