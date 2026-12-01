import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from figures import OUTCOMES


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_readme_alt_texts_give_both_groups(self):
        lesson = Path(__file__).resolve().parent
        for name in ("README.md", "README.zh.md"):
            with self.subTest(readme=name):
                alt, = re.findall(r"!\[([^\]]*)\]\(figures/position-outcomes\.svg\)", (lesson / name).read_text())
                for _, negative, positive in OUTCOMES:
                    self.assertRegex(alt, rf"(?<!\d){negative}\D+{positive}(?!\d)")

    def test_outcomes_match_positions_in_cached_report(self):
        data = Path(__file__).resolve().parent / "data"
        reports = [p for p in (data / "report-20000000-20002047-top5.json",
                               data / "rerun-20000000-20002047-top5" / "report.json") if p.is_file()]
        if not reports:
            self.skipTest("the published window's report is not cached")
        for report in reports:
            result = json.loads(report.read_text())
            rows = result["episodes"]
            for has_swap, (label, negative, positive) in zip((True, False), OUTCOMES, strict=True):
                remainders = [row["marked"]["remainder_wei"] for row in rows
                              if bool(row["lp_tx_same_pool_swap_logs"]) == has_swap
                              and row["marked"]["remainder_wei"] is not None]
                with self.subTest(report=report.name, group=label):
                    self.assertEqual(negative, sum(n < 0 for n in remainders))
                    self.assertEqual(positive, sum(n > 0 for n in remainders))
            with self.subTest(report=report.name, group="shared receipts"):
                groups = result["summary"]["shared_transaction_groups"]
                self.assertEqual([len(group["mint_logs"]) for group in groups], [2, 2, 2])
                self.assertEqual(sum(group["remainder_wei"] < 0 for group in groups), 1)
                self.assertEqual(sum(group["remainder_wei"] > 0 for group in groups), 2)

    def test_script_reproduces_saved_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = svg_files(lesson / "figures")
        self.assertTrue(expected)
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "lesson"
            copy.mkdir()
            script = shutil.copy(lesson / "figures.py", copy)
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(svg_files(copy / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
