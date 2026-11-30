"""Offline checks for complete receipt batches and finality on Base."""

import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError

import chain


def digest(n):
    return f"0x{n:064x}"


def header(number):
    ms = 100_000 + number * 200
    return {"number": hex(number), "hash": digest(number), "parentHash": digest(number - 1),
            "timestamp": hex(ms // 1000), "timestampMs": hex(ms),
            "transactions": [], "gasUsed": "0x0", "logsBloom": "0x0"}


def with_receipts():
    h = header(2)
    h.update(transactions=[digest(100), digest(101)], gasUsed="0x3", logsBloom="0x30")
    receipts = []
    for i, tx in enumerate(h["transactions"]):
        identity = {"blockHash": h["hash"], "blockNumber": h["number"], "transactionHash": tx,
                    "transactionIndex": hex(i)}
        receipt = dict(identity, status="0x1", type="0x2", gasUsed=hex(i + 1),
                       effectiveGasPrice="0xb", cumulativeGasUsed=hex(1 if i == 0 else 3),
                       logsBloom=hex(16 << i), l1Fee="0x19", operatorFeeScalar="0x1",
                       operatorFeeConstant="0x2", daFootprintGasScalar="0x3", to=None)
        receipt["from"] = "0x" + "ac" * 20
        receipt["logs"] = [dict(identity, address=receipt["from"], topics=[digest(900)],
                                data="0x", logIndex=hex(i), removed=False)]
        receipts.append(receipt)
    return h, receipts


class ReceiptTests(unittest.TestCase):
    def test_sorted_receipts_all_fields_and_all_log_topics(self):
        h, receipts = with_receipts()
        result = chain.checked_block(2, h, receipts[::-1], receipts[1])
        self.assertEqual(result["number"], 2)
        self.assertEqual(result["timestampMs"], 100_400)
        self.assertEqual([r["transactionIndex"] for r in result["receipts"]], ["0x0", "0x1"])
        item = result["receipts"][0]
        for key in ("type", "l1Fee", "operatorFeeConstant", "operatorFeeScalar", "daFootprintGasScalar"):
            self.assertEqual(item[key], receipts[0][key])
        self.assertEqual(item["logs"][0]["topics"], [digest(900)])

    def test_identity_index_count_gas_and_blooms(self):
        damage = [
            lambda h, r: r.pop(),
            lambda h, r: h["transactions"].__setitem__(0, h["transactions"][1]),
            lambda h, r: r[0].update(transactionHash=digest(999)),
            lambda h, r: r[1].update(transactionIndex="0x0"),
            lambda h, r: r[1]["logs"][0].update(blockNumber="0x4"),
            lambda h, r: r[1]["logs"][0].update(logIndex="0x0"),
            lambda h, r: r[0]["logs"][0].update(removed=True),
            lambda h, r: r[1].update(cumulativeGasUsed="0x2"),
            lambda h, r: h.update(gasUsed="0x4"),
            lambda h, r: r[1].update(logs=[]),
            lambda h, r: h.update(logsBloom="0x10"),
        ]
        for i, corrupt in enumerate(damage):
            with self.subTest(case=i):
                h, receipts = with_receipts()
                reference = copy.deepcopy(receipts[-1])
                corrupt(h, receipts)
                with self.assertRaises(ValueError):
                    chain.checked_block(2, h, receipts, reference)

    def test_independent_receipt_catches_missing_suffix(self):
        h, receipts = with_receipts()
        # A repeated last log sets the same bloom bits as the preceding one.
        reference = copy.deepcopy(receipts[-1])
        reference["logs"].append(dict(reference["logs"][0], logIndex="0x2"))
        for wrong in (None, reference, dict(receipts[-1], transactionIndex="0x0")):
            with self.assertRaisesRegex(ValueError, "final log-bearing"):
                chain.checked_block(2, h, receipts, wrong)

    def test_download_checks_last_log_even_with_a_later_empty_receipt(self):
        h, receipts = with_receipts()
        h["logsBloom"] = "0x10"
        receipts[-1].update(logsBloom="0x0", logs=[])
        with patch.object(chain, "rpc_batch", side_effect=[[h, receipts], [receipts[0]]]) as rpc:
            self.assertEqual(len(chain.download_blocks([2])[2]["receipts"]), 2)
        rpc.assert_called_with([("eth_getTransactionReceipt", [digest(100)])])


class WindowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        data = patch.object(chain, "DATA", self.root)
        data.start()
        self.addCleanup(data.stop)

    @staticmethod
    def reply(calls):
        replies = []
        for method, params in calls:
            if method == "eth_chainId":
                replies.append(hex(8453))
            elif method == "eth_getBlockByNumber":
                replies.append(header(4 if params[0] == "finalized" else int(params[0], 16)))
            else:
                assert method == "eth_getBlockReceipts"
                replies.append([])
        return replies

    def test_replay_uses_finalized_boundary_and_preceding_milliseconds(self):
        with patch.object(chain, "rpc_batch", side_effect=self.reply) as rpc:
            observed = chain.load_window(2, 4, expected_end_hash=digest(4))
            self.assertEqual(rpc.call_count, 2)
            parent, blocks = observed
            self.assertEqual([b["number"] for b in blocks], [2, 3, 4])
            self.assertEqual(blocks[-1]["timestampMs"] - parent["timestampMs"], 600)
            self.assertEqual(chain.load_window(2, 4), observed)
            self.assertEqual(rpc.call_count, 3)  # One batch to reconfirm the boundaries.
        with patch.object(chain, "rpc_batch", side_effect=AssertionError("network used")):
            self.assertEqual(chain.load_window(2, 4, offline=True), observed)
            with self.assertRaisesRegex(ValueError, "end hash"):
                chain.load_window(2, 4, offline=True, expected_end_hash=digest(9))
            (self.root / "blocks" / "3.json.gz").unlink()
            with self.assertRaises(FileNotFoundError):
                chain.load_window(2, 4, offline=True)

    def test_wrong_chain_end_or_unfinalized_range_stops_before_receipts(self):
        cases = [[hex(1), header(4), header(1), header(4)],
                 [hex(8453), header(3), header(1), header(4)],
                 [hex(8453), dict(header(4), hash=digest(7)), header(1), header(4)]]
        for result in cases:
            with patch.object(chain, "rpc_batch", return_value=result) as rpc:
                with self.assertRaisesRegex(ValueError, "finalized"):
                    chain.load_window(2, 4)
                self.assertEqual(rpc.call_count, 1)
        with self.assertRaises(FileNotFoundError):
            chain.load_window(2, 4, offline=True)

    def test_disconnected_cache_is_refetched_and_disconnect_in_live_data_fails(self):
        with patch.object(chain, "rpc_batch", side_effect=self.reply):
            parent, blocks = chain.load_window(2, 4)
            bad = dict(blocks[1], hash=digest(20))
            chain.save_cache(self.root / "blocks" / "3.json.gz", bad)
            with self.assertRaisesRegex(ValueError, "does not connect"):
                chain.load_window(2, 4, offline=True)
            self.assertEqual(chain.load_window(2, 4), (parent, blocks))

        def wrong_parent(calls):
            results = self.reply(calls)
            if calls[0][0] == "eth_chainId":
                results[2]["hash"] = digest(50)
            return results

        with patch.object(chain, "rpc_batch", side_effect=wrong_parent):
            with self.assertRaisesRegex(ValueError, "preceding header"):
                chain.load_window(2, 4)


def response(body):
    stream = io.BytesIO(json.dumps(body).encode())
    stream.headers = {}
    return stream


class RpcTests(unittest.TestCase):
    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_limit_retries_and_correct_batch_order(self, open_url, sleep):
        open_url.side_effect = [
            HTTPError(chain.RPC_URL, 429, "slow down", {"Retry-After": "9"}, None),
            response({"id": 1, "error": {"message": "rate limit"}}),
            response([{"id": 2, "result": "second"}, {"id": 1, "result": "first"}]),
        ]
        self.assertEqual(chain.rpc_batch([("eth_chainId", []), ("eth_chainId", [])]),
                         ["first", "second"])
        self.assertEqual(sleep.call_args_list, [call(0.3), call(9), call(0.3), call(4), call(0.3)])

    @patch("chain.time.sleep")
    @patch("chain.urllib.request.urlopen")
    def test_partial_or_duplicate_batch_fails(self, open_url, sleep):
        item = {"id": 1, "result": "0x0"}
        for invalid in ([item], [item, item]):
            open_url.return_value = response(invalid)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                chain.rpc_batch([("eth_chainId", []), ("eth_chainId", [])])


if __name__ == "__main__":
    unittest.main()
