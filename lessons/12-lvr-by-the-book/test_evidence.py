"""Hand-made HTTP replies for evidence recording, retries and replay."""

import hashlib
import http.client
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from evidence import Evidence, MissingEvidence, ProviderError, retry_delay


class Response(io.BytesIO):
    status = 200
    headers = {}


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.online = Evidence(self.data)
        self.offline = Evidence(self.data, offline=True)
        self.url = "https://archive.example/pair"

    def test_every_attempt_and_exact_body_replay(self):
        payload = {"jsonrpc": "2.0", "id": 9, "method": "eth_getLogs", "params": [{}]}
        throttled_body = b"please wait\r\n"
        raw = b'  {"result" : [ ], "id":9, "jsonrpc":"2.0" }\r\n'
        throttled = HTTPError(self.url, 429, "busy", {"Retry-After": "5"}, io.BytesIO(throttled_body))
        with (
            patch("evidence.open_request", side_effect=[throttled, Response(raw)]) as send,
            patch("evidence.time.sleep") as sleep,
        ):
            self.assertEqual(self.online.read(self.url, payload), raw)
            sleep.assert_called_once_with(5)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(json.loads(send.call_args.args[0].data), payload)
            self.assertEqual(self.online.network_attempts, 2)

        request_path, = self.data.rglob("request.json")
        self.assertEqual(json.loads(request_path.read_bytes()),
                         {"method": "POST", "provider_host": "archive.example",
                          "url": self.url, "payload": payload})
        for number, status, retry, body in ((1, 429, "5", throttled_body), (2, 200, None, raw)):
            attempt = request_path.parent / f"{number:04d}"
            saved = json.loads((attempt / "attempt.json").read_bytes())
            self.assertTrue(saved["complete"])
            self.assertEqual((saved["attempt"], saved["http_status"], saved["retry_after"]),
                             (number, status, retry))
            self.assertEqual(datetime.fromisoformat(saved["requested_at_utc"]).utcoffset(), timedelta(0))
            self.assertEqual((attempt / "reply.body").read_bytes(), body)
            self.assertEqual(saved["size_bytes"], len(body))
            self.assertEqual(saved["sha256"], hashlib.sha256(body).hexdigest())

        # Reordering object keys still describes exactly the same RPC request.
        with patch("evidence.open_request", side_effect=AssertionError("unexpected network access")):
            self.assertEqual(self.offline.read(self.url, dict(reversed(payload.items()))), raw)
            self.assertEqual(self.offline.network_attempts, 0)
            resumed = Evidence(self.data)
            self.assertEqual(resumed.read(self.url, payload), raw)
            self.assertEqual(resumed.network_attempts, 0)
            for url, request in (("https://other.example/pair", payload),
                                 (self.url, {**payload, "id": 10})):
                with self.subTest(url=url, request=request), self.assertRaises(MissingEvidence):
                    self.offline.read(url, request)
            (request_path.parent / "0002" / "reply.body").write_bytes(raw.replace(b"9", b"8"))
            with self.assertRaisesRegex(RuntimeError, "differs"):
                self.offline.read(self.url, payload)

    def test_get_query_and_offline_http_refusal(self):
        url = self.url + "?from=4&to=9"
        denied = HTTPError(url, 403, "forbidden", {}, io.BytesIO(b"range unavailable"))
        with patch("evidence.open_request", side_effect=denied) as send:
            with self.assertRaisesRegex(ProviderError, "403") as live:
                self.online.read(url)
            self.assertEqual(live.exception.status, 403)
            send.assert_called_once()
        request_path, = self.data.rglob("request.json")
        self.assertEqual(json.loads(request_path.read_bytes()),
                         {"method": "GET", "provider_host": "archive.example",
                          "url": url, "payload": None})
        with patch("evidence.open_request", side_effect=AssertionError("unexpected network access")):
            with self.assertRaises(ProviderError) as replay:
                self.offline.read(url)
            self.assertEqual(replay.exception.status, 403)
            with self.assertRaises(MissingEvidence):
                self.offline.read(self.url + "?from=4&to=8")

    def test_interrupted_transfer_keeps_partial_reply_and_resumes(self):
        class Truncated(Response):
            def read(self):
                raise http.client.IncompleteRead(b"partial", 5)

        with (
            patch("evidence.open_request", return_value=Truncated()),
            patch("evidence.time.sleep", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.online.read(self.url)
        request_path, = self.data.rglob("request.json")
        self.assertEqual((request_path.parent / "0001" / "reply.body").read_bytes(), b"partial")
        with self.assertRaises(ProviderError):
            self.offline.read(self.url)
        with patch("evidence.open_request", return_value=Response(b"restored")):
            self.assertEqual(self.online.read(self.url), b"restored")
        self.assertEqual(self.offline.read(self.url), b"restored")
        self.assertEqual((request_path.parent / "0002" / "reply.body").read_bytes(), b"restored")

    def test_interrupted_request_cannot_satisfy_offline_read(self):
        with patch("evidence.open_request", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.online.read(self.url)
        with self.assertRaises(MissingEvidence):
            self.offline.read(self.url)
        with patch("evidence.open_request", return_value=Response(b"complete")):
            self.assertEqual(self.online.read(self.url), b"complete")
        self.assertEqual(self.offline.read(self.url), b"complete")
        previous, current = sorted(self.data.rglob("attempt.json"))
        self.assertFalse(json.loads(previous.read_bytes())["complete"])
        self.assertEqual(json.loads(current.read_bytes())["attempt"], 2)

    def test_json_rpc_error_replays_and_an_online_resume_can_retry(self):
        payload = {"jsonrpc": "2.0", "method": "eth_getLogs", "id": 1, "params": [{}]}
        refused = b'{"id":1,"error":{"code":-32000}}'
        ok = b'{"id":1,"result":[]}'
        with patch("evidence.open_request", side_effect=[Response(refused), Response(ok)]) as send:
            self.assertEqual(self.online.read(self.url, payload), refused)
            self.assertEqual(self.offline.read(self.url, payload), refused)
            self.assertEqual(self.online.read(self.url, payload), ok)
            self.assertEqual(self.offline.read(self.url, payload), ok)
            self.assertEqual(send.call_count, 2)

    def test_retry_after_respects_backoff_and_http_dates(self):
        date = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, retry, delay in (
            ("120", 0, 0, 120), (date, 0, 0, 120), (date, 90.5, 0, 29.5),
            (date, 121, 0, 2), ("invalid date", 0, 2, 8),
        ):
            with self.subTest(header=header, now=now), patch("evidence.time.time", return_value=now):
                self.assertEqual(retry_delay(header, retry), delay)

    def test_resume_honors_the_rest_of_a_retry_after(self):
        limited = HTTPError(self.url, 429, "busy", {"Retry-After": "120"}, io.BytesIO(b"wait"))
        with (
            patch("evidence.open_request", side_effect=limited),
            patch("evidence.time.time", return_value=100),
            patch("evidence.time.sleep", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.online.read(self.url)
        with (
            patch("evidence.open_request", return_value=Response(b"ok")),
            patch("evidence.time.time", return_value=147),
            patch("evidence.time.sleep") as sleep,
        ):
            self.assertEqual(Evidence(self.data).read(self.url), b"ok")
            sleep.assert_called_once_with(73)

    def test_exhausted_connection_errors_have_no_http_status_or_body(self):
        with (
            patch("evidence.open_request", side_effect=ConnectionError("offline")),
            patch("evidence.time.sleep") as sleep,
            self.assertRaisesRegex(ProviderError, "offline"),
        ):
            self.online.read(self.url)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2, 4, 8, 16, 32])
        self.assertEqual(self.online.network_attempts, 6)
        with self.assertRaises(ProviderError) as replay:
            self.offline.read(self.url)
        self.assertIsNone(replay.exception.status)
        self.assertEqual(len(list(self.data.rglob("attempt.json"))), 6)
        self.assertEqual(list(self.data.rglob("reply.body")), [])


if __name__ == "__main__":
    unittest.main()
