"""Exercise the CLI with small HTTP replies and a temporary evidence directory."""

import fcntl
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from evidence import MissingEvidence
from test_metadata import listing
from test_yes_no import NO, YES
from yes_no import main


def response(rows):
    raw = io.BytesIO(json.dumps(rows, indent=1).encode() + b"\n")
    raw.status = 200
    raw.headers = {}
    return raw


def cli(*arguments):
    output = io.StringIO()
    with patch("sys.argv", ["yes_no.py", "--run", "window", *arguments]), redirect_stdout(output):
        main()
    return output.getvalue()


class ReplayTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.enterContext(patch("yes_no.DATA", self.data))
        network = patch("socket.socket.connect", side_effect=AssertionError("network access"))
        self.enterContext(network)
        self.settings = ("--markets", "1", "--polls", "2", "--interval", "0.000001")
        self.market = listing("condition")
        self.books = [
            dict(YES, asset_id="21", hash="yes", timestamp="100"),
            dict(NO, asset_id="22", hash="no", timestamp="100"),
        ]

    def record(self):
        replies = [response([self.market]), response(self.books), response(self.books)]
        with patch("evidence.open_request", side_effect=replies) as transport:
            online = cli(*self.settings)
        self.assertEqual(transport.call_count, 3)
        return online

    def test_offline_rebuilds_same_report_even_with_unrelated_old_files(self):
        online = self.record()
        (self.data / "books-1.json").write_text("junk")
        (self.data / "window" / "books-1.json").write_text("junk")
        with (
            patch("evidence.open_request", side_effect=AssertionError("network access")),
            patch("yes_no.time.sleep", side_effect=AssertionError("offline poll delay")),
        ):
            offline = cli("--offline")
        self.assertEqual(online, offline)
        self.assertIn("holds at every price level in 2 of 2", offline)
        self.assertRegex(offline, r"measured\s+2  \(1 distinct pair states\)")
        self.assertNotIn(str(self.data), offline)

    def test_interrupted_final_poll_can_only_be_filled_by_an_online_resume(self):
        replies = [response([self.market]), response(self.books), KeyboardInterrupt()]
        with (
            patch("evidence.open_request", side_effect=replies),
            self.assertRaises(KeyboardInterrupt),
        ):
            cli(*self.settings)
        with (
            patch("evidence.open_request", side_effect=AssertionError("network access")),
            self.assertRaisesRegex(MissingEvidence, "books-0002"),
        ):
            cli("--offline")

        with patch("evidence.open_request", return_value=response(self.books)) as resume:
            resumed = cli()
        resume.assert_called_once()
        self.assertEqual(resumed, cli("--offline"))
        self.assertIn("Largest gap between book request starts:", resumed)

    def test_changed_sampling_parameters_fail_before_reading_replies(self):
        self.record()
        for offline in ((), ("--offline",)):
            for option, value in (("--polls", "1"), ("--interval", "4"), ("--markets", "2")):
                with (
                    self.subTest(option=option, offline=offline),
                    patch("yes_no.Evidence", side_effect=AssertionError("read evidence")),
                    redirect_stderr(io.StringIO()) as errors,
                    self.assertRaises(SystemExit),
                ):
                    cli(*offline, option, value)
                self.assertIn(f"{option} conflicts with", errors.getvalue())

    def test_missing_or_mismatched_book_requests_fail_offline(self):
        self.record()
        directory = self.data / "window/raw/clob.polymarket.com/books-0002"
        manifest = directory / "request.json"
        record = json.loads(manifest.read_bytes())
        record["request"]["body"][0]["token_id"] = "999"
        manifest.write_text(json.dumps(record))
        with self.assertRaisesRegex(MissingEvidence, "identity"):
            cli("--offline")
        manifest.unlink()
        with self.assertRaisesRegex(MissingEvidence, "books-0002"):
            cli("--offline")

    def test_online_resume_cannot_replace_a_missing_historical_request(self):
        self.record()
        raw = self.data / "window" / "raw"
        with patch("evidence.open_request", side_effect=AssertionError("network access")):
            for host, key in (
                ("clob.polymarket.com", "books-0001"),
                ("gamma-api.polymarket.com", "markets-0"),
            ):
                manifest = raw / host / key / "request.json"
                manifest.unlink()
                with self.subTest(key=key), self.assertRaisesRegex(MissingEvidence, key):
                    cli()

    def test_an_active_writer_excludes_a_second_collector(self):
        directory = self.data / "window"
        directory.mkdir()
        handle = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
        self.addCleanup(os.close, handle)
        fcntl.flock(handle, fcntl.LOCK_EX)
        with (
            patch("evidence.open_request", side_effect=AssertionError("network access")),
            redirect_stderr(io.StringIO()) as errors,
            self.assertRaises(SystemExit),
        ):
            cli(*self.settings)
        self.assertIn("Another process", errors.getvalue())
        self.assertEqual(list(directory.iterdir()), [])
