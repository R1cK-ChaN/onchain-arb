import gzip
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

from rpc_evidence import RpcEvidence, sha256


def response(request_id=1, *, raw=None, **fields):
    if raw is None:
        raw = json.dumps({"jsonrpc": "2.0", "id": request_id, **fields}).encode()
    result = io.BytesIO(raw)
    result.status = 200
    result.headers = {}
    return result


class ArchiveEvidence(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.url = "https://example.org"
        self.archive = RpcEvidence(self.directory, self.url)

    def offline(self):
        return RpcEvidence(self.directory, self.archive.provider, offline=True)

    def test_every_body_and_attempt_survives_offline_replay(self):
        raw = b'{\n "result": "0x1", "id": 1, "jsonrpc": "2.0" }\n'
        limited = HTTPError("", 429, "", {"Retry-After": "2"}, io.BytesIO(b"Please wait\n"))
        with patch.object(self.archive.opener, "open", side_effect=[limited, response(raw=raw)]), \
             patch("rpc_evidence.time.sleep") as sleep:
            self.assertEqual(self.archive.call("eth_chainId", []), "0x1")
            self.assertEqual(self.archive.network_requests, 2)
            sleep.assert_called_once_with(2)
        self.assertEqual(self.offline().call("eth_chainId", []), "0x1")
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        self.assertEqual(record["provider"]["host"], "example.org")
        self.assertEqual(record["request"], {"method": "eth_chainId", "params": [], "jsonrpc": "2.0", "id": 1})
        self.assertTrue(record["complete"])
        first, second = record["attempts"]
        self.assertEqual((first["number"], first["http_status"], first["retry_after"]), (1, 429, "2"))
        self.assertEqual((second["number"], second["http_status"], second["retry_after"]), (2, 200, None))
        for attempt, expected in ((first, b"Please wait\n"), (second, raw)):
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
            self.assertEqual(gzip.decompress((path.parent / attempt["body"]).read_bytes()), expected)
        # A corrupted envelope goes through the same checks on replay even with a valid checksum.
        bad = raw.replace(b'"id": 1', b'"id": 7')
        (path.parent / second["body"]).write_bytes(gzip.compress(bad))
        second["body_sha256"] = sha256(bad)
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(RuntimeError, "ID"):
            self.offline().call("eth_chainId", [])

    def test_http_429_retries_after_the_requested_delay(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        cases = [
            ("120", 0, 120), ("120 ", 0, 120), (date, 0, 120), (date, 30, 90),
            ("Thu Jan  1 00:02:00 1970", 0, 120), (date, 121, 1), ("invalid", 0, 1),
        ]
        for index, (header, now, wait) in enumerate(cases):
            limited = HTTPError("", 429, "", {"Retry-After": header}, io.BytesIO(b"limited"))
            with self.subTest(header=header, now=now), \
                 patch.object(self.archive.opener, "open", side_effect=[limited, response(result="0x1")]), \
                 patch("rpc_evidence.time.time", return_value=now), patch("rpc_evidence.time.sleep") as sleep:
                self.assertEqual(self.archive.call("eth_chainId", [], slot=str(index)), "0x1")
                sleep.assert_called_once_with(wait)

    def test_rejects_wrong_response_id(self):
        for invalid in (999, "1", True):
            with self.subTest(invalid=invalid), \
                 patch.object(self.archive.opener, "open", return_value=response(invalid, result="0x1")):
                with self.assertRaisesRegex(RuntimeError, "ID"):
                    self.archive.call("eth_chainId", [])

    def test_rpc_rate_limit_retries(self):
        for index, error in enumerate(({"code": 429}, {"code": -32005, "message": "Rate limit exceeded"},
                                       {"code": -32000, "message": "Too many requests"})):
            replies = [response(error=error), response(result="0x1")]
            with self.subTest(error=error), patch.object(self.archive.opener, "open", side_effect=replies), \
                 patch("rpc_evidence.time.sleep") as sleep:
                self.assertEqual(self.archive.call("eth_chainId", [], slot=str(index)), "0x1")
                sleep.assert_called_once_with(1)

    def test_rpc_rate_limit_stops_after_five_attempts(self):
        replies = [response(error={"code": 429}) for _ in range(5)]
        with patch.object(self.archive.opener, "open", side_effect=replies), patch("rpc_evidence.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "429"):
                self.archive.call("eth_chainId", [])
        self.assertEqual(sleep.call_args_list, [call(1), call(2), call(4), call(8)])
        with self.assertRaisesRegex(FileNotFoundError, "Missing raw"):
            self.offline().call("eth_chainId", [])
        self.assertEqual(len(list(self.directory.rglob("*.body.gz"))), 5)

    def test_other_rpc_errors_stop_immediately(self):
        failure = response(error={"code": -32000, "message": "execution reverted", "data": "0x4290"})
        with patch.object(self.archive.opener, "open", side_effect=[failure]) as open_url, \
             patch("rpc_evidence.time.sleep") as sleep:
            with self.assertRaisesRegex(RuntimeError, "execution reverted"):
                self.archive.call("eth_chainId", [])
            open_url.assert_called_once()
            sleep.assert_not_called()

    def test_resume_reuses_only_the_matching_provider_and_request(self):
        with patch.object(self.archive.opener, "open", return_value=response(result="0x1")):
            self.archive.call("eth_chainId", [])
        resumed = RpcEvidence(self.directory, self.url)
        with patch.object(resumed.opener, "open", side_effect=AssertionError("cached")):
            self.assertEqual(resumed.call("eth_chainId", []), "0x1")
        for url, params in ((self.url, [123]), (self.url + "/archive", []), ("https://other.org", [])):
            with self.subTest(url=url, params=params), self.assertRaises(FileNotFoundError):
                RpcEvidence(self.directory, url, offline=True).call("eth_chainId", params)
        path, = self.directory.rglob("request.json")
        record = json.loads(path.read_bytes())
        record["request"]["params"] = [42]
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "request differs"):
            self.offline().call("eth_chainId", [])

    def test_interrupted_body_is_retained_and_a_new_run_resumes(self):
        partial = b'{"jsonrpc":'
        truncated = response()
        truncated.headers["Set-Cookie"] = "synthetic-marker"
        with patch.object(truncated, "read", side_effect=IncompleteRead(partial, 32)), \
             patch.object(self.archive.opener, "open", return_value=truncated):
            with self.assertRaises(IncompleteRead):
                self.archive.call("eth_chainId", [])
        path, = self.directory.rglob("request.json")
        self.assertNotIn(b"synthetic-marker", path.read_bytes())
        record = json.loads(path.read_bytes())
        self.assertFalse(record["complete"])
        attempt, = record["attempts"]
        self.assertEqual((attempt["http_status"], attempt["transport_error"]), (200, "IncompleteRead"))
        self.assertEqual(gzip.decompress((path.parent / attempt["body"]).read_bytes()), partial)
        with self.assertRaises(FileNotFoundError):
            self.offline().call("eth_chainId", [])
        with patch.object(self.archive.opener, "open", return_value=response(result="0x1")):
            self.assertEqual(self.archive.call("eth_chainId", []), "0x1")
        self.assertEqual(len(list(self.directory.rglob("request.json"))), 2)
        self.assertEqual(self.offline().call("eth_chainId", []), "0x1")


if __name__ == "__main__":
    unittest.main()
