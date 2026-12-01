"""Compare evidence at the pinned block, including claims outside the tables."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from compare import BLOCKS, LESSON, MAIN, compare_values, comparisons, observed_values
from figures import measured_counts
from report import Trip


class ComparisonTest(unittest.TestCase):
    def test_observed_keeps_summary_numbers_and_both_best_columns(self):
        fields = observed_values((LESSON / "README.md").read_text())
        self.assertEqual(fields["Routes and inputs tried"], "3342")
        self.assertEqual(fields["USDC control return (wei)"], "11524074941233418")
        self.assertEqual(fields["Round trips by input size, row 9, 2 Best wei @ input"],
                         "+985423253238 @ 17592186044416")
        self.assertEqual(fields["Round trips by input size, row 9, 4 Best wei @ input"], "-15 @ 16")
        self.assertIn("direct rows 11, 18", fields["Fixed-share upper bound rows"])

    def test_partial_archive_reports_available_values_and_absent_evidence(self):
        block = BLOCKS[0]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / str(block)
            directory.mkdir()
            (directory / "candidates.json").write_text(json.dumps({"block": block, "tokens": ["0x1"]}))
            rows = {row[1]: row for row in comparisons(root, block, (LESSON / "README.md").read_text())}
            self.assertEqual(rows["Census candidate count"][2:], ("28", "1", "differs", f"{block}/candidates.json"))
            self.assertEqual(rows["Tokens gaining at census input"][3:5], ("", "unverified"))
            (directory / "candidates.json").write_text(json.dumps({"block": MAIN, "tokens": []}))
            with self.assertRaisesRegex(ValueError, "wrong block"):
                list(comparisons(root, block, (LESSON / "README.md").read_text()))

    def test_missing_and_unexpected_values_in_existing_files_are_differences(self):
        rows = list(compare_values(1, "fork.log", {"a": 1}, {"b": 2}))
        self.assertEqual([row[4] for row in rows], ["differs", "differs"])
        self.assertEqual([row[2:4] for row in rows], [("1", "(absent)"), ("(absent)", "2")])

    def test_figure_counts_smaller_size_and_ceiling_independently(self):
        paid = SimpleNamespace(largest=8, outcome="top")
        unpaid = SimpleNamespace(largest=0, outcome="no-credit")
        wins = [Trip(20, 0, "sell", 1, "ok", 1, 30), Trip(4, 0, "sell", 1, "ok", 5, 8)]
        cases = [SimpleNamespace(payouts=[paid, unpaid], input=10, trips=wins[:1]),
                 SimpleNamespace(payouts=[unpaid, paid], input=10, trips=wins[1:])]
        block, payouts, gains, clears = measured_counts([100, 200, 1, 2, 4], cases)
        self.assertEqual(block, 100)
        self.assertEqual([n for _, n in payouts], [0, 1, 1, 0])
        self.assertEqual([n for _, n in gains], [0, 1])
        self.assertEqual(clears, 1)


if __name__ == "__main__":
    unittest.main()
