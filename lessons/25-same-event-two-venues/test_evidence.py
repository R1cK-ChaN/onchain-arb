"""Exercise the HTTP journal, capture reconstruction and resume without the network."""

import gzip
import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

import capture
import evidence


def reply(raw, encoding=None):
    response = io.BytesIO(raw)
    response.status = 200
    response.headers = {"Content-Encoding": encoding} if encoding else {}
    return response


class EvidenceTest(unittest.TestCase):
    def test_binary_body_replays_with_its_original_http_encoding(self):
        url = "https://assets.kalshi.com/contract_terms/EXAMPLE.pdf"
        document = b"%PDF-1.4\n%\xff\xc0\x80\n"
        compressed = gzip.compress(document, mtime=1)
        with TemporaryDirectory() as tmp:
            with patch("evidence.open_request", return_value=reply(compressed, "gzip")):
                live = evidence.Evidence(tmp).read(url, as_bytes=True)
            self.assertEqual(live["data"], document)
            wire_path, = Path(tmp).rglob("*.body.gz")
            self.assertEqual(gzip.decompress(wire_path.read_bytes()), compressed)
            with patch("evidence.open_request", side_effect=AssertionError("unexpected network access")):
                self.assertEqual(evidence.Evidence(tmp, offline=True).read(url, as_bytes=True), live)

    def test_records_wire_bytes_and_retry_then_checks_both_bodies_offline(self):
        url = capture.BOOKS
        body = [{"token_id": "123"}]
        first = b"too many requests\n"
        second = gzip.compress(b'[ { "size": 11.900 } ]\n', mtime=10)
        error = HTTPError(url, 429, "", {"Retry-After": "10", "Set-Cookie": "synthetic-cookie"}, io.BytesIO(first))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with (patch("evidence.open_request", side_effect=[error, reply(second, "gzip")]) as send,
                  patch("time.sleep") as sleep):
                live = evidence.Evidence(root).read(url, body, slot="first")
            sleep.assert_called_once_with(10)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(live["data"], [{"size": "11.900"}])
            journal_path, = root.rglob("request.json")
            record = json.loads(journal_path.read_bytes())
            self.assertEqual(record["request"], {"provider": "clob.polymarket.com", "method": "POST", "url": url,
                                                  "body": body, "slot": "first"})
            for attempt, status, retry, raw in zip(record["attempts"], [429, 200], ["10", None], [first, second]):
                self.assertEqual((attempt["status"], attempt["retry_after"]), (status, retry))
                self.assertTrue(attempt["start"].endswith("Z") and attempt["end"].endswith("Z"))
                self.assertEqual(attempt["sha256"], hashlib.sha256(raw).hexdigest())
                path = journal_path.parent / f"attempt-{attempt['attempt']:03}.body.gz"
                self.assertEqual(gzip.decompress(path.read_bytes()), raw)
            self.assertNotIn(b"synthetic-cookie", journal_path.read_bytes())
            with patch("evidence.open_request", side_effect=AssertionError("unexpected network access")):
                offline = evidence.Evidence(root, offline=True)
                self.assertEqual(offline.read(url, body, slot="first"), live)
                with self.assertRaises(evidence.MissingEvidence):
                    offline.read(url, body, slot="second")
                (journal_path.parent / "attempt-001.body.gz").write_bytes(gzip.compress(b"wrong"))
                with self.assertRaisesRegex(evidence.MissingEvidence, "digest mismatch"):
                    offline.read(url, body, slot="first")

    def test_failure_and_permitted_404_replay_without_a_request(self):
        url = capture.KALSHI + "/events/MISSING"
        error = HTTPError(url, 404, "", {}, io.BytesIO(b'{"error":"gone"}'))
        with TemporaryDirectory() as tmp:
            with patch("evidence.open_request", side_effect=error):
                live = evidence.Evidence(tmp).read(url, allow_missing=True)
            with patch("evidence.open_request", side_effect=AssertionError("unexpected network access")):
                offline = evidence.Evidence(tmp, offline=True)
                self.assertIsNone(live["data"])
                self.assertEqual(offline.read(url, allow_missing=True), live)
                with self.assertRaisesRegex(evidence.Unavailable, "HTTP 404"):
                    offline.read(url)

    def test_run_rebuilds_every_derived_file_and_preserves_sample_times_on_resume(self):
        market = {"id": "1", "active": True, "closed": False, "acceptingOrders": True,
                  "version": "v2", "positionIds": ["123", "456"], "events": [{"id": "7"}]}
        pair = {"name": "Synthetic", "gamma_id": "1", "kalshi_ticker": "TEST-26-A"}
        event = {"event": {"series_ticker": "TEST"}, "markets": [{"ticker": "TEST-26-A", "status": "active"}]}
        wire = [[market], event, {"series": {}}, [], [], ["first"], {"orderbooks": []},
                ["second"], {"orderbooks": []}]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / "data" / "example"
            (root / "pairs.json").write_text(json.dumps([pair]))
            # Interrupt with one half of the first sample already saved.
            with (patch.object(capture, "ROOT", root),
                  patch("evidence.open_request", side_effect=[reply(json.dumps(row).encode()) for row in wire[:6]]
                        + [KeyboardInterrupt]), self.assertRaises(KeyboardInterrupt)):
                capture.run_capture(directory, samples=2, interval=20, quiet=True)
            with (patch("evidence.open_request", side_effect=[reply(json.dumps(row).encode()) for row in wire[6:]])
                  as resumed, patch("time.sleep"), redirect_stdout(io.StringIO()) as live):
                capture.run_capture(directory, samples=2, interval=20)
            self.assertEqual(resumed.call_count, 3)
            files = {path: path.read_bytes() for path in directory.glob("*.json.gz")}
            self.assertEqual(set(path.name for path in files),
                             {"metadata.json.gz", "clarifications.json.gz", "sample-001.json.gz", "sample-002.json.gz"})
            for path in files:
                path.unlink()
            with (patch("evidence.open_request", side_effect=AssertionError("unexpected network access")),
                  patch("time.sleep", side_effect=AssertionError("unexpected replay delay")),
                  redirect_stdout(io.StringIO()) as replay):
                capture.run_capture(directory, offline=True)
            self.assertEqual(replay.getvalue(), live.getvalue())
            self.assertEqual({path: path.read_bytes() for path in files}, files)
            sample = json.loads(gzip.decompress(files[directory / "sample-001.json.gz"]))
            poly_record, = [record for path in directory.rglob("request.json")
                            if (record := json.loads(path.read_bytes()))["request"]["slot"] == "sample-001"
                            and record["request"]["provider"] == "clob.polymarket.com"]
            self.assertEqual(sample["poly"]["start"], poly_record["attempts"][0]["start"])
            with self.assertRaisesRegex(ValueError, "Saved samples is 2"):
                capture.run_capture(directory, samples=5, interval=20)

    def test_missing_gamma_ids_are_reread_in_one_closed_batch(self):
        pairs = [{"gamma_id": str(i), "kalshi_ticker": f"TEST-{i}"} for i in range(1, 4)]
        payloads = [[{"id": "1"}], [{"id": "2"}, {"id": "3"}], None]
        reads = []
        def read(url, **kwargs):
            reads.append(url)
            return {"start": "start", "end": "end", "data": payloads[len(reads) - 1]}

        metadata = capture.fetch_metadata(pairs, read)
        self.assertEqual(len(reads), 3)
        self.assertTrue(reads[1].endswith("?id=2&id=3&closed=true"))
        self.assertEqual(metadata["gamma"]["data"], [{"id": "1"}, {"id": "2"}, {"id": "3"}])


if __name__ == "__main__":
    unittest.main()
