import gzip
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError

from evidence import Evidence, delay_for


class Response(io.BytesIO):
    def __init__(self, body, status=200, headers=None):
        super().__init__(body)
        self.status = status
        self.headers = headers or {}


class EvidenceTests(unittest.TestCase):
    url = "https://gamma-api.polymarket.com/events/42"

    def test_exact_body_and_retry_records_survive_file_only_replay(self):
        raw = gzip.compress(b'{  "id" : "42" }\n', mtime=1)
        headers = {"Retry-After": "7", "Set-Cookie": "test-cookie=should-not-be-kept"}
        limited = HTTPError(self.url, 429, "Too many requests", headers, io.BytesIO(b"busy\n"))
        response = Response(raw, headers={"Content-Encoding": "gzip"})
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch("urllib.request.OpenerDirector.open", side_effect=[limited, response]) as request:
                with mock.patch("time.sleep") as sleep:
                    online = Evidence(directory).request(self.url)
                    sleep.assert_called_once_with(7)
                    self.assertEqual(request.call_count, 2)
            record = next(Path(directory).rglob("request.json"))
            spec = json.loads(record.read_bytes())
            self.assertEqual(spec["request"], {"host": "gamma-api.polymarket.com", "method": "GET",
                                             "path": "/events/42", "query": ""})
            self.assertNotIn(b"test-cookie", record.read_bytes())
            self.assertEqual((record.parent / "0001.body").read_bytes(), b"busy\n")
            success = record.parent / "0002.body"
            self.assertEqual(success.read_bytes(), raw)
            self.assertEqual([(r["attempt"], r["status"], r["retryAfter"]) for r in spec["attempts"]],
                             [(1, 429, "7"), (2, 200, None)])
            self.assertEqual(online, ({"id": "42"}, spec["attempts"][-1]["receivedUtc"]))
            with mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("network")):
                self.assertEqual(Evidence(directory, offline=True).request(self.url), online)
                self.assertEqual(Evidence(directory).request(self.url), online)
                success.write_bytes(raw[:-1])
                with self.assertRaisesRegex(ValueError, "Changed HTTP body"):
                    Evidence(directory, offline=True).request(self.url)

    def test_body_write_failure_stops_before_using_the_reply(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch("urllib.request.OpenerDirector.open", return_value=Response(b'{"id": 42}')):
                with mock.patch("evidence.atomic_write", side_effect=OSError("disk full")):
                    with self.assertRaisesRegex(OSError, "disk full"):
                        Evidence(directory).request(self.url)
            self.assertFalse(list(Path(directory).rglob("request.json")))

    def test_missing_reply_and_credential_bearing_urls(self):
        with tempfile.TemporaryDirectory() as directory:
            with mock.patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("network")):
                saved = Evidence(directory, offline=True)
                with self.assertRaisesRegex(ValueError, "No successful"):
                    saved.request(self.url)
                for url in ("https://mock@rpc.example", "https://rpc.example/v2/mock",
                            "https://rpc.example?apiKey=mock"):
                    with self.subTest(url=url), self.assertRaises(ValueError):
                        saved.request(url, {"method": "eth_chainId", "params": []})

    def test_retry_after_seconds_and_http_dates(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, delay in (("120", 0, 120), (date, 0, 120), (date, 30, 90),
                                    (date, 130, 5), ("invalid", 0, 5), (None, 0, 5)):
            with self.subTest(header=header, now=now), mock.patch("time.time", return_value=now):
                self.assertEqual(delay_for(header, 0), delay)


if __name__ == "__main__":
    unittest.main()
