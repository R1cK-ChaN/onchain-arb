import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from gaps import Chain, Header
from test_pools import batch_reply, pool_replies


class RpcTests(unittest.TestCase):
    def test_rejects_wrong_response_id(self):
        chain = Chain("ethereum", offline=False)
        for reply_id in (999, True, None):
            reply = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": reply_id, "result": "0x1"}))
            with (
                self.subTest(reply_id=reply_id),
                patch("gaps.urllib.request.urlopen", return_value=reply) as send,
                patch("gaps.time.sleep"),
            ):
                with self.assertRaisesRegex(ValueError, "response ID"):
                    chain.rpc("eth_chainId", [])
                self.assertEqual(json.loads(send.call_args.args[0].data)["id"], 1)

    def test_wrong_id_on_rate_limit_error_does_not_trigger_a_retry(self):
        chain = Chain("ethereum", offline=False)
        error = io.StringIO('{"id":999,"error":{"code":429,"message":"rate limited"}}')
        success = io.StringIO('{"id":1,"result":"0x1"}')
        with (patch("gaps.urllib.request.urlopen", side_effect=[error, success]) as send,
              patch("gaps.time.sleep") as sleep,
              redirect_stderr(io.StringIO())):
            with self.assertRaisesRegex(ValueError, "response ID"):
                chain.rpc("eth_chainId", [])
            send.assert_called_once()
            sleep.assert_called_once_with(0.15)

    def test_429_honors_retry_after_seconds_and_http_date(self):
        chain = Chain("ethereum", offline=False)
        for header, expected in (
            ("120", 120),
            ("Thu, 01 Jan 1970 00:02:00 GMT", 120),
            ("Thu, 01 Jan 1970 00:00:01 GMT", 2),
            ("invalid date", 2),
        ):
            refused = HTTPError(chain.url, 429, "rate limit", {"Retry-After": header}, None)
            reply = io.StringIO('{"jsonrpc":"2.0","id":1,"result":"0x1"}')
            with (
                self.subTest(header=header),
                patch("gaps.urllib.request.urlopen", side_effect=[refused, reply]),
                patch("gaps.time.time", return_value=0),
                patch("gaps.time.sleep") as sleep,
                redirect_stderr(io.StringIO()),
            ):
                self.assertEqual(chain.rpc("eth_chainId", []), "0x1")
                sleep.assert_any_call(expected)


class CallCacheTests(unittest.TestCase):
    def setUp(self):
        self.chain = Chain("arbitrum", offline=False)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.chain.directory = Path(directory.name)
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
        with patch.object(self.chain, "rpc", side_effect=["0x", self.valid]) as send:
            with self.assertRaisesRegex(ValueError, "truncated Multicall3"):
                self.collect()
            self.assertFalse(list((self.chain.directory / "calls").glob("*.json")))
            state = self.collect()
            self.assertEqual(state["block_hash"], "block1")
            self.assertEqual(self.collect(), state)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(send.call_args_list[0], send.call_args_list[1])

    def test_malformed_cached_oracle_is_reported_offline_and_replaced_online(self):
        with patch.object(self.chain, "rpc", return_value=self.valid) as send:
            expected = self.collect()
            cache, = (self.chain.directory / "calls").glob("*.json")
            self.replies[0x6C, "41b247a8", ()] = (1,)
            malformed = json.dumps(batch_reply(self.replies.values()))
            cache.write_text(malformed)
            self.chain.offline = True
            with self.assertRaisesRegex(ValueError, "6 ABI words"):
                self.collect()
            send.assert_called_once()
            self.assertEqual(cache.read_text(), malformed)
            self.chain.offline = False
            self.assertEqual(self.collect(), expected)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(json.loads(cache.read_text()), self.valid)


if __name__ == "__main__":
    unittest.main()
