"""Exercise the public collector with small HTTP bodies made for this test."""

import gzip
import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import book_evidence
import collect_books
import fee_band
from test_fee_band import event, market


def reply(raw, headers=None):
    response = io.BytesIO(raw)
    response.headers = headers or {}
    response.status = 200
    return response


def cli(*arguments):
    result = io.StringIO()
    with patch.object(sys, "argv", ["fee_band.py", *arguments]), \
            redirect_stdout(result), redirect_stderr(io.StringIO()):
        fee_band.main()
    return result.getvalue()


class EvidenceTest(unittest.TestCase):
    def test_saves_exact_bytes_and_metadata_for_failed_and_successful_attempts(self):
        url = collect_books.BOOKS_URL
        payload = [{"token_id": "12"}]
        refused = b"not yet\r\n"
        raw = gzip.compress(b'[ 1.23 ]\n', mtime=123)
        limited = HTTPError(url, 429, "slow", {"Retry-After": "7"}, io.BytesIO(refused))
        with tempfile.TemporaryDirectory() as tmp:
            archive = book_evidence.Evidence(tmp)
            with patch.object(book_evidence, "open_request", side_effect=[
                limited, reply(raw, {"Content-Encoding": "gzip", "Set-Cookie": "unused=test"}),
            ]), patch.object(book_evidence.time, "sleep") as sleep:
                self.assertEqual(archive.request_json("poll-0", url, payload), ["1.23"])
            sleep.assert_called_once_with(7)
            folder = Path(tmp) / "raw" / "clob.polymarket.com" / "poll-0"
            record = json.loads((folder / "request.json").read_bytes())
            self.assertEqual(record["request"], {
                "provider": "clob.polymarket.com", "method": "POST", "url": url, "body": payload,
            })
            self.assertTrue(record["complete"])
            self.assertNotIn("unused=test", json.dumps(record))
            attempts = record["attempts"]
            self.assertEqual([a["http_status"] for a in attempts], [429, 200])
            self.assertEqual([a["retry_after"] for a in attempts], ["7", None])
            for number, (attempt, expected) in enumerate(zip(attempts, (refused, raw)), 1):
                self.assertEqual(attempt["attempt"], number)
                self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
                self.assertEqual(attempt["sha256"], hashlib.sha256(expected).hexdigest())
                self.assertEqual(gzip.decompress((folder / f"attempt-{number:03d}.body.gz").read_bytes()), expected)
            offline = book_evidence.Evidence(tmp, offline=True)
            with patch.object(book_evidence, "open_request", side_effect=AssertionError("network access")):
                self.assertEqual(offline.request_json("poll-0", url, payload), ["1.23"])
                self.assertEqual(offline.last_read_ms, archive.last_read_ms)
                with self.assertRaisesRegex(ValueError, "identity differs"):
                    offline.request_json("poll-0", url, [{"token_id": "32"}])
                with self.assertRaisesRegex(ValueError, "Missing or incomplete"):
                    offline.request_json("poll-1", url, payload)
                (folder / "attempt-001.body.gz").write_bytes(gzip.compress(b"tampered"))
                with self.assertRaisesRegex(ValueError, "digest differs"):
                    offline.request_json("poll-0", url, payload)

    def test_resuming_discovery_retries_an_exhausted_page_and_keeps_its_attempts(self):
        page = json.dumps([event([market(11), market(13)])]).encode()
        refused = [HTTPError(collect_books.EVENTS_URL, 429, "slow", {"Retry-After": "12"},
                             io.BytesIO(f"busy {i}".encode())) for i in range(4)]
        with tempfile.TemporaryDirectory() as directory, patch.object(fee_band, "DATA", Path(directory)), \
                patch.object(book_evidence.time, "sleep") as sleep:
            with patch.object(book_evidence, "open_request", side_effect=refused), self.assertRaises(SystemExit):
                cli("--record", "interrupted.jsonl", "--events", "1", "--duration", "0")
            archive = Path(directory) / "interrupted.jsonl.evidence"
            folder = archive / "raw" / "gamma-api.polymarket.com" / "discovery-0000"
            with fee_band.writer_lock(archive), self.assertRaises(SystemExit):
                cli("--resume", "interrupted.jsonl")
            with patch.object(book_evidence, "open_request", side_effect=[reply(page), reply(b"[]")]) as send:
                resumed = cli("--resume", "interrupted.jsonl")
            self.assertEqual(send.call_count, 2)
            self.assertGreater(sleep.call_args.args[0], 10)
            attempts = json.loads((folder / "request.json").read_bytes())["attempts"]
            self.assertEqual([a["http_status"] for a in attempts], [429, 429, 429, 429, 200])
            for i in range(4):
                self.assertEqual(gzip.decompress((folder / f"attempt-{i+1:03d}.body.gz").read_bytes()),
                                 f"busy {i}".encode())
            with patch.object(book_evidence, "open_request", side_effect=AssertionError("network access")):
                self.assertEqual(resumed, cli("--offline", "interrupted.jsonl"))

    def test_completed_failed_book_requests_remain_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            refused = [HTTPError(collect_books.BOOKS_URL, 503, "busy", {}, io.BytesIO(b"later")) for _ in range(4)]
            archive = book_evidence.Evidence(tmp)
            with patch.object(book_evidence, "open_request", side_effect=refused), \
                    patch.object(book_evidence.time, "sleep"), self.assertRaises(book_evidence.Unavailable):
                archive.request_json("poll-0", collect_books.BOOKS_URL, [{"token_id": "2"}])
            with patch.object(book_evidence, "open_request", side_effect=AssertionError("network access")), \
                    self.assertRaisesRegex(book_evidence.Unavailable, "503"):
                archive.request_json("poll-0", collect_books.BOOKS_URL, [{"token_id": "2"}])

    def test_cli_rebuilds_discovery_and_distinct_reads_of_identical_requests_without_jsonl(self):
        def page():
            return json.dumps([event([market(11), market(13)])]).encode()

        def books(stamp):
            return json.dumps([
                {"asset_id": token, "hash": str(stamp), "timestamp": stamp,
                 "bids": [{"size": "3", "price": "0.42"}], "asks": []}
                for token in ("11", "13")
            ]).encode()

        with tempfile.TemporaryDirectory() as directory, patch.object(fee_band, "DATA", Path(directory)):
            data = Path(directory)
            # Obsolete discovery files can coexist with a named raw recording.
            (data / "gamma-100-0.json.gz").write_bytes(b"legacy cache")
            with patch.object(book_evidence, "open_request", side_effect=[
                reply(page()), reply(books(1000)), reply(books(2000)),
            ]) as send, patch.object(fee_band.time, "sleep"):
                online = cli("--record", "sample.jsonl", "--events", "1", "--duration", "1", "--interval", "1")
            self.assertEqual(send.call_count, 3)
            self.assertEqual(send.call_args_list[1].args[0].data, send.call_args_list[2].args[0].data)
            original_path = data / "sample.jsonl"
            original = original_path.read_bytes()
            _, first, second = map(json.loads, original.splitlines())
            self.assertEqual((first["books"]["11"]["hash"], second["books"]["11"]["hash"]), ("1000", "2000"))
            original_path.unlink()
            with patch.object(book_evidence, "open_request", side_effect=AssertionError("network access")), \
                    patch.object(fee_band.time, "sleep", side_effect=AssertionError("sleeping offline")):
                other = data / "another-sample.jsonl"
                other.write_bytes(b"a different recording")
                with self.assertRaises(SystemExit):
                    cli("--offline", "sample.jsonl", "--write-jsonl", other.name)
                self.assertEqual(other.read_bytes(), b"a different recording")
                offline = cli("--offline", "sample.jsonl", "--write-jsonl", "rebuilt.jsonl")
                self.assertEqual(offline, online)
                self.assertEqual((data / "rebuilt.jsonl").read_bytes(), original)
                folder = data / "sample.jsonl.evidence" / "raw" / "clob.polymarket.com" / "poll-0001-1-batch-000"
                (folder / "attempt-001.body.gz").unlink()
                with self.assertRaises(SystemExit) as error:
                    cli("--offline", "sample.jsonl")
                self.assertNotEqual(error.exception.code, 0)

    def test_resume_uses_saved_discovery_and_finishes_after_a_book_request_was_interrupted(self):
        page = json.dumps([event([market(11), market(13)])]).encode()
        raw = b'[{"asset_id":"11","hash":"first","timestamp":"9","bids":[],"asks":[]}]'
        updated = raw.replace(b"first", b"second")
        with tempfile.TemporaryDirectory() as directory, patch.object(fee_band, "DATA", Path(directory)), \
                patch.object(fee_band.time, "sleep"):
            with patch.object(book_evidence, "open_request", side_effect=[
                reply(page), reply(raw), KeyboardInterrupt(),
            ]), self.assertRaises(KeyboardInterrupt):
                cli("--record", "partial.jsonl", "--events", "1", "--duration", "30", "--interval", "30")
            path = Path(directory) / "partial.jsonl"
            before = path.read_bytes()
            with patch.object(book_evidence, "open_request", return_value=reply(updated)) as send:
                report = cli("--resume", "partial.jsonl")
            self.assertEqual(send.call_count, 1)
            self.assertTrue(path.read_bytes().startswith(before))
            _, _, second = map(json.loads, path.read_bytes().splitlines())
            self.assertEqual(second["books"]["11"]["hash"], "second")
            with patch.object(book_evidence, "open_request", side_effect=AssertionError("network access")):
                self.assertEqual(report, cli("--offline", "partial.jsonl"))


if __name__ == "__main__":
    unittest.main()
