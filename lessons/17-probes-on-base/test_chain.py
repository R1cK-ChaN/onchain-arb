"""Offline tests for the RPC reader and its receipts and state caches."""

import io
import json
import tempfile
import unittest
from unittest.mock import patch

from chain import Reader, decode_aggregate3, encode_aggregate3, validate_block, word


URL = "https://example.invalid"


def rpc_reply(methods):
    """A fake transport serving JSON-RPC fixture values in reverse response order."""
    def open_request(post):
        body = json.loads(post.data)
        batch = body if isinstance(body, list) else [body]
        replies = []
        for entry in reversed(batch):
            result = methods[entry["method"]](entry["params"])
            replies.append({"jsonrpc": "2.0", "id": entry["id"], "result": result})
        reply = replies if isinstance(body, list) else replies[0]
        response = io.BytesIO(json.dumps(reply).encode())
        response.headers = {}
        response.status = 200
        return response
    return open_request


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

    @patch("evidence.time.sleep")
    def test_cached_block_round_trip_and_missing_block(self, _):
        header, receipts = block_fixture()
        with tempfile.TemporaryDirectory() as path:
            methods = {"eth_chainId": lambda params: "0x2105",
                       "eth_getBlockByNumber": lambda params: header,
                       "eth_getBlockReceipts": lambda params: list(reversed(receipts))}
            with patch("evidence.open_request", side_effect=rpc_reply(methods)) as request:
                self.assertEqual(list(Reader(URL, path).blocks(16, 16)), [(header, receipts)])
                self.assertEqual(request.call_count, 2)
            with patch("evidence.open_request", side_effect=AssertionError("touched network")):
                offline = Reader(URL, path, offline=True)
                self.assertEqual(list(offline.blocks(16, 16)), [(header, receipts)])
                with self.assertRaisesRegex(RuntimeError, "missing complete offline evidence"):
                    list(offline.blocks(16, 17))

    @patch("evidence.time.sleep")
    def test_overlapping_window_reuses_complete_batched_raw_replies(self, _):
        def header(params):
            number = int(params[0], 16)
            return {"number": hex(number), "hash": f"0x{number:064x}",
                    "parentHash": f"0x{number - 1:064x}", "gasUsed": "0x0",
                    "transactions": [], "logsBloom": "0x0"}
        methods = {"eth_chainId": lambda params: "0x2105", "eth_getBlockByNumber": header,
                   "eth_getBlockReceipts": lambda params: []}
        with tempfile.TemporaryDirectory() as path:
            with patch("evidence.open_request", side_effect=rpc_reply(methods)) as request:
                blocks = list(Reader(URL, path).blocks(16, 21))
                calls = [json.loads(call.args[0].data) for call in request.call_args_list]
                self.assertEqual([len(batch) for batch in calls[1:]], [10, 2])
            with patch("evidence.open_request", side_effect=AssertionError("touched network")):
                self.assertEqual(list(Reader(URL, path, offline=True).blocks(18, 20)), blocks[2:5])

    @patch("evidence.time.sleep")
    def test_invalid_bloom_in_a_raw_reply_fails_online_and_offline(self, _):
        header, receipts = block_fixture()
        receipts[0]["logsBloom"] = "0x1"
        methods = {"eth_chainId": lambda params: "0x2105", "eth_getBlockByNumber": lambda params: header,
                   "eth_getBlockReceipts": lambda params: receipts}
        with tempfile.TemporaryDirectory() as path:
            with patch("evidence.open_request", side_effect=rpc_reply(methods)):
                with self.assertRaisesRegex(ValueError, "bloom disagrees with logs"):
                    list(Reader(URL, path).blocks(16, 16))
            with self.assertRaisesRegex(ValueError, "bloom disagrees with logs"):
                list(Reader(URL, path, offline=True).blocks(16, 16))

    @patch("evidence.time.sleep")
    def test_wrong_chain_stops_before_getting_blocks(self, _):
        with tempfile.TemporaryDirectory() as path:
            methods = {"eth_chainId": lambda params: "0x1"}
            with patch("evidence.open_request", side_effect=rpc_reply(methods)) as request:
                with self.assertRaisesRegex(ValueError, "chain ID"):
                    list(Reader(URL, path).blocks(16, 16))
                self.assertEqual(request.call_count, 1)
            with self.assertRaisesRegex(ValueError, "chain ID"):
                list(Reader(URL, path, offline=True).blocks(16, 16))

    @patch("evidence.time.sleep")
    def test_end_hash_check_detects_reorg_online_and_offline(self, _):
        header, _ = block_fixture()
        states = iter([header, dict(header, hash="0x" + "ff" * 32)])
        methods = {"eth_chainId": lambda params: "0x2105",
                   "eth_getBlockByNumber": lambda params: next(states)}
        with tempfile.TemporaryDirectory() as path:
            reader = Reader(URL, path)
            with patch("evidence.open_request", side_effect=rpc_reply(methods)) as request:
                reader.check_end_hash(header)
                with self.assertRaisesRegex(ValueError, "cached hash for block 16"):
                    reader.check_end_hash(header)
                self.assertEqual(request.call_count, 3)
            with self.assertRaisesRegex(ValueError, "cached hash for block 16"):
                Reader(URL, path, offline=True).check_end_hash(header)


