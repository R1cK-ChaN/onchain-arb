import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fork_cache import ForkCache, PUBLIC_RPC


BLOCK = 27
ADDRESS = "0x" + "a1" * 20
HEADER = {"number": hex(BLOCK), "hash": "0x" + "01" * 32}
CALLS = [("eth_getBlockByNumber", [hex(BLOCK), False]), ("eth_getBalance", [ADDRESS, hex(BLOCK)])]


def reply(result, ident=1):
    return {"jsonrpc": "2.0", "id": ident, "result": result}


class ForkCacheTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sleep = self.enterContext(patch("fork_cache.time.sleep"))
        self.post = self.enterContext(patch("fork_cache.post"))

    def test_resume_and_offline_read_from_exact_batched_raw_bytes(self):
        raw = json.dumps([reply("0x3", 2), reply(HEADER)], indent=3).encode() + b"\n"
        self.post.side_effect = [(429, "7", b"busy\n"), (200, None, raw)]
        with ForkCache(self.data, BLOCK) as online:
            self.assertEqual(online.read_many(CALLS), [HEADER, "0x3"])
            self.assertEqual(online.read("eth_getBalance", [ADDRESS, "latest"]), "0x3")
            audit = online.audit()
            self.assertEqual(audit["http_attempts"], 2)
            self.assertEqual(audit["rpc_requests"], 4)
            self.assertEqual(audit["unique_reads"], 2)
            self.assertEqual(audit["block_hash"], HEADER["hash"])
            first, second = online.db.execute("SELECT * FROM attempts ORDER BY id").fetchall()
            self.assertEqual((first["http_status"], first["retry_after"], first["response"]), (429, "7", b"busy\n"))
            self.assertEqual((second["http_status"], second["retry_after"], second["response"]), (200, None, raw))
            self.assertEqual([first["attempt"], second["attempt"]], [1, 2])
            for row in (first, second):
                self.assertEqual(row["provider"], PUBLIC_RPC)
                self.assertEqual(row["host"], "ethereum-rpc.publicnode.com")
                self.assertTrue(row["utc"].endswith("+00:00"))
                self.assertEqual(json.loads(row["request"]), [
                    {"jsonrpc": "2.0", "id": i, "method": method, "params": params}
                    for i, (method, params) in enumerate(CALLS, 1)
                ])
        self.sleep.assert_any_call(7)
        self.assertEqual(self.post.call_count, 2)
        self.post.reset_mock()
        for offline in (False, True):
            with self.subTest(offline=offline), patch("socket.socket", side_effect=AssertionError("network")):
                with ForkCache(self.data, BLOCK, offline=offline) as cached:
                    self.assertEqual(cached.header(), HEADER)
                    self.assertEqual(cached.read_many(CALLS), [HEADER, "0x3"])
                    self.assertEqual(cached.audit(), audit)
        self.post.assert_not_called()

    def test_only_exact_cached_provider_block_method_and_parameters_can_replay(self):
        self.post.return_value = 200, None, json.dumps(reply(HEADER)).encode()
        with ForkCache(self.data, BLOCK) as online:
            online.header()
        self.post.reset_mock()
        with ForkCache(self.data, BLOCK, offline=True) as cache:
            with self.assertRaisesRegex(ValueError, "missing raw"):
                cache.read("eth_getBlockByNumber", [hex(BLOCK), True])
            with self.assertRaisesRegex(ValueError, "unsupported"):
                cache.read("eth_getBalance", [ADDRESS, hex(BLOCK + 1)])
            with self.assertRaisesRegex(ValueError, "unsupported"):
                cache.read("eth_sendTransaction", [])
            with self.assertRaises(sqlite3.OperationalError):
                cache.db.execute("DELETE FROM attempts")
        with ForkCache(self.data, BLOCK, "https://eth.drpc.org", offline=True) as cache:
            with self.assertRaisesRegex(ValueError, "missing raw"):
                cache.header()
        with self.assertRaises(sqlite3.OperationalError):
            with ForkCache(self.data, BLOCK + 1, offline=True):
                pass
        self.post.assert_not_called()

    def test_bad_id_or_wrong_header_never_becomes_a_cache_hit(self):
        self.post.side_effect = [
            (200, None, json.dumps(reply(HEADER, False)).encode()),
            (200, None, json.dumps(reply({**HEADER, "number": hex(BLOCK + 1)})).encode()),
            (200, None, json.dumps(reply(HEADER)).encode()),
        ]
        with ForkCache(self.data, BLOCK) as cache:
            with self.assertRaisesRegex(ValueError, "ID"):
                cache.header()
            with self.assertRaisesRegex(ValueError, "pinned block"):
                cache.header()
            self.assertEqual(cache.header(), HEADER)
            self.assertEqual([row[0] for row in cache.db.execute("SELECT accepted FROM attempts ORDER BY id")],
                             [0, 0, 1])
            self.assertEqual(cache.audit()["unique_reads"], 1)

    def test_offline_checks_response_integrity_before_use(self):
        self.post.return_value = 200, None, json.dumps(reply(HEADER)).encode()
        with ForkCache(self.data, BLOCK) as cache:
            cache.header()
            with cache.db:
                cache.db.execute("UPDATE attempts SET response = ?", (b"{}",))
        with self.assertRaisesRegex(ValueError, "damaged RPC evidence"):
            with ForkCache(self.data, BLOCK, offline=True):
                pass

    def test_audit_binds_failed_provider_without_reusing_its_state(self):
        other = "https://eth.drpc.org"
        self.post.side_effect = [
            (200, None, json.dumps(reply("0x2")).encode()), (403, None, b"declined"),
            (200, None, json.dumps(reply(HEADER)).encode()),
        ]
        with ForkCache(self.data, BLOCK, other) as limited:
            limited.read(*CALLS[1])
            with self.assertRaisesRegex(ValueError, "403"):
                limited.header()
        with ForkCache(self.data, BLOCK) as online:
            online.header()
            audit = online.audit()
            self.assertEqual(audit["all_providers"]["eth.drpc.org"],
                             {"http_attempts": 2, "rpc_requests": 2, "statuses": {"200": 1, "403": 1}})
            self.assertEqual(audit["unique_reads"], 1)
            self.assertEqual(audit["http_attempts"], 1)
        with ForkCache(self.data, BLOCK, offline=True) as offline:
            self.assertEqual(offline.audit(), audit)
            with self.assertRaisesRegex(ValueError, "missing raw"):
                offline.read(*CALLS[1])
        with ForkCache(self.data, BLOCK) as changed:
            with changed.db:
                changed.db.execute("UPDATE attempts SET response = ? WHERE http_status = 403", (b"changed",))
            with self.assertRaisesRegex(ValueError, "damaged"):
                changed.audit()
            with changed.db:
                changed.db.execute("DELETE FROM attempts WHERE http_status = 403")
            self.assertNotEqual(changed.audit()["attempts_sha256"], audit["attempts_sha256"])
            self.assertEqual(changed.audit()["reads_sha256"], audit["reads_sha256"])

    def test_refuses_unlisted_endpoints_before_recording(self):
        with self.assertRaisesRegex(ValueError, "account-free"):
            ForkCache(self.data, BLOCK, "https://example.org/private/path")
        self.assertEqual(list(self.data.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
