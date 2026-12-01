"""Check coverage, pinning and report units without contacting an endpoint."""

from copy import deepcopy
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import census
import chain
from detect import V2_TOPIC, receipt_cycle


def synthetic_block():
    header = {
        "number": "0xa", "hash": "block-a", "parentHash": "block-9",
        "timestamp": "0x1234", "transactions": ["plain", "round-trip"],
        "logsBloom": "0x1",
    }
    receipts = []
    for i, tx in enumerate(header["transactions"]):
        receipts.append({
            "blockNumber": "0xa", "blockHash": "block-a", "transactionIndex": hex(i),
            "transactionHash": tx, "status": "0x1", "from": "sender", "to": "router",
            "gasUsed": "0x5208", "effectiveGasPrice": "0x2", "logs": [],
            "logsBloom": "0x1" if tx == "round-trip" else "0x0",
        })
    pools = {}
    for i, amounts in enumerate([(100, 0, 0, 200), (0, 200, 105, 0)]):
        pool = f"0x{i + 1:040x}"
        pools[pool] = (census.WETH, "other token")
        receipts[1]["logs"].append({
            "blockNumber": "0xa", "blockHash": "block-a", "transactionIndex": "0x1",
            "transactionHash": "round-trip", "logIndex": hex(i), "address": pool,
            "topics": [V2_TOPIC, f"0x{1:064x}", f"0x{2:064x}"],
            "data": "0x" + "".join(f"{n:064x}" for n in amounts),
        })
    return header, receipts, pools


def individual_receipts(receipts):
    by_call = {("eth_getTransactionReceipt", r["transactionHash"]): r for r in receipts}

    def reply(calls):
        return [by_call[method, tx] for method, (tx,) in calls]

    return reply


