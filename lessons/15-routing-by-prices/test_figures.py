import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from figures import ROUTE_GAINS_WEI, UPPER_WEI


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_alt_text_reports_shortfalls_from_the_bound(self):
        lesson = Path(__file__).resolve().parent
        for name in ("README.md", "README.zh.md"):
            with self.subTest(readme=name):
                text = (lesson / name).read_text(encoding="utf-8")
                alt = re.search(r"!\[([^\]]*)\]\(figures/route-shortfalls\.svg\)", text)
                self.assertIsNotNone(alt)
                gaps = [UPPER_WEI - gain for _, gain in ROUTE_GAINS_WEI]
                alt_numbers = [int(n) for n in re.findall(r"\d+", alt[1].replace(",", ""))]
                self.assertEqual([n for n in alt_numbers if n in gaps], gaps)
                rows = re.findall(r"^\|[^|]+\| (\d+\.\d+) \|[^|]+\| ([\d,]+) \|$", text, re.M)
                observed = [(Decimal(weth) * 10**18, int(gap.replace(",", ""))) for weth, gap in rows]
                self.assertEqual(observed, [(gain, UPPER_WEI - gain) for _, gain in ROUTE_GAINS_WEI])
                self.assertIn(f"{UPPER_WEI:,} wei", text)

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
