import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from figures import BLOCKS, COMPONENTS, TOTALS

LESSON = Path(__file__).resolve().parent


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_chart_matches_published_costs(self):
        readme = (LESSON / "README.md").read_text()
        chart = ElementTree.parse(LESSON / "figures/bonus-split.svg")
        self.assertIn("oracle-marked bonus", chart.find("{*}title").text)
        text = [node.text for node in chart.findall("{*}text")]
        self.assertIn(f"## Observed at blocks {BLOCKS}", readme)
        self.assertIn(f"Ethereum blocks {BLOCKS}", text)
        bonus = TOTALS["bonus_usd8"]
        dollars = f"${bonus / 10**8:,.2f}"
        self.assertIn(dollars, readme)
        self.assertIn(f"Percent of the {dollars} marked bonus", text)
        recipient_share = 100 * (TOTALS["tip_usd8"] + TOTALS["direct_usd8"]) / bonus
        self.assertIn(f"Fee recipients received {recipient_share:.2f}%", text)
        costs = re.findall(r"^\| [^|]+ \| \$([\d,.]+) \| ([\d.]+%) \|$", readme, re.M)
        plotted_costs = []
        for label, key, _ in COMPONENTS:
            amount = TOTALS[key]
            share = f"{100 * amount / bonus:.2f}%"
            plotted_costs.append((f"{amount / 10**8:,.2f}", share))
            self.assertEqual(text[text.index(label) + 1], share)
        self.assertCountEqual(costs, plotted_costs)

    def test_inputs_match_cached_report(self):
        path = LESSON / "data/report.json"
        if not path.is_file():
            self.skipTest("Replay report is not available")
        report = json.loads(path.read_text())
        blocks = sorted(map(int, report["anchors"]))
        self.assertEqual(BLOCKS, f"{blocks[0]}–{blocks[-1]}")
        for key, amount in TOTALS.items():
            measured = report["summary"][key]
            if measured is not None:
                self.assertEqual(amount, measured, key)

    def test_script_reproduces_saved_figures(self):
        expected = svg_files(LESSON / "figures")
        self.assertTrue(expected)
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
