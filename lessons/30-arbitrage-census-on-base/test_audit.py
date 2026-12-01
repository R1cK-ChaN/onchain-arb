"""Test the published comparisons on hand-made census rows."""

from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import audit


class AuditTests(unittest.TestCase):
    def test_amounts_and_percentages_are_rounded_once(self):
        rows = [{"gross_raw": 2000000, "total_fee_wei": 469899, "start_token": "WETH"},
                {"gross_raw": 1, "total_fee_wei": 2, "start_token": "WETH"}]
        shares, total, middle = audit.fee_shares(rows)
        self.assertEqual(shares, ["23.49%", "200.00%"])
        self.assertEqual(total, "23.50%")
        self.assertEqual(middle, "111.75%")
        metrics = audit.metric_table({"transactions": rows, "blocks": 10, "elapsed_ms": 2000}, "WETH")
        self.assertEqual(metrics["Matches per minute"], "60.00")
        self.assertEqual(metrics["Median fee in ETH, all matches"], "0.0000000000002349505")
        self.assertEqual(metrics["Median gross gain in WETH, WETH routes only"], "0.0000000000010000005")

    def test_hash_links_and_all_fields_are_compared_by_transaction(self):
        tx_hash = "0x" + "a" * 64
        table = (f"| [10,012](https://basescan.org/tx/{tx_hash}) | 4/7 | 2 | 0.000001 USDC | "
                 "1,000 | 3 | 1,003 |")
        actual = {"block": 10012, "position": 4, "transactions_in_block": 7,
                  "pools": 2, "gross_raw": 1, "start_token": audit.census.USDC,
                  "l2_execution_wei": 1000, "l1_data_wei": 3, "total_fee_wei": 1003}
        published = audit.published_transactions(table)[tx_hash]
        self.assertEqual(published, audit.transaction_values(actual))
        actual["l1_data_wei"] += 1
        self.assertNotEqual(published, audit.transaction_values(actual))

    def test_second_boundaries_and_empty_weth_series(self):
        parent = {"utc": "2026-11-30T10:14:20.000+00:00"}
        last = {"utc": "2026-11-30T10:15:19.800+00:00"}
        self.assertEqual(audit.time_span_ms(parent, last), 59800)
        self.assertEqual(audit.display_time(parent), "10:14:20")
        self.assertEqual(audit.display_time(last), "10:15:19.8")
        self.assertEqual(audit.fee_shares([]), ([], None, None))
        self.assertEqual(audit.exact_units(Fraction(2**90 + 1, 2), 18),
                         "618970019.6426901374495621125")

    def test_full_comparison_keeps_changed_and_missing_values(self):
        parent = {"number": 1, "hash": "a", "utc": "2026-11-30T12:00:00.000+00:00"}
        header = {"number": 2, "hash": "b", "utc": "2026-11-30T12:00:01.000+00:00"}
        report = {"parent": parent, "first_block": header, "last_block": header,
                  "blocks": 1, "elapsed_ms": 1000, "transactions": [], "receipts": 0,
                  "receipts_by_result": {}, "candidates_with_unverified_pool_by_result": {},
                  "unresolved_with_only_unofficial_v4": 0, "blocks_by_arbitrage_count": {"0": 1},
                  "transactions_by_sender": {}, "transactions_by_target": {},
                  "blocks_with_two_leading_deposits": 0, "matched_signature_groups": {},
                  "losing_openings": 0, "archived_losing_openings": 0, "archive_comparison": []}
        with TemporaryDirectory() as temp:
            for name in ("base", "earlier-base", "ethereum", "ethereum-full"):
                Path(temp, name + ".json").write_text(json.dumps(report))
            checks = audit.compare(Path(temp), full_ethereum=True)
        by_name = {(row["evidence"], row["metric"]): row for row in checks}
        self.assertEqual(by_name["base.json", "Receipts"]["actual"], 0)
        self.assertFalse(by_name["base.json", "Receipts"]["agrees"])
        self.assertIsNone(by_name["base.json", "Median fee in ETH, all matches"]["actual"])
        self.assertEqual(by_name["ethereum-full.json", "Matches per minute"]["actual"], "0.00")
        self.assertTrue(by_name["ethereum-full.json", "Losing openings in complete Ethereum window"]["agrees"])


if __name__ == "__main__":
    unittest.main()
