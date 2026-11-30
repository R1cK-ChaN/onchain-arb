import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import figures


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_figure_data_matches_observed_tables(self):
        lesson = Path(__file__).resolve().parent
        expected = []
        for label, gas in figures.GAS_USED:
            provider = " ".join(label)
            fee = figures.AAVE_FEE_WETH if provider == "Aave V3 Core" else "0"
            expected.append((provider, fee, gas))

        translations = {"自有 WETH": "Own WETH", "Uniswap V2 闪电兑换": "Uniswap V2 flash swap"}
        for filename, heading in (("README.md", "Observed "), ("README.zh.md", "区块 ")):
            with self.subTest(readme=filename):
                sections = (lesson / filename).read_text(encoding="utf-8").split("\n## ")
                observed = next(section for section in sections if section.startswith(heading))
                self.assertRegex(observed.splitlines()[0], rf"\b{figures.BLOCK}\b")
                table = next(p for p in observed.split("\n\n") if p.startswith("|"))
                rows = []
                for line in table.splitlines()[2:]:
                    provider, fee, _, gas = (cell.strip() for cell in line.strip("|").split("|"))
                    provider = translations.get(provider, provider)
                    rows.append((provider, fee, int(gas.replace(",", ""))))
                self.assertCountEqual(rows, expected)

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
