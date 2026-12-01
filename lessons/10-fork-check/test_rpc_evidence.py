import json
import tempfile
import unittest
import zlib
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

from rpc_evidence import Evidence, PUBLIC_RPC, digest

BLOCK = 17
HEADER = {"number": hex(BLOCK), "hash": "0x" + "14" * 32}
ACCOUNT = "0x" + "01" * 20
BALANCE = [ACCOUNT, hex(BLOCK)]
SLOT = [ACCOUNT, "0x00", hex(BLOCK)]


def reply(value):
    return json.dumps({"jsonrpc": "2.0", "id": 1, "result": value}, indent=2).encode() + b"\n"


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.sleep = self.enterContext(patch("rpc_evidence.time.sleep"))

    def test_attempts_keep_exact_bytes_and_replay_without_http(self):
        header = reply(HEADER)
        unavailable = b"Too many requests.\n"
        slot = "0x" + "00" * 32
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post", side_effect=[
            (429, "5", unavailable), (200, None, header), (200, None, reply("0xa")), (200, None, reply(slot)),
        ]) as post:
            self.assertEqual(rpc.header(), HEADER)
            self.assertEqual(rpc.call("eth_getBalance", BALANCE), "0xa")
            through = rpc.last_attempt_id()
            self.assertEqual(rpc.call("eth_getStorageAt", SLOT), slot)
            self.assertEqual(post.call_count, 4)
            self.sleep.assert_any_call(5)
            rows = rpc.db.execute("""
                SELECT host,method,params,utc,attempt,http_status,retry_after,sha256,raw_zlib
                FROM requests JOIN attempts USING(host,request_key) ORDER BY attempts.rowid
            """).fetchall()
            for row in rows[:2]:
                self.assertEqual(row[0:2], ("eth.drpc.org", "eth_getBlockByNumber"))
                self.assertEqual(json.loads(row[2]), [hex(BLOCK), False])
                self.assertEqual(datetime.fromisoformat(row[3]).utcoffset().total_seconds(), 0)
            for row, attempt, status, after, raw in [
                (rows[0], 1, 429, "5", unavailable), (rows[1], 2, 200, None, header),
            ]:
                self.assertEqual(row[4:8], (attempt, status, after, digest(raw)))
                self.assertEqual(zlib.decompress(row[8]), raw)

        with patch.object(Evidence, "_post", side_effect=AssertionError("unexpected network")):
            # A later online run also resumes successful reads.
            with Evidence(self.data, BLOCK) as rpc:
                self.assertEqual(rpc.header(), HEADER)
                self.assertEqual(rpc.http_count, 0)
            with Evidence(self.data, BLOCK, offline=True) as rpc:
                self.assertEqual(rpc.header(), HEADER)
                self.assertEqual(list(rpc.state_reads(through=through)), [("eth_getBalance", BALANCE, "0xa")])
                self.assertEqual(list(rpc.state_reads()), [
                    ("eth_getBalance", BALANCE, "0xa"), ("eth_getStorageAt", SLOT, slot),
                ])
                with self.assertRaisesRegex(ValueError, "missing"):
                    rpc.call("eth_getTransactionCount", BALANCE)
            with Evidence(self.data, BLOCK, "https://rpc.mevblocker.io/archive", offline=True) as other:
                with self.assertRaisesRegex(ValueError, "missing"):
                    other.header()

    def test_missing_header_and_invalid_id_are_recorded_and_refetched(self):
        invalid = reply(HEADER).replace(b'"id": 1', b'"id": true')
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post", side_effect=[
            (200, None, reply(None)), (200, None, invalid), (200, None, reply(HEADER)),
        ]):
            with self.assertRaisesRegex(ValueError, "header"):
                rpc.header()
            with self.assertRaisesRegex(ValueError, "envelope"):
                rpc.header()
            self.assertEqual(rpc.header(), HEADER)
            self.assertEqual(rpc.db.execute("SELECT accepted FROM attempts ORDER BY rowid").fetchall(),
                             [(0,), (0,), (1,)])

    def test_offline_rejects_changed_response_or_metadata(self):
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post", return_value=(200, None, reply(HEADER))):
            rpc.header()
            with rpc.db:
                rpc.db.execute("UPDATE attempts SET raw_zlib=?", (zlib.compress(reply("modified")),))
            with self.assertRaisesRegex(ValueError, "damaged raw reply"):
                rpc.header()
            with rpc.db:
                rpc.db.execute("UPDATE requests SET params='[]'")
            with self.assertRaisesRegex(ValueError, "damaged request record"):
                rpc.header()

    def test_unsafe_host_methods_and_unpinned_blocks_are_rejected(self):
        for provider in [PUBLIC_RPC + "?key=example", "https://example.org", "https://name@eth.drpc.org"]:
            with self.assertRaisesRegex(ValueError, "public RPC"):
                Evidence(self.data, BLOCK, provider)
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post") as post:
            for method, params in [
                ("eth_sendRawTransaction", ["0x00"]), ("eth_getBalance", [ACCOUNT, "latest"]),
                ("eth_getBlockByNumber", ["0x12", False]), ("eth_getStorageAt", [ACCOUNT, "no", hex(BLOCK)]),
                ("eth_call", [{"to": ACCOUNT, "apiKey": "example"}, hex(BLOCK)]),
            ]:
                with self.subTest(method=method), self.assertRaises(ValueError):
                    rpc.call(method, params)
            post.assert_not_called()

    def test_inventory_rechecks_failed_attempts_and_chain_identity(self):
        limited = b"slow down\n"
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post", side_effect=[
            (429, "2", limited), (200, None, reply(HEADER)), (200, None, reply("0x1")),
        ]):
            rpc.header()
            rpc.call("eth_chainId", [])
            original = rpc.request_inventory()
        with Evidence(self.data, BLOCK, offline=True) as rpc:
            self.assertEqual(rpc.request_inventory(), original)
            self.assertEqual(original["http_status"], {"200": 2, "429": 1})
            self.assertEqual((original["attempts"], original["accepted"], original["requests"]), (3, 2, 2))
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post", side_effect=AssertionError("network")):
            for field, value in [("utc", "2001-01-01T00:00:00+00:00"), ("retry_after", "3")]:
                with self.subTest(field=field):
                    rpc.db.execute(f"UPDATE attempts SET {field}=? WHERE http_status=429", (value,))
                    self.assertNotEqual(rpc.request_inventory()["sha256"], original["sha256"])
                    rpc.db.rollback()
            rpc.db.execute("UPDATE attempts SET raw_zlib=? WHERE http_status=429", (zlib.compress(b"other"),))
            with self.assertRaisesRegex(ValueError, "damaged raw reply"):
                rpc.request_inventory()
            rpc.db.rollback()
            rpc.db.execute("DELETE FROM attempts WHERE http_status=429")
            with self.assertRaisesRegex(ValueError, "missing or reordered attempt"):
                rpc.request_inventory()
            rpc.db.rollback()
            wrong = reply("0x2")
            rpc.db.execute("UPDATE attempts SET raw_zlib=?,sha256=? WHERE rowid=3", (zlib.compress(wrong), digest(wrong)))
            with self.assertRaisesRegex(ValueError, "unexpected chain identity"):
                rpc.request_inventory()

    def test_forge_proxy_pins_latest_and_replies_with_the_clients_ids(self):
        with Evidence(self.data, BLOCK) as rpc, patch.object(rpc, "_post", return_value=(200, None, reply(HEADER))):
            rpc.header()
        with Evidence(self.data, BLOCK, offline=True) as rpc, rpc.endpoint() as url:
            batch = [
                {"jsonrpc": "2.0", "method": "eth_getBlockByNumber", "params": ["latest", False], "id": 91},
                {"jsonrpc": "2.0", "method": "eth_blockNumber", "params": [], "id": 92},
                {"jsonrpc": "2.0", "method": "eth_sendTransaction", "params": [], "id": 93},
            ]
            with urlopen(Request(url, json.dumps(batch).encode()), timeout=3) as response:
                headers, number, refused = json.load(response)
            self.assertEqual((headers["id"], headers["result"]), (91, HEADER))
            self.assertEqual((number["id"], number["result"]), (92, hex(BLOCK)))
            self.assertEqual(refused["id"], 93)
            self.assertIn("error", refused)


if __name__ == "__main__":
    unittest.main()
