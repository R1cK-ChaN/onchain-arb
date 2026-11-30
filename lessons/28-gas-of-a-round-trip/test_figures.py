import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from figures import BASELINE_GAS, BLOCK, VARIANTS


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_readme_tables_match_plotted_gas(self):
        expected = [[f"{BASELINE_GAS:,}", "—", "—"]]
        previous = BASELINE_GAS
        for _, gas in VARIANTS:
            expected.append([f"{gas:,}", f"{previous - gas:,}", f"{BASELINE_GAS - gas:,}"])
            previous = gas

        for name in ("README.md", "README.zh.md"):
            with self.subTest(readme=name):
                readme = Path(__file__).with_name(name).read_text(encoding="utf-8")
                table = next(part for part in readme.split("\n\n") if part.startswith("|"))
                actual = []
                for row in table.splitlines()[2:]:
                    cells = row.strip("|").replace("−", "-").split("|")
                    actual.append([cell.strip() for cell in cells[2:5]])
                self.assertEqual(actual, expected)
                caption = next(
                    line for line in readme.splitlines() if line.endswith("(figures/gas-saved-by-step.svg)")
                )
                # Both captions describe the ABI quote, packing and assembly steps.
                step_amounts = [step.lstrip("-") for _, step, _ in expected[2:]]
                self.assertEqual(re.findall(r"\d+(?:,\d{3})*", caption), [f"{BLOCK:,}", *step_amounts])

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
