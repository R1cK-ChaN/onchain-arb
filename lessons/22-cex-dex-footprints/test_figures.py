import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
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
