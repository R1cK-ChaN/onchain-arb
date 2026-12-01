import gzip
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from gaps import Chain, Header, NETWORKS
from test_pools import batch_reply, pool_replies


class Response(io.BytesIO):
    status = 200
    headers = {}


def response(result):
    return Response(json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}).encode())


class RpcTests(unittest.TestCase):
    def chain(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Chain("ethereum", offline=False, directory=directory.name)

    def test_rejects_wrong_response_id(self):
        chain = self.chain()
        for reply_id in (999, True, None):
            reply = Response(json.dumps({"jsonrpc": "2.0", "id": reply_id, "result": "0x1"}).encode())
            with (
                self.subTest(reply_id=reply_id),
                patch("evidence.open_request", return_value=reply) as send,
                patch("evidence.time.sleep"),
            ):
                with self.assertRaisesRegex(ValueError, "response ID"):
                    chain.evidence.call("eth_chainId", [])
                self.assertEqual(json.loads(send.call_args.args[0].data)["id"], 1)

    def test_wrong_id_on_rate_limit_error_does_not_trigger_a_retry(self):
        chain = self.chain()
        error = Response(b'{"id":999,"error":{"code":429,"message":"rate limited"}}')
        success = Response(b'{"id":1,"result":"0x1"}')
        with (patch("evidence.open_request", side_effect=[error, success]) as send,
              patch("evidence.time.sleep") as sleep,
              redirect_stderr(io.StringIO())):
            with self.assertRaisesRegex(ValueError, "response ID"):
                chain.evidence.call("eth_chainId", [])
            send.assert_called_once()
            sleep.assert_called_once_with(0.15)

    def test_429_honors_retry_after_seconds_and_http_date(self):
        for header, expected in (
            ("120", 120),
            ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:01 GMT", 2),
            ("invalid date", 2),
        ):
            chain = self.chain()
            refused = HTTPError(NETWORKS["ethereum"][1], 429, "rate limit", {"Retry-After": header}, None)
            reply = Response(b'{"jsonrpc":"2.0","id":1,"result":"0x1"}')
            with (
                self.subTest(header=header),
                patch("evidence.open_request", side_effect=[refused, reply]),
                patch("evidence.time.time", return_value=0),
                patch("evidence.time.sleep") as sleep,
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(chain.evidence.call("eth_chainId", []), "0x1")
                sleep.assert_any_call(expected)


class CallCacheTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.chain = Chain("arbitrum", offline=False, directory=self.directory)
        delay = patch("evidence.time.sleep")
        delay.start()
        self.addCleanup(delay.stop)
        blocks = (Header(1, 1000, "block1", "block0", 37), Header(2, 2000, "block2", "block1", 37))
        bounds = patch.object(self.chain, "bounds", return_value=blocks)
        bounds.start()
        self.addCleanup(bounds.stop)
        self.replies = pool_replies("arbitrum")
        self.valid = batch_reply(self.replies.values())

    def collect(self):
        rows = [{"target": 1, "chains": {}}]
        self.chain.collect(rows)
        return rows[0]["chains"]["arbitrum"]

    def test_rerun_after_truncated_multicall_uses_fresh_reply(self):
        with patch("evidence.open_request", side_effect=[response("0x"), response(self.valid)]) as send:
            with self.assertRaisesRegex(ValueError, "truncated Multicall3"):
                self.collect()
            failed, = self.directory.rglob("request.json")
            self.assertFalse(json.loads(failed.read_bytes())["complete"])
            state = self.collect()
            self.assertEqual(state["block_hash"], "block1")
            self.assertEqual(self.collect(), state)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(send.call_args_list[0].args[0].data, send.call_args_list[1].args[0].data)

    def test_malformed_cached_oracle_is_reported_offline_and_replaced_online(self):
        with patch("evidence.open_request", side_effect=[response(self.valid), response(self.valid)]) as send:
            expected = self.collect()
            saved, = self.directory.rglob("request.json")
            record = json.loads(saved.read_bytes())
            self.replies[0x6C, "41b247a8", ()] = (1,)
            malformed = response(batch_reply(self.replies.values())).read()
            attempt, = record["attempts"]
            body = saved.parent / attempt["body"]
            body.write_bytes(gzip.compress(malformed))
            attempt["sha256"] = hashlib.sha256(malformed).hexdigest()
            saved.write_text(json.dumps(record))
            self.chain.evidence.offline = True
            with self.assertRaisesRegex(ValueError, "6 ABI words"):
                self.collect()
            send.assert_called_once()
            self.assertEqual(gzip.decompress(body.read_bytes()), malformed)
            self.chain.evidence.offline = False
            self.assertEqual(self.collect(), expected)
            self.assertEqual(send.call_count, 2)


if __name__ == "__main__":
    unittest.main()
