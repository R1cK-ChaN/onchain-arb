"""Offline checks for the statistics and the JSONL report."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from fractions import Fraction
from pathlib import Path

from record import resume
from measure import printable
from summarize import bootstrap, eth, local_candidate, read_rows, report, statistics


def measured(number, label, address, burned, priority, direct):
    return dict(number=number, hash=hex(number), parent_hash=hex(number - 1),
                timestamp=1000 + 12 * number, status="ok", label=label,
                extra_data="0x" + label.encode().hex(), transactions=2,
                recipient=address, burned=burned, blob_burned=0, priority=priority,
                balance_before=0, balance_after=priority + direct, withdrawn=0,
                recipient_spent=0, direct=direct)


def recording():
    # Two labels use the same recipients. Block 102 has no measurement.
    return [
        measured(100, "Nethermind", "A", 2, 10, 0),
        measured(101, "Builder", "A", 2, 0, 90),
        {"number": 102, "status": "missing", "error": "balance unavailable"},
        measured(103, "Builder", "B", 2, 18, 2),
        measured(104, "Nethermind", "B", 2, 9, 1),
        measured(105, "Other", "C", 0, 0, 0),
    ]


def lines(rows):
    return "".join(json.dumps(row) + "\n" for row in rows)


class SummaryTest(unittest.TestCase):
    def test_totals_and_quartiles_use_different_weights(self):
        rows = read_rows(io.StringIO(lines(recording())))
        result = statistics([r for r in rows if r["status"] == "ok"], draws=64, seed=19)
        self.assertEqual((result["burned"], result["priority"], result["direct"]), (8, 37, 93))
        self.assertEqual(result["share"], Fraction(93, 130))
        self.assertEqual(result["defined"], 4)
        self.assertEqual(result["quartiles"], [Fraction(3, 40), Fraction(1, 10), Fraction(13, 40)])

    def test_bootstrap_draws_keep_each_blocks_direct_and_income_together(self):
        half = Fraction(1, 2)
        self.assertEqual(bootstrap([(1, 2), (100, 200)], 100, 19), (half, half, 100))
        low, high, defined = bootstrap([(0, 0), (10, 20)], 100, 19)
        self.assertEqual((low, high), (half, half))
        self.assertTrue(0 < defined < 100)
        self.assertEqual(bootstrap([(0, 0), (0, 0)], 100, 19), (None, None, 0))
        self.assertEqual(bootstrap([(1, 2)], 100, 19), (None, None, 0))

    def test_bootstrap_keeps_only_draws_with_positive_total_income(self):
        self.assertEqual(bootstrap([(-2, -1), (3, 4)], 100, 19),
                         (Fraction(1, 3), Fraction(3, 4), 80))

    def test_bootstrap_uses_ratio_of_sums_for_unequal_block_incomes(self):
        pairs = [(0, 1), (0, 2), (1, 2), (5, 10), (7, 10), (900, 1000)]
        self.assertEqual(bootstrap(pairs, 2000, 19),
                         (Fraction(1, 3), Fraction(2707, 3013), 2000))

    def test_negative_remainders_remain_signed_and_amounts_keep_single_wei(self):
        big = 10**22
        rows = [measured(111, "Builder", "B", big + 3, 10, -1)]
        result = statistics(read_rows(io.StringIO(lines(rows))), draws=20, seed=3)
        self.assertEqual(result["burned"], big + 3)
        self.assertEqual(eth(result["burned"]), "10000.000000000000000003")
        self.assertEqual(result["share"], Fraction(-1, 9))

    def test_rejects_unmarked_gap_duplicate_wrong_parent_or_invalid_line(self):
        missing = recording()[2]
        first, second = recording()[:2]
        for rows in ([first, missing], [first, first], [first, dict(second, parent_hash="wrong")],
                     [dict(first, direct=0.5)], [dict(missing, error=None)]):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, "line"):
                read_rows(io.StringIO(lines(rows)))
        with self.assertRaisesRegex(ValueError, "line 2"):
            read_rows(io.StringIO(lines([first]) + '{"number":'))

    def test_resume_and_report_reject_inconsistent_or_incomplete_amounts(self):
        wei = 10**18
        row = measured(100, "Builder", "A", 210_000, 0, wei + 2 * wei)
        no_balance = row.copy()
        del no_balance["balance_before"]
        cases = [
            (dict(row, direct=4 * wei), "direct"),
            (no_balance, "balance_before"),
            (dict(row, withdrawn=False), "withdrawn"),
            (dict(row, recipient_spent=-1), "recipient_spent"),
            (dict(row, blob_burned=row["burned"] + 1), "blob_burned"),
        ]
        for invalid, reason in cases:
            data = lines([invalid]).encode()
            for reader in (resume, read_rows):
                with self.subTest(reader=reader.__name__, reason=reason):
                    with self.assertRaisesRegex(ValueError, f"line 1: .*{reason}"):
                        reader(io.BytesIO(data))

    def test_legacy_cli_reports_execution_burn_only_and_resume_refuses_it(self):
        rows = recording()
        for row in rows:
            row.pop("blob_burned", None)
        data = lines(rows)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.jsonl"
            path.write_text(data, encoding="utf-8")
            output = subprocess.check_output(
                [sys.executable, str(Path(__file__).with_name("summarize.py")),
                 str(path), "--draws", "64"], text=True,
            )
        self.assertIn("Burn includes execution fees only", output)
        total = next(line.split("\t") for line in output.splitlines() if line.startswith("All measured"))
        self.assertEqual(total[5], "71.54%")
        with self.assertRaisesRegex(ValueError, "line 1: .*new file"):
            resume(io.BytesIO(data.encode()))
        rows[1]["direct"] += 1
        with self.assertRaisesRegex(ValueError, "line 2: .*direct"):
            read_rows(io.StringIO(lines(rows)))

    def test_rejects_mixed_burn_definitions_across_missing_height(self):
        for legacy_index in (0, 2):
            rows = recording()[1:4]
            del rows[legacy_index]["blob_burned"]
            with self.subTest(legacy_index=legacy_index), self.assertRaisesRegex(
                ValueError, "line 3: .*mixed burn definitions"
            ):
                read_rows(io.StringIO(lines(rows)))

    def test_candidate_signatures_do_not_need_fee_data(self):
        for name in ("Nethermind", "besu/v24.1.1", "Geth-1.3.0", "Nethermind 1.0",
                     "reth/v1.2", "erigon/v2.53.1", "?????geth?go1.25.3?linux"):
            self.assertTrue(local_candidate(name, set()), name)
        for name in ("", "Builder using Reth/v1.2", "Nethermind Builder", "geth"):
            self.assertFalse(local_candidate(name, set()), name)
        self.assertTrue(local_candidate("extra candidate", {"extra candidate"}))

    def test_geth_candidate_with_a_printable_list_prefix(self):
        # The leading d9 83 is one printable UTF-8 character. The second
        # label looks the same, but has the wrong length byte before "linux".
        encoded = "0xd983011103846765746889676f312e32352e3130856c696e7578"
        malformed = encoded.replace("856c696e", "866c696e")
        rows = []
        for number, raw in enumerate((encoded, malformed), start=100):
            row = measured(number, printable(raw), "A", 2, 10, 1)
            rows.append(dict(row, extra_data=raw))
        self.assertEqual(rows[0]["label"], rows[1]["label"])
        output = io.StringIO()
        with redirect_stdout(output):
            report(rows, 10, 19, set())
        self.assertIn("Zero remainder: 0 of 1 matching measured blocks", output.getvalue())
        self.assertIn("Nonzero candidate at 100: 1 wei", output.getvalue())

    def test_literal_geth_label_is_not_an_encoded_signature(self):
        raw = "0x" + b"?????geth?go1.25.3?linux".hex()
        self.assertFalse(local_candidate(printable(raw), set(), raw))

    def test_cli_lists_missing_blocks_group_amounts_concentration_and_exceptions(self):
        script = Path(__file__).with_name("summarize.py")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recording.jsonl"
            path.write_text(lines(recording()), encoding="utf-8")
            output = subprocess.check_output(
                [sys.executable, str(script), str(path), "--draws", "64"], text=True,
            )
        self.assertIn("100..105 inclusive: 6 heights, 5 measured, 1 missing", output)
        self.assertIn("Missing 102: balance unavailable", output)
        self.assertIn("Burn includes execution and blob fees", output)
        groups = {line.split("\t")[0]: line.split("\t") for line in output.splitlines() if "\t" in line}
        self.assertEqual(groups['"A"'][1:2], ["2"])
        self.assertEqual(groups['"A"'][5], "90.00%")
        self.assertEqual(groups['"Builder"'][5], "83.64%")  # 92 / 110
        self.assertIn("Largest positive block remainder: 0.00000000000000009 ETH at block 101", output)
        self.assertIn("Top 1: 96.77% of positive block remainders", output)
        self.assertIn("Blocks needed for half of positive block remainders: 1 of 5", output)
        self.assertIn("Zero remainder: 1 of 2 matching measured blocks", output)
        self.assertIn("Nonzero candidate at 104: 1 wei", output)


if __name__ == "__main__":
    unittest.main()
