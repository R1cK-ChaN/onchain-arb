import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from figures import GROSS_PROFIT_WETH, LOCAL_BLOCK, ORDERS


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_plotted_splits_match_both_readmes(self):
        lesson = Path(__file__).resolve().parent
        for name in ("README.md", "README.zh.md"):
            with self.subTest(readme=name):
                readme = (lesson / name).read_text(encoding="utf-8")
                self.assertIn(f"{GROSS_PROFIT_WETH} WETH", readme)
                alt = next(line for line in readme.splitlines() if line.endswith("](figures/profit-split.svg)"))
                self.assertIn(str(LOCAL_BLOCK), alt)
                rows = [line for line in readme.splitlines() if line.startswith(("| Bob", "| Alice"))]
                self.assertEqual(len(rows), len(ORDERS))
                for row, (order, plotted_kept, plotted_paid) in zip(rows, ORDERS):
                    label, *amounts = row.strip("|").split("|")
                    tokens = r"Alice|Bob|\d+%"
                    self.assertEqual(re.findall(tokens, label), re.findall(tokens, order))
                    kept, gain, tips, paid = (int(amount.replace(",", "")) for amount in amounts)
                    self.assertEqual((kept, paid), (plotted_kept, plotted_paid))
                    self.assertEqual(gain, tips + paid)
                    whole, fraction = divmod(kept + paid, 10**18)
                    self.assertEqual(f"{whole}.{fraction:018d}", GROSS_PROFIT_WETH)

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