class StateTests(unittest.TestCase):
    @patch("evidence.time.sleep")
    def test_calls_pin_state_and_replay_a_subset_of_a_batch(self, _):
        header, _ = block_fixture()
        addresses = ["0x" + word(i)[-40:] for i in (1, 2, 3)]
        codes = dict(zip(addresses, ["0x", "0x00", "0xef0100" + "01" * 20]))
        def get_code(params):
            to, selector = params
            self.assertEqual(selector, {"blockHash": header["hash"], "requireCanonical": True})
            return codes[to]
        methods = {"eth_chainId": lambda params: "0x2105", "eth_getCode": get_code}
        with tempfile.TemporaryDirectory() as path:
            reader = Reader(URL, path)
            with patch("evidence.open_request", side_effect=rpc_reply(methods)) as request:
                self.assertEqual(reader.contracts(addresses, header),
                                 dict(zip(addresses, [False, True, False])))
                self.assertEqual(request.call_count, 2)
            offline = Reader(URL, path, offline=True)
            self.assertEqual(offline.contracts([addresses[1]], header), {addresses[1]: True})
            with self.assertRaisesRegex(RuntimeError, "missing complete offline evidence"):
                offline.contracts(addresses, dict(header, hash="0x" + "cc" * 32))

    @patch("evidence.time.sleep")
    def test_multicall_encodes_calldata_and_preserves_failed_result(self, _):
        target = "0x" + "ab" * 20
        calls = [(target, "0x12345678"), (target, "0xff")]
        expected = "0x82ad56cb" + word(32) + word(2) + word(64) + word(224)
        for _, data in calls:
            expected += (word(int(target, 16)) + word(1) + word(96)
                         + word((len(data) - 2) // 2) + data[2:].ljust(64, "0"))
        self.assertEqual(encode_aggregate3(calls), expected)
        payload = "0x" + "".join(map(word, [32, 2, 64, 192, 1, 64, 32, 999, 0, 64, 0]))
        with tempfile.TemporaryDirectory() as path:
            header, _ = block_fixture()
            def eth_call(params):
                self.assertEqual(params[0]["data"], expected)
                self.assertEqual(params[1], {"blockHash": header["hash"], "requireCanonical": True})
                return payload
            methods = {"eth_chainId": lambda params: "0x2105", "eth_call": eth_call}
            with patch("evidence.open_request", side_effect=rpc_reply(methods)) as request:
                self.assertEqual(Reader(URL, path).multicall(calls, header), ["0x" + word(999), None])
                self.assertEqual(request.call_count, 2)
            reader = Reader(URL, path, offline=True)
            self.assertEqual(reader.multicall(calls[::-1], header), [None, "0x" + word(999)])
        with self.assertRaises(ValueError):
            decode_aggregate3(payload[:-2], 2)
