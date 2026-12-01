import io
from http.client import IncompleteRead
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
import zlib

from fork_evidence import BLOCK, Evidence, PUBLIC_RPC, retry_delay


HEIGHT = hex(BLOCK)
HASH = "0x" + "12" * 32
ACCOUNT = "0x" + "34" * 20


class Response(io.BytesIO):
    code = 200
    headers = {}


def rpc_reply(result, request_id=1):
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}, indent=2).encode() + b"\n"


class RecordingTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fetch = self.enterContext(patch("fork_evidence.open_rpc"))
        self.sleep = self.enterContext(patch("fork_evidence.time.sleep"))

    def test_raw_bodies_retry_headers_and_file_only_replay(self):
        raw_429 = b"Slow down.\n"
        raw_rpc_limit = b'{"jsonrpc":"2.0","id":1,"error":{"code":-32005,"message":"rate limited"}}'
        raw_success = rpc_reply({"number": HEIGHT, "hash": HASH})
        limit = HTTPError(PUBLIC_RPC, 429, "Too many requests", {"Retry-After": "6"}, io.BytesIO(raw_429))
        self.fetch.side_effect = [limit, Response(raw_rpc_limit), Response(raw_success)]
        with Evidence(self.directory) as online:
            observed = online.read("eth_getBlockByNumber", [HEIGHT, False])
            stats = online.verify()
            self.assertEqual(stats["requests"], 3)
            self.assertEqual(stats["successful_reads"], 1)
            records = online.db.execute(
                "SELECT host, request, attempt, utc, http_status, retry_after, raw_zlib FROM attempts ORDER BY rowid"
            ).fetchall()
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [6, 2])
        self.assertTrue(all(row[0] == "eth.drpc.org" and row[3].endswith("+00:00") for row in records))
        for row in records:
            self.assertEqual(json.loads(row[1]),
                             {"jsonrpc": "2.0", "id": 1, "method": "eth_getBlockByNumber", "params": [HEIGHT, False]})
        self.assertEqual([row[2] for row in records], [1, 2, 3])
        self.assertEqual([row[4:6] for row in records], [(429, "6"), (200, None), (200, None)])
        self.assertEqual([zlib.decompress(row[6]) for row in records], [raw_429, raw_rpc_limit, raw_success])
        before = (self.directory / "fork-rpc.sqlite3").read_bytes()
        with patch("socket.socket", side_effect=AssertionError("offline replay used a socket")):
            with Evidence(self.directory, offline=True) as offline:
                self.assertEqual(offline.read("eth_getBlockByHash", [HASH, False]), observed)
                self.assertEqual(offline.verify(), stats)
                with self.assertRaisesRegex(ValueError, "Missing recorded request"):
                    offline.read("eth_getBalance", [ACCOUNT, HEIGHT])
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(before, (self.directory / "fork-rpc.sqlite3").read_bytes())

    def test_resumes_after_rejected_reply_and_uses_the_same_cache_on_reopen(self):
        wrong = rpc_reply({"number": hex(BLOCK + 1), "hash": HASH})
        right = rpc_reply({"number": HEIGHT, "hash": HASH})
        self.fetch.side_effect = [Response(wrong), Response(right)]
        with Evidence(self.directory) as online:
            with self.assertRaisesRegex(RuntimeError, "Header differs"):
                online.read("eth_getBlockByNumber", [HEIGHT, False])
        with Evidence(self.directory) as resumed:
            self.assertEqual(resumed.read("eth_getBlockByNumber", [HEIGHT, False])["hash"], HASH)
            self.assertEqual(resumed.verify()["requests"], 2)
        with Evidence(self.directory) as reopened:
            self.assertEqual(reopened.read("eth_getBlockByNumber", [HEIGHT, False])["hash"], HASH)
            self.assertEqual(reopened.db.execute("SELECT attempt, accepted FROM attempts ORDER BY rowid").fetchall(),
                             [(1, 0), (2, 1)])
        self.assertEqual(self.fetch.call_count, 2)

    def test_unknown_rpc_errors_and_mismatched_ids_are_saved_and_rejected(self):
        responses = [
            b'{"jsonrpc":"2.0","id":1,"error":{"code":-32602,"message":"invalid params"}}',
            rpc_reply("0x1", request_id=2),
        ]
        self.fetch.side_effect = [Response(raw) for raw in responses]
        with Evidence(self.directory) as online:
            for expected in ("invalid params", "reply IDs"):
                with self.assertRaisesRegex(RuntimeError, expected):
                    online.read("eth_chainId", [])
            rows = online.db.execute("SELECT raw_zlib FROM attempts WHERE accepted = 0 ORDER BY rowid")
            self.assertEqual([zlib.decompress(row[0]) for row in rows], responses)
        with Evidence(self.directory, offline=True) as offline:
            self.assertEqual(offline.verify()["successful_reads"], 0)
            with self.assertRaisesRegex(ValueError, "Missing recorded request"):
                offline.read("eth_chainId", [])

    def test_batch_matches_each_client_id_and_reuses_reads_individually(self):
        calls = [
            {"id": 88, "method": "eth_getCode", "params": [ACCOUNT, HEIGHT]},
            {"id": 99, "method": "eth_getBalance", "params": [ACCOUNT, "latest"]},
            {"id": 100, "method": "eth_blockNumber", "params": []},
        ]
        raw = b'[{"jsonrpc":"2.0","id":2,"result":"0xf"},{"jsonrpc":"2.0","id":1,"result":"0xabcd"}]\n'
        self.fetch.return_value = Response(raw)
        with Evidence(self.directory) as online:
            batch = online._answer(calls)
            self.assertEqual([item["result"] for item in batch], ["0xabcd", "0xf", HEIGHT])
            self.assertEqual([item["id"] for item in batch], [88, 99, 100])
            self.assertEqual(online.read("eth_getBalance", [ACCOUNT, HEIGHT]), "0xf")
            self.assertEqual(online.verify()["successful_reads"], 2)
            request = json.loads(self.fetch.call_args.args[0].data)
            self.assertEqual([item["params"][-1] for item in request], [HEIGHT, HEIGHT])
        self.fetch.assert_called_once()

    def test_cache_cannot_supply_another_provider_and_rechecks_saved_raw_result(self):
        self.fetch.return_value = Response(rpc_reply("0x1"))
        with Evidence(self.directory) as online:
            online.read("eth_chainId", [])
        with Evidence(self.directory, "https://rpc.mevblocker.io/archive", offline=True) as second:
            with self.assertRaisesRegex(ValueError, "Missing recorded request"):
                second.read("eth_chainId", [])
        with sqlite3.connect(self.directory / "fork-rpc.sqlite3") as db:
            db.execute("UPDATE attempts SET raw_zlib = ?", (zlib.compress(rpc_reply("0x5")),))
        with self.assertRaisesRegex(ValueError, "Ethereum mainnet"):
            with Evidence(self.directory, offline=True):
                pass

    def test_refuses_unpinned_blocks_mutations_and_credentialed_upstreams(self):
        with Evidence(self.directory) as online:
            for method, args in [
                ("eth_sendTransaction", [{}]),
                ("eth_getBlockByNumber", [hex(BLOCK - 1), False]),
                ("eth_getBalance", [ACCOUNT, "pending"]),
                ("eth_getCode", [ACCOUNT, {"blockHash": HASH}]),
            ]:
                with self.subTest(method=method), self.assertRaisesRegex(ValueError, "Unsupported"):
                    online.read(method, args)
        with self.assertRaisesRegex(ValueError, "supported public RPC"):
            Evidence(self.directory, "https://eth.drpc.org/?key=example")
        self.fetch.assert_not_called()

    def test_retry_delay_with_date(self):
        with patch("fork_evidence.time.time", return_value=0):
            self.assertEqual(retry_delay("Thu, 01 Jan 1970 00:02:00 GMT", 1), 120)
            self.assertEqual(retry_delay("invalid", 2), 2)

    def test_read_interrupted_after_headers_preserves_partial_bytes_on_resume(self):
        class BrokenResponse(Response):
            def read(self):
                raise IncompleteRead(b'{"jsonrpc":', 20)

        self.fetch.side_effect = [BrokenResponse(), Response(rpc_reply("0x1"))]
        with Evidence(self.directory) as online:
            self.assertEqual(online.read("eth_chainId", []), "0x1")
            row = online.db.execute(
                "SELECT http_status, raw_zlib, transport_error FROM attempts WHERE attempt = 1"
            ).fetchone()
            self.assertEqual((row[0], zlib.decompress(row[1]), row[2]), (200, b'{"jsonrpc":', "IncompleteRead"))
        with Evidence(self.directory, offline=True) as reopened:
            self.assertEqual(reopened.verify()["requests"], 2)


if __name__ == "__main__":
    unittest.main()