class CensusTest(unittest.TestCase):
    def test_cli_replays_the_complete_report_without_network(self):
        header, receipts, _ = synthetic_block()
        # Four successful ABI returns: the two pools each hold WETH and token 7.
        tokens = (int(census.WETH, 16), 7) * 2
        words = [32, 4, 128, 256, 384, 512]
        for token in tokens:
            words.extend([1, 64, 32, token])
        results = {
            "eth_getBlockByNumber": header,
            "eth_getBlockReceipts": receipts,
            "eth_getTransactionReceipt": receipts[-1],
            "eth_call": "0x" + "".join(f"{word:064x}" for word in words),
        }

        def rpc(calls, *args):
            return [results[method] for method, _ in calls]

        args = ["census.py", "--blocks", "10", "10"]
        with tempfile.TemporaryDirectory() as directory, patch.object(chain, "DATA", Path(directory)):
            with patch.object(chain, "rpc_batch", side_effect=rpc), patch("sys.argv", args), \
                    redirect_stdout(io.StringIO()) as online:
                census.main()
            with patch.object(chain, "rpc_batch", side_effect=AssertionError("network access")), \
                    patch("sys.argv", [*args, "--offline"]), redirect_stdout(io.StringIO()) as offline:
                census.main()
        self.assertEqual(offline.getvalue(), online.getvalue())
        report = json.loads(offline.getvalue())
        self.assertEqual(report["receipts"], 2)
        self.assertEqual(report["final_log_check_blocks"], 1)
        self.assertEqual(report["final_receipt_pairs_checked"], 1)
        match, = report["transactions"]
        self.assertEqual((match["hash"], match["gross_raw"]), ("round-trip", 5))

    def test_scan_counts_every_receipt_and_charges_only_the_matched_transaction(self):
        header, receipts, pairs = synthetic_block()
        with patch.object(chain, "rpc_batch", return_value=[receipts[1]]) as rpc:
            block = chain.compact_block(10, header, list(reversed(receipts)))
        rpc.assert_called_once_with([("eth_getTransactionReceipt", ["round-trip"])])
        with patch.object(chain, "get_block", return_value=block), \
             patch.object(chain, "get_pairs", return_value=pairs) as read_pairs:
            report = census.scan(10, 10, offline=True, end_hash="block-a")
        read_pairs.assert_called_once_with(10, "block-a", set(pairs), offline=True)
        self.assertEqual(report["receipts"], 2)
        self.assertEqual(report["transactions_by_pool_count"], {2: 1})
        self.assertEqual(report["transactions_by_sender"], {"sender": 1})
        self.assertEqual(report["transactions_by_target"], {"router": 1})
        self.assertEqual(report["position_counts"], {"first": 0, "first_three": 1, "first_tenth": 0})
        row, = report["transactions"]
        self.assertEqual((row["hash"], row["position"], row["fee_wei"]), ("round-trip", 2, 42_000))
        self.assertEqual(row["gross_weth"], "0.000000000000000005")
        self.assertEqual(report["weth_gross_above_own_fee"], 0)

    def test_partial_mismatched_or_duplicate_receipts_rejected(self):
        header, receipts, _ = synthetic_block()
        bad_logs = deepcopy(receipts)
        bad_logs[1]["logs"][0]["blockHash"] = "another block"
        for bad in (receipts[:1], [receipts[0], receipts[0]], bad_logs):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                chain.compact_block(10, header, bad)

    def test_missing_final_swap_rejected_even_with_consecutive_indices(self):
        header, receipts, _ = synthetic_block()
        # More than one batch of trailing transactions emits no logs.
        for index in range(2, 12):
            tx = f"trailing-{index}"
            header["transactions"].append(tx)
            receipts.append(dict(receipts[0], transactionIndex=hex(index), transactionHash=tx))
        with patch.object(chain, "rpc_batch", side_effect=individual_receipts(receipts)):
            self.assertEqual(len(chain.compact_block(10, header, receipts)["receipts"]), 12)
        for repeated in (False, True):
            if repeated:
                # Repeating a log adds no new bits to its receipt's bloom.
                receipts[1]["logs"].append(dict(receipts[1]["logs"][-1], logIndex="0x2"))
            truncated = deepcopy(receipts)
            truncated[1]["logs"].pop()
            with self.subTest(repeated=repeated), \
                 patch.object(chain, "rpc_batch", side_effect=individual_receipts(receipts)), \
                 self.assertRaisesRegex(ValueError, "final log"):
                chain.compact_block(10, header, truncated)

    def test_missing_last_cycle_rejected_when_receipt_blooms_overlap(self):
        header, receipts, pairs = synthetic_block()
        first, last = receipts
        first["logsBloom"] = last["logsBloom"]
        first["logs"] = [
            dict(log, transactionIndex="0x0", transactionHash=first["transactionHash"])
            for log in last["logs"]
        ]
        for index, log in enumerate(last["logs"], start=2):
            log["logIndex"] = hex(index)
        with patch.object(chain, "rpc_batch", side_effect=individual_receipts(receipts)):
            full = chain.compact_block(10, header, receipts)
            with patch.object(chain, "get_block", return_value=full), \
                 patch.object(chain, "get_pairs", return_value=pairs):
                self.assertEqual(census.scan(10, 10)["arbitrages"], 2)
            # Both cycles used the same pools and topics. The header bloom still matches.
            truncated = [first, dict(last, logs=[], logsBloom="0x0")]
            with self.assertRaisesRegex(ValueError, "final log"):
                chain.compact_block(10, header, truncated)

    def test_final_log_check_requires_receipt_from_same_transaction_and_block(self):
        header, receipts, _ = synthetic_block()
        first, last = receipts[1]["logs"]
        for changes in ({"blockHash": "orphan"}, {"transactionHash": "other"}, {"logs": []},
                        {"logs": [first, dict(last, logIndex="0x2")]},
                        {"logs": [first, dict(last, transactionHash="other")]}):
            with self.subTest(changes=changes), \
                 patch.object(chain, "rpc_batch", return_value=[dict(receipts[1], **changes)]), \
                 self.assertRaisesRegex(ValueError, "final log"):
                chain.compact_block(10, header, receipts)

    def test_final_receipt_checks_swap_output_and_removal_flag(self):
        header, receipts, pairs = synthetic_block()
        bulk = receipts[-1]
        first, last = bulk["logs"]
        data = "0x" + "".join(f"{amount:064x}" for amount in (0, 200, 100, 0))
        break_even = dict(bulk, logs=[first, dict(last, data=data)])
        removed = dict(bulk, logs=[first, dict(last, removed=True)])
        self.assertEqual(receipt_cycle(bulk, pairs)[0], "arbitrage")
        self.assertEqual(receipt_cycle(break_even, pairs)[0], "no_gain")
        for field, separate in (("data", break_even), ("removed", removed)):
            with self.subTest(field=field), \
                 patch.object(chain, "rpc_batch", return_value=[separate]), \
                 self.assertRaisesRegex(ValueError, "final log"):
                chain.compact_block(10, header, receipts)

    def test_final_receipt_checks_an_earlier_non_swap_log(self):
        header, receipts, _ = synthetic_block()
        bulk = receipts[-1]
        first, last = bulk["logs"]
        first["topics"] = []
        separate = dict(bulk, logs=[dict(first, address=last["address"]), last])
        with patch.object(chain, "rpc_batch", return_value=[separate]), \
             self.assertRaisesRegex(ValueError, "final log"):
            chain.compact_block(10, header, receipts)

    def test_all_logs_missing_rejected_and_truly_empty_block_accepted(self):
        header, receipts, _ = synthetic_block()
        receipts[1]["logs"].clear()
        with patch.object(chain, "rpc_batch") as rpc:
            with self.assertRaisesRegex(ValueError, "bloom"):
                chain.compact_block(10, header, receipts)
            receipts[1]["logsBloom"] = "0x0"
            with self.assertRaisesRegex(ValueError, "bloom"):
                chain.compact_block(10, header, receipts)
            header["logsBloom"] = "0x0"
            self.assertEqual(len(chain.compact_block(10, header, receipts)["receipts"]), 2)
            header["transactions"] = []
            self.assertEqual(chain.compact_block(10, header, [])["receipts"], [])
        rpc.assert_not_called()

    def test_wrong_end_hash_and_broken_parent_link_rejected(self):
        header, receipts, pairs = synthetic_block()
        with patch.object(chain, "rpc_batch", return_value=[receipts[1]]):
            first = chain.compact_block(10, header, receipts)
        wrong_parent = dict(first, number=11, parentHash="another block")
        with patch.object(chain, "get_block", return_value=first), self.assertRaises(ValueError):
            census.scan(10, 10, end_hash="another block")
        with patch.object(chain, "get_block", side_effect=[first, wrong_parent]), \
             patch.object(chain, "get_pairs", return_value=pairs), self.assertRaises(ValueError):
            census.scan(10, 11)

    def test_weth_median_and_fees_keep_currencies_separate(self):
        base = {
            "block": 10, "pools": 2, "sender": "sender", "target": None, "position": 1,
            "transactions_in_block": 20, "start_token": census.WETH, "gross_raw": 4, "fee_wei": 1,
        }
        report = census.summarize([base, dict(base, gross_raw=7), dict(base, start_token="other")])
        self.assertEqual(report["median_gross_weth"], "0.0000000000000000055")
        self.assertEqual(report["gross_by_start_token"]["other"], {"total_raw": 4, "transactions": 1})
        self.assertEqual(report["gross_by_start_token"][census.WETH]["total_raw"], 11)
        self.assertEqual(report["total_execution_fee_wei"], 3)
        self.assertIsNone(census.summarize([])["median_gross_weth"])


