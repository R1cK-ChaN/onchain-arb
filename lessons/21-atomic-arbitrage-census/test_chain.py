"""Offline checks for public RPC retries and pinned pool metadata."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

import chain


def response(message, headers=None):
    body = io.BytesIO(json.dumps(message).encode())
    body.headers = headers or {}
    body.status = 200
    return body


class RpcTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        patch_data = patch.object(chain, "DATA", Path(directory.name))
        patch_data.start()
        self.addCleanup(patch_data.stop)

    def attempts(self):
        return [
            json.loads(line)
            for line in (chain.DATA / "http-attempts.jsonl").read_text().splitlines()
        ]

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
                limited, success = self.attempts()[-2:]
                self.assertEqual((limited["status"], limited["retry_after"]), (429, header))
                self.assertEqual((success["status"], success["retry_after"]), (200, None))
                self.assertEqual((limited["attempt"], success["attempt"]), (1, 2))
                self.assertEqual(limited["request_id"], success["request_id"])
                self.assertEqual(limited["endpoint"], chain.RPC_URL)
                self.assertEqual(limited["requests"], [json.loads(open_url.call_args.args[0].data)])

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_records_every_attempt_even_without_an_http_response(self, open_url, sleep):
        open_url.side_effect = OSError("connection interrupted")
        with self.assertRaisesRegex(RuntimeError, "retries exhausted"):
            chain.rpc_batch([("eth_getBlockReceipts", ["0xf"])])
        attempts = self.attempts()
        self.assertEqual([entry["attempt"] for entry in attempts], list(range(1, 6)))
        self.assertEqual(len({entry["request_id"] for entry in attempts}), 1)
        for entry in attempts:
            self.assertIsNone(entry["status"])
            self.assertIsNone(entry["retry_after"])
            self.assertEqual(entry["error"], "connection interrupted")

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_http_and_rpc_rate_limits_wait_and_retry(self, open_url, sleep):
        open_url.side_effect = [
            HTTPError(chain.RPC_URL, 429, "Too many requests", {"Retry-After": "8"}, None),
            response({"id": 1, "error": {"code": -32005, "message": "rate limit"}}),
            response({"id": 1, "result": "0x7"}, {"Retry-After": "10"}),
        ]
        self.assertEqual(chain.rpc_batch([("eth_blockNumber", [])]), ["0x7"])
        self.assertEqual(sleep.call_args_list, [call(0.3), call(8), call(0.3), call(4), call(0.3)])
        self.assertEqual([entry["status"] for entry in self.attempts()], [429, 200, 200])
        self.assertEqual(self.attempts()[-1]["retry_after"], "10")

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
        first, duplicate = self.attempts()
        self.assertEqual(first["requests"], json.loads(open_url.call_args.args[0].data))
        self.assertNotEqual(first["request_id"], duplicate["request_id"])
        self.assertEqual(duplicate["error"], "incomplete JSON-RPC batch")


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
            path, = chain.DATA.joinpath("multicall").rglob("*.json.gz")
            saved = chain.read_cache(path)
            self.assertEqual(saved, {"pools": [pool], "params": rpc.call_args.args[0][0][1], "result": reply})
            with patch.object(chain, "rpc_batch", side_effect=AssertionError("unexpected request")):
                self.assertEqual(chain.get_pairs(1, block_hash, {pool}, offline=True), pairs)
                saved["params"][1]["blockHash"] = "other"
                chain.save_cache(path, saved)
                with self.assertRaisesRegex(ValueError, "block hash"):
                    chain.get_pairs(1, block_hash, {pool}, offline=True)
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

    def test_interruption_resumes_at_missing_batch_and_replay_decodes_raw_bytes(self):
        pools = ["0x" + octet * 20 for octet in ("12", "56")]
        block_hash = "0x" + "34" * 32
        words = (32, 2, 64, 192, 1, 64, 32, 7, 1, 64, 32, 11)
        result = "0x" + "".join(f"{word:064x}" for word in words)
        with tempfile.TemporaryDirectory() as directory, patch.object(chain, "DATA", Path(directory)), \
             patch.object(chain, "POOLS_PER_CALL", 1):
            with patch.object(chain, "rpc_batch", side_effect=[[result], RuntimeError("interrupted")]):
                with self.assertRaisesRegex(RuntimeError, "interrupted"):
                    chain.get_pairs(1, block_hash, pools)
            with patch.object(chain, "rpc_batch", side_effect=AssertionError("unexpected request")):
                with self.assertRaisesRegex(FileNotFoundError, "1 pools"):
                    chain.get_pairs(1, block_hash, pools, offline=True)
            with patch.object(chain, "rpc_batch", return_value=[result]) as rpc:
                pairs = chain.get_pairs(1, block_hash, pools)
                params = chain.pool_call_params([pools[1]], block_hash)
                rpc.assert_called_once_with([("eth_call", params)], chain.STATE_URL)
            with patch.object(chain, "rpc_batch", side_effect=AssertionError("unexpected request")):
                self.assertEqual(chain.get_pairs(1, block_hash, pools, offline=True), pairs)
                path = next(chain.DATA.joinpath("multicall").rglob("*.json.gz"))
                chain.save_cache(path, dict(chain.read_cache(path), result="0x00"))
                with self.assertRaisesRegex(ValueError, "truncated Multicall3"):
                    chain.get_pairs(1, block_hash, pools, offline=True)


if __name__ == "__main__":
    unittest.main()
