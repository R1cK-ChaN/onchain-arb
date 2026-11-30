"""Offline tests for the RPC reader and its receipts and state caches."""

import io
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

from chain import Reader, decode_aggregate3, encode_aggregate3, validate_block, word


def block_fixture():
    block_hash = "0x" + "ab" * 32
    header = {
        "number": "0x10", "parentHash": "0x" + "cd" * 32, "hash": block_hash,
        "transactions": ["tx0", "tx1"], "gasUsed": "0x12", "logsBloom": "0x0",
    }
    receipts = [
        {"transactionIndex": hex(i), "transactionHash": tx, "blockHash": block_hash,
         "blockNumber": "0x10", "gasUsed": "0x9", "cumulativeGasUsed": hex(9 * (i + 1)),
         "logs": [], "logsBloom": "0x" + "00" * 256}
        for i, tx in enumerate(header["transactions"])
    ]
    return header, receipts


class BlockTests(unittest.TestCase):
    def test_missing_or_foreign_receipt_fails(self):
        header, receipts = block_fixture()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            validate_block(16, header, receipts[:-1])
        for field, value in (
            ("blockHash", "other"), ("blockNumber", "0xf"),
            ("transactionHash", "tx0"), ("transactionIndex", "0x0"), ("gasUsed", "0x8"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_block(16, header, [receipts[0], dict(receipts[1], **{field: value})])

    def test_disconnected_header_fails(self):
        header, receipts = block_fixture()
        with self.assertRaisesRegex(ValueError, "parent"):
            validate_block(16, header, receipts, parent="other")

    def test_misplaced_log_fails(self):
        header, receipts = block_fixture()
        log = {"logIndex": "0x0", "transactionHash": "tx0", "blockHash": header["hash"]}
        receipts[0]["logs"] = [log]
        receipts[0]["logsBloom"] = "0x" + "00" * 255 + "07"
        header["logsBloom"] = receipts[0]["logsBloom"]
        self.assertEqual(validate_block(16, header, receipts), receipts)
        for field, value in (("logIndex", "0x1"), ("transactionHash", "tx1"), ("removed", True)):
            receipts[0]["logs"] = [dict(log, **{field: value})]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "mismatched log"):
                validate_block(16, header, receipts)

    def test_clearing_last_logging_receipt_fails(self):
        header, receipts = block_fixture()
        receipt = receipts[0]
        receipt["logs"] = [
            {"logIndex": hex(i), "transactionHash": "tx0", "blockHash": header["hash"]}
            for i in range(3)
        ]
        receipt["logsBloom"] = "0x" + "00" * 255 + "07"
        header["logsBloom"] = receipt["logsBloom"]
        self.assertEqual(validate_block(16, header, receipts), receipts)
        receipt["logs"].clear()
        with self.assertRaisesRegex(ValueError, "bloom"):
            validate_block(16, header, receipts)

    def test_header_bloom_rejects_all_silent_receipts(self):
        header, receipts = block_fixture()
        header["logsBloom"] = "0x7"
        with self.assertRaisesRegex(ValueError, "block bloom"):
            validate_block(16, header, receipts)

    def test_header_bloom_matches_union_of_receipt_bits(self):
        header, receipts = block_fixture()
        for index, (receipt, bloom) in enumerate(zip(receipts, ("0x3", "0x6"))):
            receipt["logsBloom"] = bloom
            receipt["logs"] = [{"logIndex": hex(index), "transactionHash": receipt["transactionHash"],
                                "blockHash": header["hash"]}]
        header["logsBloom"] = "0x7"
        self.assertEqual(validate_block(16, header, receipts), receipts)
        header["logsBloom"] = "0x3"
        with self.assertRaisesRegex(ValueError, "block bloom"):
            validate_block(16, header, receipts)

    def test_cached_block_round_trip_and_missing_block(self):
        header, receipts = block_fixture()
        with tempfile.TemporaryDirectory() as path:
            online = Reader("http://example.invalid", path)
            online._request = Mock(side_effect=[["0x2105"], [header, receipts[::-1]]])
            self.assertEqual(list(online.blocks(16, 16)), [(header, receipts)])
            online._request.assert_called_with([
                ("eth_getBlockByNumber", ["0x10", False]), ("eth_getBlockReceipts", ["0x10"]),
            ])
            offline = Reader(None, path, offline=True)
            offline._request = Mock(side_effect=AssertionError("touched network"))
            self.assertEqual(list(offline.blocks(16, 16)), [(header, receipts)])
            with self.assertRaisesRegex(RuntimeError, "missing cached block 17"):
                list(offline.blocks(16, 17))

    def test_wrong_chain_leaves_cache_empty(self):
        with tempfile.TemporaryDirectory() as path:
            reader = Reader(None, path)
            reader._request = Mock(return_value=["0x1"])
            with self.assertRaisesRegex(ValueError, "chain ID"):
                list(reader.blocks(16, 16))
            self.assertEqual(list(Path(path).iterdir()), [])

    def test_end_hash_check_detects_reorg_and_skips_network_offline(self):
        header, _ = block_fixture()
        reader = Reader(None, ".")
        reader._request = Mock(side_effect=[
            ["0x2105"], [header], [dict(header, hash="0x" + "ff" * 32)],
        ])
        reader.check_end_hash(header)
        reader._request.assert_called_with([("eth_getBlockByNumber", ["0x10", False])])
        with self.assertRaisesRegex(ValueError, "cached hash for block 16"):
            reader.check_end_hash(header)
        reader.offline = True
        reader.check_end_hash(header)
        self.assertEqual(reader._request.call_count, 3)


class StateTests(unittest.TestCase):
    def test_calls_pin_state_and_cache_per_address(self):
        header, _ = block_fixture()
        addresses = ["0x" + word(i)[-40:] for i in (1, 2, 3)]
        with tempfile.TemporaryDirectory() as path:
            reader = Reader(None, path)
            reader._request = Mock(side_effect=[
                ["0x2105"], ["0x", "0x00", "0xef0100" + "01" * 20],
            ])
            flags = reader.contracts(addresses, header)
            self.assertEqual(flags, dict(zip(addresses, [False, True, False])))
            selector = {"blockHash": header["hash"], "requireCanonical": True}
            reader._request.assert_called_with([("eth_getCode", [to, selector]) for to in addresses])
            offline = Reader(None, path, offline=True)
            offline._request = Mock(side_effect=AssertionError("touched network"))
            self.assertEqual(offline.contracts([addresses[1]], header), {addresses[1]: True})
            with self.assertRaisesRegex(RuntimeError, "missing cached contract"):
                offline.contracts(addresses, dict(header, hash="other-block"))

    def test_multicall_encodes_calldata_and_preserves_failed_result(self):
        target = "0x" + "ab" * 20
        calls = [(target, "0x12345678"), (target, "0xff")]
        expected = "0x82ad56cb" + word(32) + word(2) + word(64) + word(224)
        for _, data in calls:
            expected += (word(int(target, 16)) + word(1) + word(96)
                         + word((len(data) - 2) // 2) + data[2:].ljust(64, "0"))
        self.assertEqual(encode_aggregate3(calls), expected)
        payload = "0x" + "".join(map(word, [32, 2, 64, 192, 1, 64, 32, 999, 0, 64, 0]))
        with tempfile.TemporaryDirectory() as path:
            reader = Reader(None, path)
            reader._request = Mock(side_effect=[["0x2105"], [payload]])
            header, _ = block_fixture()
            self.assertEqual(reader.multicall(calls, header), ["0x" + word(999), None])
            reader.offline = True
            self.assertEqual(reader.multicall(calls[::-1], header), [None, "0x" + word(999)])
            self.assertEqual(reader._request.call_count, 2)
        with self.assertRaises(ValueError):
            decode_aggregate3(payload[:-2], 2)


class TransportTests(unittest.TestCase):
    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_http_429_backs_off_and_batch_results_follow_ids(self, urlopen, sleep):
        response = io.BytesIO(b'[{"jsonrpc":"2.0","id":2,"result":"b"},'
                              b'{"jsonrpc":"2.0","id":1,"result":"a"}]')
        response.headers = {}
        urlopen.side_effect = [
            urllib.error.HTTPError("http://example.invalid", 429, "", {"Retry-After": "7"}, None),
            response,
        ]
        reader = Reader("http://example.invalid", ".")
        self.assertEqual(reader._request([("eth_getCode", []), ("eth_getCode", [])]), ["a", "b"])
        sleep.assert_any_call(7)