class CacheReorgTest(unittest.TestCase):
    def test_online_scan_refreshes_replaced_block_with_or_without_end_pin(self):
        for end_hash in (None, "replacement"):
            with self.subTest(end_hash=end_hash), tempfile.TemporaryDirectory() as directory:
                header = {
                    "number": "0xb", "hash": "original", "parentHash": "block-a",
                    "timestamp": "0x1234", "transactions": [], "logsBloom": "0x0",
                }
                receipts = []
                replies = {"eth_getBlockByNumber": header, "eth_getBlockReceipts": receipts}

                def reply(calls):
                    return [replies[method] for method, _ in calls]

                with patch.object(chain, "DATA", Path(directory)), \
                     patch.object(chain, "rpc_batch", side_effect=reply) as rpc:
                    original = census.scan(11, 11)
                    self.assertEqual(original["last_block"]["hash"], "original")
                    header.update(hash="replacement", transactions=["plain"])
                    receipts.append({
                        "blockNumber": "0xb", "blockHash": "replacement", "transactionIndex": "0x0",
                        "transactionHash": "plain", "status": "0x1", "from": "sender", "to": "router",
                        "gasUsed": "0x5208", "effectiveGasPrice": "0x2", "logs": [], "logsBloom": "0x0",
                    })
                    refreshed = census.scan(11, 11, end_hash=end_hash)
                    self.assertEqual(refreshed["last_block"]["hash"], "replacement")
                    self.assertEqual(refreshed["receipts"], 1)
                    rpc.reset_mock()
                    self.assertEqual(census.scan(11, 11), refreshed)
                    rpc.assert_called_once_with([("eth_getBlockByNumber", ["0xb", False])])
                    rpc.reset_mock()
                    self.assertEqual(census.scan(11, 11, offline=True, end_hash="replacement"), refreshed)
                    rpc.assert_not_called()

    def test_legacy_receipts_cannot_bypass_log_checks_offline(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(chain, "DATA", Path(directory)):
            chain.save_cache(Path(directory) / "block-11.json.gz", {"hash": "unchecked"})
            chain.save_cache(Path(directory) / "blocks-v2" / "block-11.json.gz", {"hash": "old-check"})
            chain.save_cache(Path(directory) / "blocks-v3" / "block-11.json.gz", {"hash": "index-only"})
            chain.save_cache(Path(directory) / "blocks-v4" / "block-11.json.gz", {"hash": "filtered"})
            with self.assertRaises(FileNotFoundError):
                chain.get_block(11, offline=True)


class BlockEvidenceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        cache = patch.object(chain, "DATA", directory)
        cache.start()
        self.addCleanup(cache.stop)
        self.evidence = directory / "blocks-raw" / "10"
        self.header, self.receipts, _ = synthetic_block()
        # One trailing empty receipt forces a second batch that also returns
        # the receipt before the last log-bearing transaction.
        self.header["transactions"].append("tail")
        self.receipts.append(dict(self.receipts[0], transactionHash="tail", transactionIndex="0x2"))
        self.header["extraData"] = "0x1234"
        self.receipts[1]["logs"][0].update(topics=[], removed=False)
        self.bulk = list(reversed(self.receipts))

    def test_raw_block_and_each_reference_batch_survive_interruption(self):
        with patch.object(chain, "rpc_batch", side_effect=[
            [self.header, self.bulk], [self.receipts[2]], OSError("interrupted")
        ]), self.assertRaisesRegex(OSError, "interrupted"):
            chain.get_block(10)
        self.assertEqual(chain.read_cache(self.evidence / "block.json.gz"),
                         {"header": self.header, "receipts": self.bulk})
        self.assertEqual(chain.read_cache(self.evidence / "by-hash-2.json.gz"),
                         {"blockHash": "block-a", "transactions": ["tail"],
                          "receipts": [self.receipts[2]]})
        with patch.object(chain, "rpc_batch", side_effect=AssertionError("offline network access")), \
             self.assertRaisesRegex(FileNotFoundError, "separate receipts"):
            chain.get_block(10, offline=True)
        with patch.object(chain, "rpc_batch", side_effect=[
            [self.header], [self.receipts[1], self.receipts[0]]
        ]) as rpc:
            block = chain.get_block(10)
        self.assertEqual([call.args[0] for call in rpc.call_args_list], [
            [("eth_getBlockByNumber", ["0xa", False])],
            [("eth_getTransactionReceipt", ["round-trip"]), ("eth_getTransactionReceipt", ["plain"])],
        ])
        self.assertEqual(chain.read_cache(self.evidence / "by-hash-1.json.gz"),
                         {"blockHash": "block-a", "transactions": ["round-trip", "plain"],
                          "receipts": [self.receipts[1], self.receipts[0]]})
        self.assertEqual(block["final_receipt_pairs_checked"], 3)
        with patch.object(chain, "rpc_batch", side_effect=AssertionError("offline network access")):
            self.assertEqual(chain.get_block(10, offline=True), block)
            path = self.evidence / "by-hash-1.json.gz"
            saved = chain.read_cache(path)
            saved["receipts"][-1]["logs"] = [self.receipts[1]["logs"][0]]
            chain.save_cache(path, saved)
            with self.assertRaisesRegex(ValueError, "final log list disagrees"):
                chain.get_block(10, offline=True)

    def test_failed_pair_is_retained_and_full_non_swap_data_is_compared_offline(self):
        separate = deepcopy(self.receipts[1])
        separate["logs"][0]["data"] = "0xbeef"
        with patch.object(chain, "rpc_batch", side_effect=[
            [self.header, self.bulk], [self.receipts[2]], [separate, self.receipts[0]]
        ]), self.assertRaisesRegex(ValueError, "final log list disagrees"):
            chain.get_block(10)
        self.assertEqual(chain.read_cache(self.evidence / "by-hash-1.json.gz")["receipts"][0], separate)
        with patch.object(chain, "rpc_batch", side_effect=AssertionError("offline network access")), \
             self.assertRaisesRegex(ValueError, "final log list disagrees"):
            chain.get_block(10, offline=True)

    def test_offline_rechecks_receipt_and_block_blooms(self):
        with patch.object(chain, "rpc_batch", side_effect=[
            [self.header, self.bulk], [self.receipts[2]], [self.receipts[1], self.receipts[0]]
        ]):
            chain.get_block(10)
        for corrupt_header in (False, True):
            header, receipts = deepcopy((self.header, self.bulk))
            if corrupt_header:
                header["logsBloom"] = "0x2"
            else:
                receipts[1]["logsBloom"] = "0x0"
            chain.save_cache(self.evidence / "block.json.gz", {"header": header, "receipts": receipts})
            with self.subTest(corrupt_header=corrupt_header), \
                 patch.object(chain, "rpc_batch", side_effect=AssertionError("offline network access")), \
                 self.assertRaisesRegex(ValueError, "bloom"):
                chain.get_block(10, offline=True)

    def test_replacement_block_gets_its_own_receipt_pairs(self):
        with patch.object(chain, "rpc_batch", side_effect=[
            [self.header, self.bulk], [self.receipts[2]], [self.receipts[1], self.receipts[0]]
        ]):
            chain.get_block(10)
        self.header["hash"] = "replacement"
        for receipt in self.receipts:
            receipt["blockHash"] = "replacement"
            for log in receipt["logs"]:
                log["blockHash"] = "replacement"
        with patch.object(chain, "rpc_batch", side_effect=[
            [self.header], [self.bulk], [self.receipts[2]], [self.receipts[1], self.receipts[0]]
        ]) as rpc:
            refreshed = chain.get_block(10)
        self.assertEqual(rpc.call_count, 4)
        self.assertEqual(refreshed["hash"], "replacement")
        with patch.object(chain, "rpc_batch", side_effect=AssertionError("offline network access")):
            self.assertEqual(chain.get_block(10, offline=True), refreshed)


if __name__ == "__main__":
    unittest.main()
