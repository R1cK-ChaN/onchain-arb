"""Check the saved wire bytes, retries, provider identity and offline replay."""

import gzip
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from evidence import Evidence


def response(body, status=200, **headers):
    output = io.BytesIO(body)
    output.status = status
    output.headers = headers
    return output


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)
        self.url = "https://rpc.example.invalid/base"
        self.calls = [("eth_getCode", ["0xaa", "0x10"]), ("eth_getCode", ["0xbb", "0x10"])]
        self.live = Evidence(self.url, self.data)
        self.offline = Evidence(self.url, self.data, offline=True)
        self.open = self.enter_patch("evidence.open_request")
        self.sleep = self.enter_patch("evidence.time.sleep")

    def enter_patch(self, name):
        context = patch(name)
        self.addCleanup(context.stop)
        return context.start()

    def test_preserves_raw_bodies_and_request_details_and_reorders_batch(self):
        wire = gzip.compress(b' [ {"jsonrpc":"2.0","id":2,"result":"0xbb"},\n'
                             b'{"jsonrpc":"2.0","id":1,"result":"0xaa"} ]  ')
        throttled_body = b"retry later\n"
        throttled = urllib.error.HTTPError(self.url, 429, "", {"Retry-After": "7"}, io.BytesIO(throttled_body))
        self.open.side_effect = [throttled, response(wire, **{"Content-Encoding": "gzip"})]
        self.assertEqual(self.live.request(self.calls), ["0xaa", "0xbb"])
        self.sleep.assert_any_call(7)
        self.assertEqual(self.live.network_requests, 2)

        path, = self.data.rglob("request.json")
        record = json.loads(path.read_bytes())
        self.assertEqual(record["provider"], "rpc.example.invalid")
        self.assertNotIn(self.url, path.read_text())
        sent = self.open.call_args.args[0]
        self.assertEqual(record["request"], json.loads(sent.data))
        self.assertEqual(record["request"][1], {"jsonrpc": "2.0", "id": 2,
                                                "method": "eth_getCode", "params": ["0xbb", "0x10"]})
        attempts = record["attempts"]
        self.assertTrue(record["complete"])
        self.assertEqual([(a["number"], a["http_status"], a["retry_after"]) for a in attempts],
                         [(1, 429, "7"), (2, 200, None)])
        for attempt in attempts:
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
        self.assertEqual(gzip.decompress((path.parent / "1.body.gz").read_bytes()), throttled_body)
        self.assertEqual(gzip.decompress((path.parent / "2.body.gz").read_bytes()), wire)

        self.open.side_effect = AssertionError("unexpected network request")
        self.assertEqual(self.live.request(self.calls), ["0xaa", "0xbb"])
        self.assertEqual(self.offline.request(self.calls), ["0xaa", "0xbb"])
        self.assertEqual(self.offline.network_requests, 0)
        for other in ("https://other.example.invalid/base", self.url + "/another"):
            with self.assertRaisesRegex(RuntimeError, "missing complete offline"):
                Evidence(other, self.data, offline=True).request(self.calls)
        with self.assertRaisesRegex(RuntimeError, "missing complete offline"):
            self.offline.request(list(reversed(self.calls)))

        # Even a corrupt retry body is visible to an offline replay.
        (path.parent / "1.body.gz").write_bytes(gzip.compress(b"replacement"))
        with self.assertRaisesRegex(ValueError, "digest differs"):
            self.offline.request(self.calls)

    def test_failed_exchange_retained_and_online_resume(self):
        call = [("eth_chainId", [])]
        self.open.side_effect = [response(b"forbidden", 403),
                                 response(b'{"jsonrpc":"2.0","id":1,"result":"0x2105"}')]
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            self.live.request(call)
        with self.assertRaisesRegex(RuntimeError, "missing complete offline"):
            self.offline.request(call)
        self.assertEqual(self.live.request(call), ["0x2105"])
        self.assertEqual(self.offline.request(call), ["0x2105"])
        self.assertEqual(self.live.network_requests, 2)
        self.assertEqual(sorted(json.loads(p.read_bytes())["complete"]
                                for p in self.data.rglob("request.json")), [False, True])

    def test_http_200_rpc_rate_limit_retries_and_paces_batch_by_size(self):
        calls = [("eth_getCode", [hex(i), "0x10"]) for i in range(10)]
        success = [{"jsonrpc": "2.0", "id": i + 1, "result": "0x"} for i in range(len(calls))]
        limit = b'{"jsonrpc":"2.0","id":null,"error":{"code":-32007,"message":"25/second request limit reached"}}'
        self.open.side_effect = [response(limit), response(json.dumps(success).encode())]
        self.assertEqual(self.live.request(calls), ["0x"] * len(calls))
        self.assertEqual([item.args for item in self.sleep.call_args_list], [(2,), (0.8,)])
        self.assertEqual(self.offline.request(calls), ["0x"] * len(calls))
        self.assertEqual(self.open.call_count, 2)

    def test_fresh_request_keeps_both_observations(self):
        call = [("eth_getBlockByNumber", ["finalized", False])]
        self.open.side_effect = [response(b'{"jsonrpc":"2.0","id":1,"result":{"number":"0x20"}}'),
                                 response(b'{"jsonrpc":"2.0","id":1,"result":{"number":"0x25"}}')]
        self.assertEqual(self.live.request(call, fresh=True), [{"number": "0x20"}])
        self.assertEqual(self.live.request(call, fresh=True), [{"number": "0x25"}])
        self.assertEqual(self.offline.request(call, fresh=True), [{"number": "0x25"}])
        self.assertEqual(len(list(self.data.rglob("1.body.gz"))), 2)

    def test_mismatched_id_cannot_become_a_successful_record(self):
        self.open.return_value = response(b'{"jsonrpc":"2.0","id":true,"result":"0x2105"}')
        with self.assertRaisesRegex(ValueError, "response ID"):
            self.live.request([("eth_chainId", [])])
        path, = self.data.rglob("request.json")
        self.assertFalse(json.loads(path.read_bytes())["complete"])
        self.assertTrue((path.parent / "1.body.gz").is_file())

    def test_rejects_credentials_and_query_before_transport(self):
        for url in ("https://name@rpc.example.invalid", self.url + "?key=demo",
                    "https://:demo@rpc.example.invalid"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                Evidence(url, self.data)
        self.open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
