"""Offline checks for the lesson's pinned public reads."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch
from urllib.error import HTTPError

from gap import FACTORIES, MULTICALL3, Rpc, USDC, WETH, read_snapshot


def abi_words(*values):
    return "".join(f"{value:064x}" for value in values)


def batch_reply(*word_lists):
    """A successful ABI-encoded aggregate3 reply, with whole-word payloads."""
    offsets = []
    items = []
    for words in word_lists:
        offsets.append(32 * (len(word_lists) + len(items)))
        items.extend([1, 64, 32 * len(words), *words])
    return "0x" + abi_words(32, len(word_lists), *offsets, *items)


def rpc_reply(**fields):
    return io.BytesIO(json.dumps({"jsonrpc": "2.0", **fields}).encode())


class RpcTest(unittest.TestCase):
    def test_http_429_backs_off_and_retries_same_request(self):
        url = "https://rpc.example"
        for headers, delay in (
            ({"Retry-After": "120"}, 120),
            ({"Retry-After": "Thu, 01 Jan 1970 00:02:00 GMT"}, 120),
            ({"Retry-After": "invalid"}, 1),
            ({}, 1),
        ):
            limited = HTTPError(url, 429, "Too Many Requests", headers, None)
            success = rpc_reply(id=1, result="0x2a")
            with (
                self.subTest(headers=headers),
                patch("urllib.request.urlopen", side_effect=[limited, success]) as send,
                patch("time.time", return_value=0),
                patch("time.sleep") as sleep,
            ):
                self.assertEqual(Rpc(url).call("eth_blockNumber", []), "0x2a")
                sleep.assert_called_once_with(delay)
                self.assertEqual(send.call_args_list[0], send.call_args_list[1])

    def test_rejects_wrong_response_id(self):
        for fields in ({"id": 999}, {"id": True}, {}):
            with (
                self.subTest(fields=fields),
                patch("urllib.request.urlopen", return_value=rpc_reply(**fields, result="0x1")),
                self.assertRaisesRegex(RuntimeError, "ID"),
            ):
                Rpc("https://rpc.example").call("eth_chainId", [])

    def test_rpc_rate_limit_retries_same_request(self):
        for error in ({"code": 429, "message": "Busy"}, {"code": -32005, "message": "Rate limit"}):
            replies = [rpc_reply(id=1, error=error), rpc_reply(id=1, result="0x1")]
            with (
                self.subTest(error=error),
                patch("urllib.request.urlopen", side_effect=replies) as send,
                patch("time.sleep") as sleep,
            ):
                self.assertEqual(Rpc("https://rpc.example").call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(1)
                self.assertEqual(send.call_args_list[0], send.call_args_list[1])

    def test_rpc_errors_stop_when_permanent_or_out_of_retries(self):
        for code, attempts in ((-32602, 1), (429, 5)):
            replies = [rpc_reply(id=1, error={"code": code, "message": "RPC error"})
                       for _ in range(attempts)]
            with (
                self.subTest(code=code),
                patch("urllib.request.urlopen", side_effect=replies) as send,
                patch("time.sleep") as sleep,
            ):
                with self.assertRaisesRegex(RuntimeError, str(code)):
                    Rpc("https://rpc.example").call("eth_chainId", [])
                self.assertEqual(send.call_count, attempts)
                self.assertEqual(sleep.call_count, attempts - 1)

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
        self.assertEqual(result, (42, block_hash, 7, [
            ("Uniswap V2", f"0x{1:040x}", 10, 20),
            ("SushiSwap", f"0x{2:040x}", 40, 30),
        ]))
        header_call, *batches = rpc.call.call_args_list
        self.assertEqual(header_call, call("eth_getBlockByNumber", ["0x2a", False]))
        self.assertEqual(len(batches), 2)

        # Fixed ABI offsets for these requests. Each tuple holds the target,
        # allowFailure, payload offset, byte length, and padded payload.
        lookup = "e6a43905" + abi_words(int(USDC, 16), int(WETH, 16))
        factory_data = "0x82ad56cb" + abi_words(32, 2, 64, 288)
        for name in ("Uniswap V2", "SushiSwap"):
            factory_data += abi_words(int(FACTORIES[name], 16), 0, 96, 68) + lookup.ljust(192, "0")

        pair_data = "0x82ad56cb" + abi_words(32, 4, 128, 288, 448, 608)
        for pair in (1, 2):
            for selector in ("0dfe1681", "0902f1ac"):  # token0(), getReserves()
                pair_data += abi_words(pair, 0, 96, 4) + selector.ljust(64, "0")

        for request, expected_data in zip(batches, (factory_data, pair_data)):
            method, (contract_call, block) = request.args
            self.assertEqual(method, "eth_call")
            self.assertEqual(block, {"blockHash": block_hash, "requireCanonical": True})
            self.assertEqual(contract_call["to"], MULTICALL3)
            self.assertEqual(contract_call["data"], expected_data)

    def test_cached_and_replacement_blocks_keep_their_own_hash_and_fee(self):
        first = {"number": "0x2a", "hash": "0x" + "ab" * 32, "baseFeePerGas": "0x7"}
        second = {"number": "0x2a", "hash": "0x" + "cd" * 32, "baseFeePerGas": "0x8"}
        rpc = Mock()
        rpc.call.side_effect = [first, second, second]
        with tempfile.TemporaryDirectory() as directory:
            cached = Path(directory) / "cached"
            fresh = Path(directory) / "fresh"
            with patch("gap.read_pools", return_value=[]) as collect:
                original = read_snapshot(rpc, None, cached)
                replay = read_snapshot(rpc, 42, cached)
                replacement = read_snapshot(rpc, 42, fresh)
                refreshed = read_snapshot(rpc, None, cached)
        self.assertEqual(original, (42, first["hash"], 7, []))
        self.assertEqual(replay, original)
        self.assertEqual(replacement, (42, second["hash"], 8, []))
        self.assertEqual(refreshed, replacement)
        self.assertEqual(collect.call_args_list, [
            call(rpc, first["hash"]), call(rpc, second["hash"]), call(rpc, second["hash"])
        ])
