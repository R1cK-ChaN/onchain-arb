"""Check coverage, pinning and report units without contacting an endpoint."""

from copy import deepcopy
import unittest
from unittest.mock import patch

import census
import chain
from detect import V2_TOPIC


def synthetic_block():
    header = {
        "number": "0xa", "hash": "block-a", "parentHash": "block-9",
        "timestamp": "0x1234", "transactions": ["plain", "round-trip"],
    }
    receipts = []
    for i, tx in enumerate(header["transactions"]):
        receipts.append({
            "blockNumber": "0xa", "blockHash": "block-a", "transactionIndex": hex(i),
            "transactionHash": tx, "status": "0x1", "from": "sender", "to": "router",
            "gasUsed": "0x5208", "effectiveGasPrice": "0x2", "logs": [],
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


class CensusTest(unittest.TestCase):
    def test_scan_counts_every_receipt_and_charges_only_the_matched_transaction(self):
        header, receipts, pairs = synthetic_block()
        block = chain.compact_block(10, header, list(reversed(receipts)))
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

    def test_wrong_end_hash_and_broken_parent_link_rejected(self):
        header, receipts, pairs = synthetic_block()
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


if __name__ == "__main__":
    unittest.main()
