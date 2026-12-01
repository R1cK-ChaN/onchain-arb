"""Rebuild the recording, including exceptions, from the actual archived HTTP bodies."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import mirror
from test_mirror import books, listing


class RawCaptureReplayTest(unittest.TestCase):
    def test_listing_scan_and_followups_are_rebuilt_without_the_derived_recording(self):
        scans = []
        matched = books("m0", 102, 102, "10")

        def provider(request):
            url = urlsplit(request.full_url)
            if url.path == "/markets":
                result = [listing("m0", acceptingOrders=False)]
                result.extend(listing(f"m{i}") for i in range(50))
            elif url.path == "/books":
                tokens = json.loads(request.data)
                if len(tokens) == 100:
                    scans.append(tokens)
                    pair = books("m0", 101, 101) if len(scans) == 1 else matched
                    result = list(pair.values())
                    if len(scans) == 3:
                        result[0] = dict(result[0], hash=" ")
                else:
                    result = list(matched.values())
            else:
                token, = parse_qs(url.query)["token_id"]
                result = next(book for book in matched.values() if book["asset_id"] == token)
            reply = io.BytesIO(json.dumps(result, indent=1).encode())
            reply.status, reply.headers = 200, {}
            return reply

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(mirror, "DATA", Path(folder)),
            patch("socket.getaddrinfo", side_effect=AssertionError("contacted DNS")),
            redirect_stderr(io.StringIO()),
        ):
            with (
                patch("http_archive.open_request", side_effect=provider) as requests,
                patch("capture.time.sleep"),
                patch.object(sys, "argv", ["mirror.py", "--duration", "0.000000001",
                             "--interval", "4", "--min-scans", "3", "--record", "sample.jsonl"]),
                redirect_stdout(io.StringIO()) as recorded,
            ):
                mirror.main()
            self.assertEqual(requests.call_count, 1 + 3 + 7 * 3)
            original = Path(folder, "sample.jsonl")
            rows = [json.loads(line) for line in original.read_bytes().splitlines()]
            self.assertEqual([row["type"] for row in rows],
                             ["header", "poll", "exception", "poll", "poll", "end"])
            self.assertEqual(len(rows[2]["rounds"]), 7)
            self.assertIn("Missing book depth or state", rows[4]["error"])
            self.assertEqual(len(scans), 3)
            original_bytes = original.read_bytes()
            original.unlink()

            with (
                patch("http_archive.open_request", side_effect=AssertionError("opened network")),
                patch("capture.time.sleep", side_effect=AssertionError("slept during replay")),
                patch.object(sys, "argv", ["mirror.py", "--offline", "sample.raw",
                                          "--write-jsonl", "rebuilt.jsonl"]),
                redirect_stdout(io.StringIO()) as rebuilt,
            ):
                mirror.main()
            self.assertEqual(Path(folder, "rebuilt.jsonl").read_bytes(), original_bytes)
            self.assertEqual(rebuilt.getvalue(), recorded.getvalue())
            raw = Path(folder, "sample.raw")
            manifest = raw / "session.json"
            session = json.loads(manifest.read_bytes())
            for timing, message in [
                ({"elapsed_ns": 0}, "before the last recorded reply"),
                ({"ended_utc": "2000-01-01T00:00:00Z"}, "before it started"),
                ({"started_utc": "2000-01-01T00:00:00"}, "UTC timestamp"),
            ]:
                with self.subTest(timing=timing):
                    modified = dict(session, timing=dict(session["timing"], **timing))
                    manifest.write_text(json.dumps(modified))
                    with self.assertRaisesRegex(ValueError, message):
                        mirror.replay_raw(raw)
            manifest.write_text(json.dumps(dict(session, complete_polls=0)))
            with self.assertRaisesRegex(ValueError, "partial recording"):
                mirror.replay_raw(raw)

    def test_interrupt_after_scan_during_its_followups_recovers_only_complete_polls(self):
        pair = books("m0", 101, 101)
        scans = 0

        def provider(request):
            nonlocal scans
            if urlsplit(request.full_url).path == "/markets":
                value = [listing(f"m{i}") for i in range(50)]
            elif request.data is not None and len(json.loads(request.data)) == 100:
                scans += 1
                value = [] if scans == 1 else list(pair.values())
            else:
                raise KeyboardInterrupt
            reply = io.BytesIO(json.dumps(value).encode())
            reply.status, reply.headers = 200, {}
            return reply

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("mirror.boot_fingerprint", return_value="original-boot"),
        ):
            path = Path(folder, "session.jsonl")
            with (
                patch("http_archive.open_request", side_effect=provider),
                patch("capture.time.sleep"),
                redirect_stderr(io.StringIO()),
                self.assertRaises(KeyboardInterrupt),
            ):
                mirror.record(path, mirror.session_parameters(0.000000001, 4, 3))
            raw = path.with_suffix(".raw")
            self.assertEqual(json.loads((raw / "session.json").read_bytes())["complete_polls"], 1)
            self.assertTrue((raw / "clob.polymarket.com/scan-2/request.json").is_file())
            with patch("http_archive.open_request", side_effect=AssertionError("opened network")):
                partial = mirror.replay_raw(raw)
            self.assertIsNone(partial["end"])
            self.assertEqual((partial["counts"]["polls"], partial["counts"]["requested"]), (1, 50))
            self.assertEqual(partial["events"], [])

            def current_books(request):
                self.assertEqual(urlsplit(request.full_url).path, "/books")
                self.assertEqual(len(json.loads(request.data)), 100)
                reply = io.BytesIO(b"[]")
                reply.status, reply.headers = 200, {}
                return reply

            with patch("mirror.boot_fingerprint", return_value="other-boot"):
                with self.assertRaisesRegex(ValueError, "original boot"):
                    mirror.resume(path)
            if sys.platform.startswith("linux"):
                with path.open("r+") as writer:
                    mirror.lock_recording(writer, writer=True)
                    with self.assertRaisesRegex(ValueError, "still writing"):
                        mirror.resume(path)
            before = (raw / "session.json").read_bytes()
            with (
                patch.object(mirror, "DATA", Path(folder)),
                patch.object(sys, "argv", ["mirror.py", "--resume", "session.jsonl"]),
                patch("http_archive.open_request", side_effect=current_books) as requests,
                patch("capture.time.sleep"),
                redirect_stderr(io.StringIO()),
                redirect_stdout(io.StringIO()) as online,
            ):
                mirror.main()
            self.assertEqual(requests.call_count, 2)
            self.assertEqual(before, (raw / "session.json").read_bytes())
            self.assertIn("1 completed poll)", online.getvalue())
            with (
                patch("http_archive.open_request", side_effect=AssertionError("opened network")),
                redirect_stdout(io.StringIO()) as replayed,
            ):
                resumed = mirror.replay_raw(Path(folder, "session-resumed.raw"))
                mirror.report(resumed)
            self.assertEqual(resumed["counts"]["polls"], 2)
            self.assertEqual(resumed["header"]["markets"], partial["header"]["markets"])
            self.assertGreaterEqual(resumed["header"]["continuation"]["gap_ns"], 0)
            self.assertEqual(replayed.getvalue(), online.getvalue())


if __name__ == "__main__":
    unittest.main()
