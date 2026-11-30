"""Offline checks for the pinned public reads used by the replay."""

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

import replay


def word(value):
    return f"{value:064x}"


def response(result):
    return io.BytesIO(json.dumps({"result": result}).encode())


class RpcTest(unittest.TestCase):
    @patch("urllib.request.urlopen")
    def test_repeated_pinned_headers_are_read_from_disk(self, urlopen):
        urlopen.return_value = response({"number": "0x7"})
        with tempfile.TemporaryDirectory() as directory:
            for _ in range(2):
                rpc = replay.Rpc("https://example.invalid", Path(directory))
                self.assertEqual(rpc.call("eth_getBlockByNumber", ["0x7", False]), {"number": "0x7"})
        urlopen.assert_called_once()

    @patch("urllib.request.urlopen")
    def test_finalized_head_is_read_again(self, urlopen):
        urlopen.side_effect = [response({"number": "0x8"}), response({"number": "0x9"})]
        with tempfile.TemporaryDirectory() as directory:
            rpc = replay.Rpc("https://example.invalid", Path(directory))
            for number in ("0x8", "0x9"):
                self.assertEqual(rpc.call("eth_getBlockByNumber", ["finalized", False])["number"], number)

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_http_429_waits_and_retries(self, urlopen, sleep):
        urlopen.side_effect = [
            urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, io.BytesIO()),
            response([]),
        ]
        with tempfile.TemporaryDirectory() as directory:
            rpc = replay.Rpc("https://example.invalid", Path(directory))
            self.assertEqual(replay.fetch_events(rpc, 7, 7, 1), [])
        sleep.assert_called_once()
        self.assertGreater(sleep.call_args.args[0], 0)

    def test_reserves_of_both_pools_are_read_at_one_parent_block(self):
        def reserves(usdc, weth):
            return "".join(word(n) for n in (1, 64, 96, usdc, weth, 99))

        rpc = Mock()
        heads = "".join(word(n) for n in (32, 2, 64, 256))
        rpc.call.return_value = "0x" + heads + reserves(3, 4) + reserves(5, 6)
        self.assertEqual(replay.parent_reserves(rpc, 42), {replay.UNI: (3, 4), replay.SUSHI: (5, 6)})
        rpc.call.assert_called_once()
        method, (call, block) = rpc.call.call_args.args
        self.assertEqual((method, block), ("eth_call", "0x2a"))
        self.assertEqual(call["to"].lower(), "0xca11bde05977b3631167028862be2a173976ca11")
        self.assertTrue(call["data"].startswith("0x82ad56cb"))
        for address in replay.POOLS.values():
            self.assertIn(address[2:], call["data"])
        self.assertEqual(call["data"].count("0902f1ac"), 2)

    def test_each_log_chunk_filters_both_pool_addresses(self):
        rpc = Mock()
        rpc.call.return_value = []
        replay.fetch_events(rpc, 7, 9, 2)
        filters = [args[0][1][0] for args in rpc.call.call_args_list]
        self.assertEqual([(f["fromBlock"], f["toBlock"]) for f in filters], [("0x7", "0x8"), ("0x9", "0x9")])
        self.assertTrue(all(set(f["address"]) == set(replay.POOLS.values()) for f in filters))
