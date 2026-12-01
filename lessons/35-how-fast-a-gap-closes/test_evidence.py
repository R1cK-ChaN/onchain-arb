"""Save exact HTTP bodies and replay provider, request, reply and retry checks."""

import io
import json
import unittest
import urllib.error
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from evidence import Evidence


URL = "https://primary.example"
CHAIN = ("eth_chainId", [])


class Reply(io.BytesIO):
    status = 200
    headers = {}


def reply(value):
    return Reply(json.dumps(value).encode())


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.online = Evidence(self.root, False)
        self.offline = Evidence(self.root, True)
        self.now = 0
        clock = patch("evidence.time.time", side_effect=lambda: self.now)
        sleep = patch("evidence.time.sleep", side_effect=self.advance)
        clock.start()
        self.sleep = sleep.start()
        self.addCleanup(clock.stop)
        self.addCleanup(sleep.stop)

    def advance(self, delay):
        self.now += delay

    def test_exact_bodies_and_429_replay_with_out_of_order_ids(self):
        calls = [CHAIN, ("eth_getBlockByNumber", ["finalized", False])]
        error_body = b"busy\r\n"
        limited = urllib.error.HTTPError(URL, 429, "busy", {"Retry-After": "7"}, io.BytesIO(error_body))
        success = b' [ {"id":2,"result":"b"}, {"id":1, "result": "a"} ]\r\n'
        with patch("evidence.urllib.request.urlopen", side_effect=[limited, Reply(success)]) as send:
            self.assertEqual(self.online.rpc(calls, URL), ["a", "b"])
        self.assertEqual(send.call_count, 2)
        self.sleep.assert_any_call(7)
        entries = sorted(self.root.rglob("request.json"))
        first, second = [json.loads(path.read_bytes()) for path in entries]
        self.assertEqual(first["request"], json.loads(send.call_args.args[0].data))
        self.assertEqual((first["provider_host"], first["attempt"], first["http_status"], first["retry_after"]),
                         ("primary.example", 1, 429, "7"))
        self.assertEqual((second["attempt"], second["http_status"], second["retry_after"]), (2, 200, None))
        self.assertEqual([p.with_name("reply.body").read_bytes() for p in entries], [error_body, success])
        with patch("evidence.urllib.request.urlopen", side_effect=AssertionError("network access")):
            self.assertEqual(self.online.rpc(calls, URL), self.offline.rpc(calls, URL))
            self.assertEqual((self.online.network_requests, self.offline.network_requests), (2, 0))
            for other_url, group, other_calls in (("https://secondary.example", "reads", calls),
                                                  (URL, "boundaries", calls), (URL, "reads", [CHAIN])):
                with self.subTest(other_url=other_url, group=group), self.assertRaises(FileNotFoundError):
                    self.offline.rpc(other_calls, other_url, group=group)
            second["requested_utc"] = first["received_utc"]
            entries[1].write_text(json.dumps(second))
            with self.assertRaisesRegex(ValueError, "retry delay"):
                self.offline.rpc(calls, URL)

    def test_rpc_validates_all_ids_before_errors_online_and_offline(self):
        limit = {"code": 429, "message": "rate limit"}
        for index, (responses, count) in enumerate((({"id": True, "result": "0x1"}, 1),
                                                  ({"id": 999, "error": limit}, 1),
                                                  ([{"id": 1, "error": limit}, {"id": 1, "result": "0x1"}], 2))):
            with self.subTest(responses=responses), patch("evidence.urllib.request.urlopen",
                    side_effect=[reply(responses)]) as send:
                for evidence in (self.online, self.offline):
                    with self.assertRaisesRegex(ValueError, "ID"):
                        evidence.rpc([CHAIN] * count, URL, group=f"case-{index}")
                self.assertEqual(send.call_count, 1)

    def test_retry_after_http_date(self):
        limited = urllib.error.HTTPError(URL, 429, "busy",
                                         {"Retry-After": "Thu, 01 Jan 1970 00:02:00 GMT"}, None)
        with patch("evidence.urllib.request.urlopen", side_effect=[limited, reply({"id": 1, "result": "0x1"})]):
            self.assertEqual(self.online.rpc([CHAIN], URL), ["0x1"])
        self.assertAlmostEqual(self.now, 120)
        self.assertEqual(self.offline.rpc([CHAIN], URL), ["0x1"])

    def test_rpc_limit_codes_and_messages(self):
        for code, message, retry in ((-32602, "invalid block 42901", False),
                                     (-32005, "Limit exceeded", True),
                                     (-32000, "HTTP 429", True)):
            bodies = [reply({"id": 1, "error": {"code": code, "message": message}}),
                      reply({"id": 1, "result": "0x1"})]
            with self.subTest(message=message), patch("evidence.urllib.request.urlopen", side_effect=bodies) as send:
                for evidence in (self.online, self.offline):
                    if retry:
                        self.assertEqual(evidence.rpc([CHAIN], URL, group=f"code{code}"), ["0x1"])
                    else:
                        with self.assertRaisesRegex(ValueError, message):
                            evidence.rpc([CHAIN], URL, group=f"code{code}")
                self.assertEqual(send.call_count, 2 if retry else 1)

    def test_interrupted_request_resumes_after_saved_transport_failure(self):
        with patch("evidence.urllib.request.urlopen", side_effect=[OSError("connection failed"), KeyboardInterrupt()]):
            with self.assertRaises(KeyboardInterrupt):
                self.online.rpc([CHAIN], URL)
        record, = self.root.rglob("request.json")
        failure = json.loads(record.read_bytes())
        self.assertIsNone(failure["http_status"])
        self.assertIn("connection failed", failure["transport_error"])
        self.assertEqual(record.with_name("reply.body").read_bytes(), b"")
        with self.assertRaisesRegex(FileNotFoundError, "online"):
            self.offline.rpc([CHAIN], URL)
        with patch("evidence.urllib.request.urlopen", return_value=reply({"id": 1, "result": "0x1"})) as send:
            self.assertEqual(Evidence(self.root, False).rpc([CHAIN], URL), ["0x1"])
            self.assertEqual(self.offline.rpc([CHAIN], URL), ["0x1"])
            self.assertEqual(send.call_count, 1)

    def test_replay_binds_request_and_body_to_record(self):
        with patch("evidence.urllib.request.urlopen", return_value=reply({"id": 1, "result": "0x1"})):
            self.online.rpc([CHAIN], URL)
        path, = self.root.rglob("request.json")
        record = json.loads(path.read_bytes())
        path.write_text(json.dumps({**record, "request": {"method": "other"}}))
        with self.assertRaisesRegex(ValueError, "request"):
            self.offline.rpc([CHAIN], URL)
        path.write_text(json.dumps(record))
        path.with_name("reply.body").write_bytes(b'{"id":1,"result":"other"}')
        with self.assertRaisesRegex(ValueError, "body"):
            self.offline.rpc([CHAIN], URL)


if __name__ == "__main__":
    unittest.main()
