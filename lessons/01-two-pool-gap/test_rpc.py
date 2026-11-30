"""Offline checks for the lesson's pinned public reads."""

import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError

from gap import MULTICALL3, Rpc, USDC, WETH, read_snapshot


def batch_reply(*word_lists):
    """A successful ABI-encoded aggregate3 reply, with whole-word payloads."""
    offsets = []
    items = []
    for words in word_lists:
        offsets.append(32 * (len(word_lists) + len(items)))
        items.extend([1, 64, 32 * len(words), *words])
    return "0x" + "".join(f"{word:064x}" for word in [32, len(word_lists), *offsets, *items])


class RpcTest(unittest.TestCase):
    def test_http_429_backs_off_and_retries_same_request(self):
        url = "https://rpc.example"
        limited = HTTPError(url, 429, "Too Many Requests", {}, None)
        success = io.BytesIO(b'{"result":"0x2a"}')
        with patch("urllib.request.urlopen", side_effect=[limited, success]) as send:
            with patch("time.sleep") as sleep:
                self.assertEqual(Rpc(url).call("eth_blockNumber", []), "0x2a")
        self.assertEqual(send.call_args_list[0], send.call_args_list[1])
        sleep.assert_called_once()
        self.assertGreater(sleep.call_args.args[0], 0)

    def test_two_batches_at_one_hash_then_replay_without_rpc(self):
        block_hash = "0x" + "ab" * 32
        header = {"number": "0x2a", "hash": block_hash, "baseFeePerGas": "0x7"}
        factories = batch_reply([1], [2])
        pairs = batch_reply([int(USDC, 16)], [10, 20, 0], [int(WETH, 16)], [30, 40, 0])
        rpc = Rpc("https://rpc.example")
        rpc.call = Mock(side_effect=[header, factories, pairs])
        with tempfile.TemporaryDirectory() as directory:
            data_dir = Path(directory)
            result = read_snapshot(rpc, 42, data_dir)
            self.assertEqual(read_snapshot(rpc, 42, data_dir), result)
        self.assertEqual(result, (42, 7, [
            ("Uniswap V2", f"0x{1:040x}", 10, 20),
            ("SushiSwap", f"0x{2:040x}", 40, 30),
        ]))
        header_call, *batches = rpc.call.call_args_list
        self.assertEqual(header_call, call("eth_getBlockByNumber", ["0x2a", False]))
        self.assertEqual(len(batches), 2)
        for request, count in zip(batches, (2, 4)):
            method, (contract_call, block) = request.args
            self.assertEqual(method, "eth_call")
            self.assertEqual(block, {"blockHash": block_hash, "requireCanonical": True})
            self.assertEqual(contract_call["to"], MULTICALL3)
            self.assertEqual(contract_call["data"][:10], "0x82ad56cb")
            self.assertEqual(int(contract_call["data"][74:138], 16), count)

    def test_latest_refreshes_a_replaced_block_at_same_height(self):
        first = {"number": "0x2a", "hash": "0x" + "ab" * 32, "baseFeePerGas": "0x7"}
        second = {"number": "0x2a", "hash": "0x" + "cd" * 32, "baseFeePerGas": "0x8"}
        rpc = Mock()
        rpc.call.side_effect = [first, second]
        with tempfile.TemporaryDirectory() as directory:
            with patch("gap.read_pools", return_value=[]) as collect:
                self.assertEqual(read_snapshot(rpc, None, Path(directory))[1], 7)
                self.assertEqual(read_snapshot(rpc, None, Path(directory))[1], 8)
        self.assertEqual(collect.call_args_list, [call(rpc, first["hash"]), call(rpc, second["hash"])])
