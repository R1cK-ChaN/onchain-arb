"""Offline checks for the statistics and the JSONL report."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from summarize import bootstrap, eth, local_candidate, read_rows, statistics


def measured(number, label, address, burned, priority, direct):
    return dict(number=number, hash=hex(number), parent_hash=hex(number - 1),
                timestamp=1000 + 12 * number, status="ok", label=label,
                recipient=address, burned=burned, priority=priority, direct=direct)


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

    def test_negative_remainders_remain_signed_and_amounts_keep_single_wei(self):
        big = 10**22
        rows = [measured(111, "Builder", "B", big + 3, 10, -1)]
        result = statistics(rows, draws=20, seed=3)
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

    def test_candidate_signatures_do_not_need_fee_data(self):
        for name in ("Nethermind", "besu/v24.1.1", "Geth-1.3.0", "Nethermind 1.0",
                     "reth/v1.2", "erigon/v2.53.1", "?????geth?go1.25.3?linux"):
            self.assertTrue(local_candidate(name, set()), name)
        for name in ("", "Builder using Reth/v1.2", "Nethermind Builder", "geth"):
            self.assertFalse(local_candidate(name, set()), name)
        self.assertTrue(local_candidate("extra candidate", {"extra candidate"}))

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
        groups = {line.split("\t")[0]: line.split("\t") for line in output.splitlines() if "\t" in line}
        self.assertEqual(groups['"A"'][1:2], ["2"])
        self.assertEqual(groups['"A"'][5], "90.00%")
        self.assertEqual(groups['"Builder"'][5], "83.64%")  # 92 / 110
        self.assertIn("Top 1: 96.77% of positive direct payments", output)
        self.assertIn("Blocks needed for half of positive direct payments: 1 of 5", output)
        self.assertIn("Zero remainder: 1 of 2 matching measured blocks", output)
        self.assertIn("Nonzero candidate at 104: 1 wei", output)


if __name__ == "__main__":
    unittest.main()
