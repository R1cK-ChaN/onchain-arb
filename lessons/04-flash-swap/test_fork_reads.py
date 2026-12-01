import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import call, patch

from fork_reads import ForkReads, HEADER, PROVIDERS


BLOCK = 100
HOST = "ethereum-rpc.publicnode.com"
PROVIDER = PROVIDERS[0]
HEADER_PARAMS = [hex(BLOCK), False]
BLOCK_HEADER = {"hash": "0x" + "ab" * 32, "number": hex(BLOCK)}
# Include whitespace so that parsing and re-encoding this response would change the evidence.
RAW_HEADER = json.dumps({"id": 1, "jsonrpc": "2.0", "result": BLOCK_HEADER}, indent=4).encode() + b"\n"


class ForkReadsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "reads.sqlite"

    def open(self, *, offline=False, provider=PROVIDER):
        return ForkReads(self.path, BLOCK, provider, offline=offline)

    def test_preserves_raw_bytes_retry_metadata_and_offline_replay(self):
        with self.open() as reads, patch.object(reads, "_fetch", side_effect=[
            (429, "7", b"try later\r\n"), (200, None, RAW_HEADER),
        ]) as fetch, patch("fork_reads.time.sleep") as sleep:
            self.assertEqual(reads.read(HEADER, HEADER_PARAMS), BLOCK_HEADER)
            self.assertEqual(reads.read(HEADER, HEADER_PARAMS), BLOCK_HEADER)
            self.assertEqual(fetch.call_count, 2)
            sleep.assert_called_once_with(7)

        with patch("fork_reads.HTTPSConnection", side_effect=AssertionError("network")), self.open(offline=True) as saved:
            self.assertEqual(saved.verify(), 2)
            self.assertEqual(list(saved.items()), [(HEADER, HEADER_PARAMS, BLOCK_HEADER)])
            self.assertEqual(saved.read(HEADER, HEADER_PARAMS), BLOCK_HEADER)
            rows = saved.db.execute("SELECT * FROM attempts ORDER BY attempt").fetchall()
            for row in rows:
                self.assertEqual(row["host"], HOST)
                self.assertEqual(row["provider"], PROVIDER)
                self.assertEqual(row["method"], HEADER)
                self.assertEqual(json.loads(row["params"]), HEADER_PARAMS)
                self.assertTrue(row["utc"].endswith("+00:00"))
            self.assertEqual((rows[0]["http_status"], rows[0]["retry_after"], rows[0]["raw_reply"]),
                             (429, "7", b"try later\r\n"))
            self.assertEqual((rows[1]["http_status"], rows[1]["attempt"], rows[1]["raw_reply"]), (200, 2, RAW_HEADER))
            with self.assertRaisesRegex(ValueError, "missing saved"):
                saved.read("eth_getBalance", ["0x" + "ab" * 20, hex(BLOCK)])

        with self.open() as resumed, patch.object(resumed, "_fetch", side_effect=AssertionError("network")):
            self.assertEqual(resumed.read(HEADER, HEADER_PARAMS), BLOCK_HEADER)

    def test_cannot_substitute_other_provider_or_pin(self):
        with self.open() as reads, patch.object(reads, "_fetch", return_value=(200, None, RAW_HEADER)) as fetch:
            reads.read(HEADER, HEADER_PARAMS)
            for method, params in (("eth_sendRawTransaction", ["0x01"]), (HEADER, ["latest", False]),
                                   ("eth_getCode", ["0x" + "ab" * 20, hex(BLOCK + 1)])):
                with self.assertRaisesRegex(ValueError, "unsupported"):
                    reads.read(method, params)
            fetch.assert_called_once()
        with self.open(offline=True, provider=PROVIDERS[1]) as saved, self.assertRaisesRegex(ValueError, "missing"):
            saved.read(HEADER, HEADER_PARAMS)
        with self.assertRaisesRegex(ValueError, "public RPC URLs"):
            self.open(provider="https://eth.drpc.org/?token=example")

    def test_audits_every_providers_attempt_including_failed_http(self):
        with self.open() as reads, patch.object(reads, "_fetch", return_value=(403, None, b"forbidden\n")):
            with self.assertRaisesRegex(ValueError, "HTTP 403"):
                reads.read(HEADER, HEADER_PARAMS)
        with self.open(provider=PROVIDERS[2]) as other, patch.object(other, "_fetch", return_value=(200, None, RAW_HEADER)):
            other.read(HEADER, HEADER_PARAMS)
        with self.open(offline=True, provider=PROVIDERS[2]) as reads:
            self.assertEqual(reads.verify_all(), {HOST: 1, "eth.drpc.org": 1})
        for field, value, message in (
            ("raw_reply", b"forbidden", "digest"),
            ("utc", "2026-12-01T08:00:00+08:00", "UTC"),
            ("accepted", 1, "marked accepted"),
            ("http_status", 999, "HTTP response status"),
            ("http_status", None, "connection failure"),
        ):
            with self.subTest(field=field), self.open() as reads:
                try:
                    reads.db.execute(f"UPDATE attempts SET {field}=? WHERE provider=?", (value, PROVIDER))
                    with self.assertRaisesRegex(ValueError, message):
                        reads.verify_all()
                finally:
                    reads.db.rollback()
        with self.open() as reads:
            reads.db.execute("UPDATE attempts SET accepted=0 WHERE provider=?", (PROVIDERS[2],))
            with self.assertRaisesRegex(ValueError, "marked rejected"):
                reads.verify_all()

    def test_rejects_altered_success_or_bad_header(self):
        wrong = RAW_HEADER.replace(hex(BLOCK).encode(), hex(BLOCK + 1).encode())
        with self.open() as reads, patch.object(reads, "_fetch", side_effect=[
            (200, None, wrong), (200, None, RAW_HEADER),
        ]):
            with self.assertRaisesRegex(ValueError, "block header"):
                reads.read(HEADER, HEADER_PARAMS)
            self.assertEqual(reads.read(HEADER, HEADER_PARAMS), BLOCK_HEADER)
            with reads.db:
                reads.db.execute("UPDATE attempts SET raw_reply=? WHERE attempt=2", (wrong,))
        with self.open(offline=True) as saved, self.assertRaisesRegex(ValueError, "digest"):
            saved.verify()

    def test_missing_offline_database_is_never_created(self):
        with self.assertRaises(sqlite3.OperationalError), self.open(offline=True):
            self.fail("missing evidence accepted")
        self.assertFalse(self.path.exists())

    def test_drpc_backs_off_and_resumes_an_exhausted_request(self):
        with self.open(provider=PROVIDERS[2]) as reads, patch.object(reads, "_fetch", return_value=(429, None, b"busy")):
            self.assertEqual(reads.min_interval, 0.5)
            with patch("fork_reads.time.sleep") as sleep, self.assertRaisesRegex(ValueError, "HTTP 429"):
                reads.read(HEADER, HEADER_PARAMS)
            self.assertEqual(sleep.call_args_list, [call(2), call(4), call(8), call(16)])
        with self.open(provider=PROVIDERS[2]) as resumed, patch.object(resumed, "_fetch", return_value=(200, None, RAW_HEADER)):
            self.assertEqual(resumed.read(HEADER, HEADER_PARAMS), BLOCK_HEADER)
            self.assertEqual(resumed.verify_all(), {"eth.drpc.org": 6})


if __name__ == "__main__":
    unittest.main()
