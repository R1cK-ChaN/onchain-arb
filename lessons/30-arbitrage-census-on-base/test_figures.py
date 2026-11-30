import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from statistics import median

import figures


LESSON = Path(__file__).resolve().parent


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_fee_shares_match_both_readmes(self):
        svg = (LESSON / "figures" / "base-loops.svg").read_text()
        for filename in ("README.md", "README.zh.md"):
            with self.subTest(filename=filename):
                lines = (LESSON / filename).read_text().splitlines()
                routes = []
                for line in lines:
                    if line.startswith("| [") and " WETH |" in line:
                        block, position, _, gross, _, _, fee = line.strip("|").split("|")
                        block_number = re.search(r"\[([\d,]+)\]", block).group(1)
                        gain_wei = Decimal(gross.split()[0]) * 10**18
                        routes.append((int(block_number.replace(",", "")), int(position.split("/")[0]),
                                       gain_wei, int(fee.replace(",", ""))))
                self.assertEqual(tuple(routes), figures.WETH_ROUTES)
                shares = [100 * fee / gain for _, _, gain, fee in routes]
                combined = 100 * sum(row[3] for row in routes) / sum(row[2] for row in routes)
                expected = [f"{share:.2f}%" for share in [*shares, combined, median(shares)]]
                self.assertEqual(re.findall(r">([\d.]+%)</text>", svg), expected)
                alt = next(line for line in lines if line.endswith("](figures/base-loops.svg)"))
                self.assertEqual(re.findall(r"[\d.]+%", alt), expected)

    def test_match_rates_use_both_readmes_window_sizes(self):
        for filename in ("README.md", "README.zh.md"):
            with self.subTest(filename=filename):
                lines = (LESSON / filename).read_text().splitlines()
                window_row = next(line for line in lines if re.search(r"\| \d+ / \d+ / \d+ \|", line))
                windows = re.findall(r"(\d+) / (\d+) / (\d+)", window_row)
                per_minute = []
                per_block = []
                for count, blocks, minutes in windows:
                    per_minute.append(f"{Decimal(count) / int(minutes):.2f}")
                    per_block.append(f"{Decimal(count) / int(blocks):.2f}")
                self.assertEqual(tuple(per_minute), figures.RATES[0][1])
                self.assertEqual(tuple(per_block), figures.RATES[1][1])
                alt = next(line for line in lines if line.endswith("](figures/match-rates.svg)"))
                self.assertEqual(re.findall(r"\d+\.\d+", alt),
                                 [per_minute[0], per_block[0], per_minute[1], per_block[1]])

    def test_script_reproduces_saved_figures(self):
        expected = svg_files(LESSON / "figures")
        self.assertEqual(set(expected), {"base-loops.svg", "match-rates.svg"})
        with tempfile.TemporaryDirectory() as temporary:
            copy = Path(temporary) / "lesson"
            copy.mkdir()
            script = shutil.copy(LESSON / "figures.py", copy)
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(svg_files(copy / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
