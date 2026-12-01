import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from figures import SECONDS, measured_figures
from public_data import POOLS


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_measured_figures_use_candidate_amounts_and_transaction_indices(self):
        rows = []
        for pool, index, mark in zip(POOLS, (0, 2, 3), ("0.01", "0.02", "-0.01")):
            rows.append({
                "pool": pool.address, "tx_index": index,
                "taker_quote_micro": -100_000_000, "taker_weth_wei": 10**18,
                "binance_quote_per_eth": {str(t): "100" for t in SECONDS},
                "markout_quote": {str(t): mark for t in SECONDS},
            })
        # This passing swap has one missing close. Count it in positions only.
        rows.append({**rows[0], "tx_index": 9, "markout_quote": {**rows[0]["markout_quote"], "1": None}})
        positions, markout = measured_figures(rows)
        self.assertIn("All 4 candidates", positions)
        self.assertIn("2 appeared in the first three", positions)
        self.assertIn("Gross markout on 3 swaps", markout)
        for y in ("228.00", "196.00", "292.00", "238.56"):  # 1, 2, -1, 0.67 basis points
            self.assertIn(f'points="44,{y} 64,{y}', markout)

    def test_markout_alt_text_names_each_return_series(self):
        lesson = Path(__file__).resolve().parent
        for filename, combined in (("README.md", "combined"), ("README.zh.md", "合计")):
            with self.subTest(filename=filename):
                markdown = (lesson / filename).read_text(encoding="utf-8")
                match = re.search(r"!\[([^\]]*)\]\(figures/gross-markout\.svg\)", markdown)
                self.assertIsNotNone(match)
                for label in ("V2 USDC", "V3 USDC", "V3 USDT", combined):
                    self.assertIn(label.casefold(), match.group(1).casefold())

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
