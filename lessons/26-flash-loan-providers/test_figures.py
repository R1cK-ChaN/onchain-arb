import json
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

    def test_offline_figure_uses_the_given_report(self):
        lesson = Path(__file__).resolve().parent
        report = {
            "block_number": 26_527_187,
            "routes": {
                "Own WETH": {"gas": 135_849, "fee_wei": 0},
                "Uniswap V2 flash swap": {"gas": 162_544, "fee_wei": 0},
                "Balancer V2 Vault": {"gas": 192_151, "fee_wei": 0},
                "Aave V3 Core": {"gas": 266_341, "fee_wei": 2_205_851_964_688_411},
            },
        }
        with tempfile.TemporaryDirectory() as directory:
            report_file = Path(directory) / "report.json"
            output = Path(directory) / "measured.svg"
            command = [sys.executable, "-B", lesson / "figures.py", "--offline",
                       "--report", report_file, "--output", output]
            report_file.write_text(json.dumps(report), encoding="utf-8")
            subprocess.run(command, check=True)
            self.assertEqual(output.read_bytes(), (lesson / "figures" / "funding-costs.svg").read_bytes())

            report["block_number"] += 1
            report["routes"]["Own WETH"]["gas"] = 350_001
            report["routes"]["Balancer V2 Vault"]["fee_wei"] = 1
            report["routes"]["Aave V3 Core"]["fee_wei"] = 0
            report_file.write_text(json.dumps(report), encoding="utf-8")
            subprocess.run(command, check=True)
            figure = output.read_text(encoding="utf-8")
            for label in ("26527188", "350,001", "Balancer V2 Vault: 0.000000000000000001"):
                self.assertIn(label, figure)
            for stale in ("135,849", "Aave used the most gas", "Only Aave charged", "0.002205851964688411"):
                self.assertNotIn(stale, figure)


if __name__ == "__main__":
    unittest.main()
