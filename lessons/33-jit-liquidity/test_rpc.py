"""Exercise the read-only transport and its cache without an endpoint."""

import gzip
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from chain import CHECK_URL, URL, MissingEvidence, Rpc, checked_logs, decode_batch, read_logs, word
from costs import transaction_costs
from events import SWAP
from test_costs import BLOCK, LP, MINER, TX, block, receipt
from test_evidence import swap


def words(*values):
    return "0x" + b"".join(map(word, values)).hex()


def response(body):
    obj = io.BytesIO(body)
    obj.status = 200
    obj.headers = {"Content-Type": "application/json"}
    return obj


def reply(result, request_id=1):
    return response(json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result}).encode())


class RpcTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.rpc = Rpc(directory=self.directory)
        self.sleep = self.enter_mock(patch("chain.time.sleep"))
        self.calls = [(LP, "0x12345678")]
        self.params = [LP, "0x40"]

    def enter_mock(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def getters(self, hashes, results):
        headers = iter(hashes)
        replies = iter(results)
        selectors = []

        def respond(request, **options):
            query = json.loads(request.data)
            if query["method"] == "eth_getBlockByNumber":
                return reply({"number": "0x40", "hash": next(headers)})
            self.assertEqual(query["method"], "eth_call")
            selectors.append(query["params"][1])
            return reply(next(replies))

        self.enter_mock(patch("chain.urllib.request.urlopen", side_effect=respond))
        return selectors

    def test_getter_cache_follows_hash_at_replaced_height(self):
        other = "0x" + "77" * 32
        selectors = self.getters([BLOCK, other], [words(32, 1, 32, 1, 64, 32, value) for value in (7, 9)])
        for expected in (7, 9):
            rpc = Rpc(directory=self.directory)
            self.assertEqual(rpc.multicall(64, self.calls), [words(expected)])
        self.assertEqual(selectors, [{"blockHash": value, "requireCanonical": True} for value in (BLOCK, other)])

    def test_range_caches_distinguish_providers_and_window_hashes(self):
        primary = [swap(0), swap(1)]
        with patch("chain.urllib.request.urlopen", side_effect=[reply(primary), reply(primary[::-1])]) as send:
            self.assertEqual(read_logs(self.rpc, 64, 64, [SWAP], anchor=BLOCK), primary)
            offline = Rpc(True, self.directory)
            with self.assertRaises(MissingEvidence):
                checked_logs(offline, 64, 64, [SWAP], anchor=BLOCK)
            self.assertEqual(checked_logs(self.rpc, 64, 64, [SWAP], anchor=BLOCK), primary)
            self.assertNotEqual(URL, CHECK_URL)
            self.assertEqual([item.args[0].full_url for item in send.call_args_list], [URL, CHECK_URL])
        self.assertEqual(checked_logs(offline, 64, 64, [SWAP], anchor=BLOCK), primary)
        with self.assertRaises(MissingEvidence):
            checked_logs(offline, 64, 64, [SWAP], anchor="0x" + "77" * 32)
        self.assertEqual(offline.requests, 0)

    def test_batch_offsets_and_padding(self):
        for invalid, count in ((words(32, 2, 64, 64, 1, 64, 32, 7, 1, 64, 32, 9), 2),
                               (words(32, 1, 32, 1, 64, 1) + "ab", 1),
                               (words(32, 1, 32, 1, 96, 0, 32, 7), 1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                decode_batch(invalid, count)
        valid = words(32, 2, 64, 192, 0, 64, 32, 7, 1, 64, 1) + "ab" + "00" * 31
        self.assertEqual(decode_batch(valid, 2), [None, "0xab"])

    def test_wrong_id_never_enters_cache(self):
        for height, request_id in enumerate((77, None, True, "1"), start=64):
            params = [LP, hex(height)]
            with (self.subTest(request_id=request_id),
                  patch("chain.urllib.request.urlopen", return_value=reply("0x2a", request_id))):
                with self.assertRaisesRegex(MissingEvidence, "ID"):
                    self.rpc.call("eth_getBalance", params)
                with self.assertRaises(MissingEvidence):
                    Rpc(True, self.directory).call("eth_getBalance", params)
        with patch("chain.urllib.request.urlopen", return_value=reply("0x2a")):
            self.assertEqual(self.rpc.call("eth_getBalance", self.params), "0x2a")

    def test_bad_multicall_not_published(self):
        selectors = self.getters([BLOCK] * 2, ["0x", words(32, 1, 32, 1, 64, 32, 17)])
        with self.assertRaises(MissingEvidence):
            self.rpc.multicall(64, self.calls)
        self.assertEqual(self.rpc.multicall(64, self.calls), [words(17)])
        self.assertEqual(len(selectors), 2)

    def test_invalid_cached_batch_refetched_online(self):
        valid = words(32, 1, 32, 1, 64, 32, 17)
        selectors = self.getters([BLOCK] * 2, [valid, valid])
        self.rpc.multicall(64, self.calls)
        cache, = self.rpc.directory.glob("*/eth_call-*/attempt-1.body.gz")
        cache.write_bytes(gzip.compress(b'"0x"'))
        offline = Rpc(True, self.directory)
        with self.assertRaises(MissingEvidence):
            offline.multicall(64, self.calls)
        self.assertEqual(self.rpc.multicall(64, self.calls), [words(17)])
        self.assertEqual(len(selectors), 2)
        self.assertEqual(offline.multicall(64, self.calls), [words(17)])
        self.assertEqual(offline.requests, 0)

    def test_recorded_flat_trace_error_uses_cached_call_tracer(self):
        root = {"type": "CALL", "from": LP, "to": MINER, "value": "0x17"}
        unsupported = response(b'{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"unsupported"}}')
        with patch("chain.urllib.request.urlopen", side_effect=[unsupported, reply(root)]):
            costs = transaction_costs(self.rpc, block(), [dict(receipt(), to=MINER)], [TX])
        offline = Rpc(True, self.directory)
        self.assertEqual(transaction_costs(offline, block(), [dict(receipt(), to=MINER)], [TX]), costs)
        self.assertEqual((costs["direct_wei"], costs["txs"][0]["trace_method"]), (23, "callTracer"))
        self.assertEqual(offline.requests, 0)
        record, = self.rpc.directory.glob("*/trace_transaction-*/request.json")
        record.unlink()
        with self.assertRaises(MissingEvidence):
            transaction_costs(offline, block(), [dict(receipt(), to=MINER)], [TX])

    def test_archive_keeps_exact_bodies_and_attempt_metadata(self):
        first = b"Too many requests\r\n"
        second = b'{  "id" : 1, "result" : "0x2a", "jsonrpc": "2.0" }\r\n'
        error = urllib.error.HTTPError(URL, 429, "", {"Retry-After": "3"}, io.BytesIO(first))
        with patch("chain.urllib.request.urlopen", side_effect=[error, response(second)]):
            self.assertEqual(self.rpc.call("eth_getBalance", self.params), "0x2a")
        path, = self.rpc.directory.glob("eth.drpc.org/eth_getBalance-*/request.json")
        record = json.loads(path.read_text())
        self.assertEqual(record["provider"], "eth.drpc.org")
        self.assertEqual(record["query"], {"jsonrpc": "2.0", "id": 1, "method": "eth_getBalance",
                                           "params": self.params})
        self.assertIsNone(record["anchor"])
        attempts = record["attempts"]
        self.assertEqual([a["status"] for a in attempts], [429, 200])
        self.assertEqual([a["retry_after"] for a in attempts], ["3", None])
        self.assertEqual([a["outcome"] for a in attempts], ["retry", "ok"])
        self.assertIn(["Retry-After", "3"], attempts[0]["headers"])
        for number, (attempt, body) in enumerate(zip(attempts, (first, second), strict=True), 1):
            self.assertEqual(attempt["number"], number)
            self.assertEqual(datetime.fromisoformat(attempt["utc"]).utcoffset(), timedelta(0))
            self.assertEqual(gzip.decompress((path.parent / f"attempt-{number}.body.gz").read_bytes()), body)
            self.assertEqual(attempt["body_sha256"], hashlib.sha256(body).hexdigest())
        with patch("chain.urllib.request.urlopen", side_effect=AssertionError("unexpected request")):
            for offline in (False, True):
                resumed = Rpc(offline, self.directory)
                self.assertEqual(resumed.call("eth_getBalance", self.params), "0x2a")
                self.assertEqual(resumed.requests, 0)
        self.assertEqual(json.loads(path.read_text()), record)

    def test_offline_validates_id_and_multicall_again(self):
        args = self.getters([BLOCK], [words(32, 1, 32, 1, 64, 32, 17)])
        self.rpc.multicall(64, self.calls)
        self.assertEqual(len(args), 1)
        path, = self.rpc.directory.glob("*/eth_call-*/request.json")
        record = json.loads(path.read_text())
        for new_id, result, reason in ((2, words(32, 1, 32, 1, 64, 32, 17), "ID"), (1, "0x", "word")):
            with self.subTest(reason=reason):
                body = json.dumps(dict(jsonrpc="2.0", id=new_id, result=result)).encode()
                (path.parent / "attempt-1.body.gz").write_bytes(gzip.compress(body))
                record["attempts"][0]["body_sha256"] = hashlib.sha256(body).hexdigest()
                path.write_text(json.dumps(record))
                offline = Rpc(True, self.directory)
                with self.assertRaisesRegex(MissingEvidence, reason):
                    offline.multicall(64, self.calls)
                self.assertEqual(offline.requests, 0)

    def test_dated_retry_after(self):
        headers = {"Retry-After": "Thu, 01 Jan 1970 00:02:00 GMT"}
        error = urllib.error.HTTPError("https://example.invalid", 429, "", headers, io.BytesIO())
        with (patch("chain.time.time", return_value=0),
              patch("chain.urllib.request.urlopen", side_effect=[error, reply("0x2a")]) as send):
            self.assertEqual(self.rpc.call("eth_getBalance", self.params), "0x2a")
            self.sleep.assert_any_call(120)
            self.assertEqual(send.call_count, 2)

    def test_quota_error_retries(self):
        error = {"code": -32005, "message": "Request quota exceeded; retry shortly"}
        busy = response(json.dumps({"jsonrpc": "2.0", "id": 1, "error": error}).encode())
        self.check_retry(busy)

    def test_incomplete_json_retries(self):
        self.check_retry(response(b"{"))

    def check_retry(self, first):
        with patch("chain.urllib.request.urlopen", side_effect=[first, reply("0x2a")]) as send:
            self.assertEqual(self.rpc.call("eth_getBalance", self.params), "0x2a")
            self.assertEqual(send.call_count, 2)
        self.assertEqual(Rpc(True, self.directory).call("eth_getBalance", self.params), "0x2a")
