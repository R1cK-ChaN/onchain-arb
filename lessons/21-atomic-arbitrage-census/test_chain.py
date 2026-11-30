"""Offline checks for public RPC retries and pinned pool metadata."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

import chain


def response(message):
    body = io.BytesIO(json.dumps(message).encode())
    body.headers = {}
    return body


class RpcTests(unittest.TestCase):
    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_http_429_retry_after(self, open_url, sleep):
        deadline = "Thu, 01 Jan 1970 00:02:00 GMT"
        for header, now, wait in (
            ("120", 0, 120),
            (deadline, 0, 120),
            (deadline, 30, 90),
            (deadline, 125, 2),
            ("invalid", 0, 2),
        ):
            with self.subTest(header=header, now=now), patch("chain.time.time", return_value=now):
                sleep.reset_mock()
                open_url.side_effect = [
                    HTTPError(chain.RPC_URL, 429, "Too many requests", {"Retry-After": header}, None),
                    response({"id": 1, "result": "0x7"}),
                ]
                self.assertEqual(chain.rpc_batch([("eth_chainId", [])]), ["0x7"])
                self.assertEqual(sleep.call_args_list, [call(0.3), call(wait), call(0.3)])

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_http_and_rpc_rate_limits_wait_and_retry(self, open_url, sleep):
        open_url.side_effect = [
            HTTPError(chain.RPC_URL, 429, "Too many requests", {"Retry-After": "8"}, None),
            response({"id": 1, "error": {"code": -32005, "message": "rate limit"}}),
            response({"id": 1, "result": "0x7"}),
        ]
        self.assertEqual(chain.rpc_batch([("eth_blockNumber", [])]), ["0x7"])
        self.assertEqual(sleep.call_args_list, [call(0.3), call(8), call(0.3), call(4), call(0.3)])

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_batch_order_and_duplicate_ids(self, open_url, sleep):
        requests = [("eth_getBlockByNumber", ["0x1", False]), ("eth_getBlockReceipts", ["0x1"])]
        answers = [{"id": 2, "result": []}, {"id": 1, "result": {}}]
        open_url.return_value = response(answers)
        self.assertEqual(chain.rpc_batch(requests), [{}, []])
        open_url.return_value = response(answers + [answers[0]])
        with self.assertRaisesRegex(RuntimeError, "batch"):
            chain.rpc_batch(requests)


class MetadataTests(unittest.TestCase):
    def test_successful_getters_preserve_token0_token1_order(self):
        pool = "0x" + "12" * 20
        block_hash = "0x" + "34" * 32
        target = int(pool, 16)
        # aggregate3 with token0() followed by token1() on the same pool.
        call_words = (
            32, 2, 64, 224,
            target, 1, 96, 4, 0x0DFE1681 << 224,
            target, 1, 96, 4, 0xD21220A7 << 224,
        )
        calldata = "0x82ad56cb" + "".join(f"{word:064x}" for word in call_words)
        # Both getters succeeded and returned distinct addresses, 7 and 11.
        reply_words = (32, 2, 64, 192, 1, 64, 32, 7, 1, 64, 32, 11)
        reply = "0x" + "".join(f"{word:064x}" for word in reply_words)
        with tempfile.TemporaryDirectory() as directory, patch.object(chain, "DATA", Path(directory)):
            with patch.object(chain, "rpc_batch", return_value=[reply]) as rpc:
                pairs = chain.get_pairs(1, block_hash, {pool})
        state = {"blockHash": block_hash, "requireCanonical": True}
        expected_call = {"to": chain.MULTICALL3, "data": calldata}
        rpc.assert_called_once_with([("eth_call", [expected_call, state])], chain.STATE_URL)
        self.assertEqual(pairs[pool], (f"0x{7:040x}", f"0x{11:040x}"))

    def test_getter_revert_is_cached_but_transport_failure_is_retryable(self):
        pool = "0x" + "12" * 20
        block_hash = "0x" + "34" * 32
        # ABI tuples: a reverted token0 getter, a token1 getter returning address 7.
        words = (32, 2, 64, 160, 0, 64, 0, 1, 64, 32, 7)
        result = "0x" + "".join(f"{word:064x}" for word in words)
        with tempfile.TemporaryDirectory() as directory, patch.object(chain, "DATA", Path(directory)):
            with patch.object(chain, "rpc_batch", side_effect=RuntimeError("RPC unavailable")):
                with self.assertRaisesRegex(RuntimeError, "RPC unavailable"):
                    chain.get_pairs(1, block_hash, {pool})
            with self.assertRaises(FileNotFoundError):
                chain.get_pairs(1, block_hash, {pool}, offline=True)
            with patch.object(chain, "rpc_batch", return_value=[result]) as rpc:
                self.assertEqual(chain.get_pairs(1, block_hash, {pool}), {pool: None})
                (method, params), = rpc.call_args.args[0]
                self.assertEqual(method, "eth_call")
                self.assertEqual(params[0]["to"], chain.MULTICALL3)
                self.assertEqual(params[1], {"blockHash": block_hash, "requireCanonical": True})
            self.assertEqual(chain.get_pairs(1, block_hash, {pool}, offline=True), {pool: None})


if __name__ == "__main__":
    unittest.main()
