"""Offline checks for the lesson's pinned public reads."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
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


class Response(io.BytesIO):
    status = 200
    headers = {}


def rpc_reply(**fields):
    return Response(json.dumps({"jsonrpc": "2.0", **fields}).encode())


class RpcTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data_dir = Path(temporary.name)
        self.url = "https://rpc.example"

    def rpc(self, offline=False):
        return Rpc(self.url, self.data_dir / "rpc", offline=offline)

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
                patch("rpc_evidence.open_request", side_effect=[limited, success]) as send,
                patch("time.time", return_value=0),
                patch("time.sleep") as sleep,
            ):
                self.assertEqual(self.rpc().call("eth_blockNumber", []), "0x2a")
                sleep.assert_called_once_with(delay)
                self.assertEqual(send.call_args_list[0], send.call_args_list[1])

    def test_rejects_wrong_response_id(self):
        for fields in ({"id": 999}, {"id": True}, {}):
            with (
                self.subTest(fields=fields),
                patch("rpc_evidence.open_request", return_value=rpc_reply(**fields, result="0x1")),
                self.assertRaisesRegex(RuntimeError, "ID"),
            ):
                self.rpc().call("eth_chainId", [])

    def test_rpc_rate_limit_retries_same_request(self):
        for error in ({"code": 429, "message": "Busy"}, {"code": -32005, "message": "Rate limit"}):
            replies = [rpc_reply(id=1, error=error), rpc_reply(id=1, result="0x1")]
            with (
                self.subTest(error=error),
                patch("rpc_evidence.open_request", side_effect=replies) as send,
                patch("time.sleep") as sleep,
            ):
                self.assertEqual(self.rpc().call("eth_chainId", []), "0x1")
                sleep.assert_called_once_with(1)
                self.assertEqual(send.call_args_list[0], send.call_args_list[1])

    def test_rpc_errors_stop_when_permanent_or_out_of_retries(self):
        for code, attempts in ((-32602, 1), (429, 5)):
            replies = [rpc_reply(id=1, error={"code": code, "message": "RPC error"})
                       for _ in range(attempts)]
            with (
                self.subTest(code=code),
                patch("rpc_evidence.open_request", side_effect=replies) as send,
                patch("time.sleep") as sleep,
            ):
                with self.assertRaisesRegex(RuntimeError, str(code)):
                    self.rpc().call("eth_chainId", [])
                self.assertEqual(send.call_count, attempts)
                self.assertEqual(sleep.call_count, attempts - 1)

    def test_two_batches_at_one_hash_then_replay_without_rpc(self):
        block_hash = "0x" + "ab" * 32
        header = {"number": "0x2a", "hash": block_hash, "baseFeePerGas": "0x7"}
        factories = batch_reply([1], [2])
        pairs = batch_reply([int(USDC, 16)], [10, 20, 0], [int(WETH, 16)], [30, 40, 0])
        # A maintainer may overlay the evidence on older decoded snapshots.
        (self.data_dir / "block-42.json").write_text('{"pools": []}')
        with self.assertRaisesRegex(RuntimeError, "offline evidence"):
            read_snapshot(self.rpc(offline=True), 42)
        replies = [rpc_reply(id=n, result=value) for n, value in enumerate((header, factories, pairs), 1)]
        with patch("rpc_evidence.open_request", side_effect=replies) as send:
            result = read_snapshot(self.rpc(), 42)
        with patch("rpc_evidence.open_request", side_effect=AssertionError("unexpected request")):
            self.assertEqual(read_snapshot(self.rpc(offline=True), 42), result)
        self.assertEqual(result, (42, block_hash, 7, [
            ("Uniswap V2", f"0x{1:040x}", 10, 20),
            ("SushiSwap", f"0x{2:040x}", 40, 30),
        ]))
        header_call, *batches = [json.loads(sent.args[0].data) for sent in send.call_args_list]
        self.assertEqual(header_call["method"], "eth_getBlockByNumber")
        self.assertEqual(header_call["params"], ["0x2a", False])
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
            contract_call, block = request["params"]
            self.assertEqual(request["method"], "eth_call")
            self.assertEqual(block, {"blockHash": block_hash, "requireCanonical": True})
            self.assertEqual(contract_call["to"], MULTICALL3)
            self.assertEqual(contract_call["data"], expected_data)

    def test_cached_and_replacement_blocks_keep_their_own_hash_and_fee(self):
        first = {"number": "0x2a", "hash": "0x" + "ab" * 32, "baseFeePerGas": "0x7"}
        second = {"number": "0x2a", "hash": "0x" + "cd" * 32, "baseFeePerGas": "0x8"}
        # Both latest polls discover height 42, first before and then after a reorg.
        replies = [rpc_reply(id=n, result=value) for n, value in enumerate(("0x2a", first, "0x2a", second), 1)]
        rpc = self.rpc()
        with (
            patch("rpc_evidence.open_request", side_effect=replies) as send,
            patch("gap.read_pools", return_value=[]) as collect,
        ):
            original = read_snapshot(rpc)
            replay = read_snapshot(self.rpc(offline=True), 42)
            replacement = read_snapshot(rpc)
            refreshed = read_snapshot(self.rpc(offline=True), 42)
        self.assertEqual(original, (42, first["hash"], 7, []))
        self.assertEqual(replay, original)
        self.assertEqual(replacement, (42, second["hash"], 8, []))
        self.assertEqual(refreshed, replacement)
        self.assertEqual(send.call_count, 4)
        self.assertEqual([c.args[1] for c in collect.call_args_list],
                         [first["hash"], first["hash"], second["hash"], second["hash"]])
