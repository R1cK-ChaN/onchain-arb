"""Offline check for the payment and position figure."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def svg_bytes(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_script_reproduces_checked_in_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = svg_bytes(lesson / "figures")
        self.assertTrue(expected, "Missing reference SVGs")
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(temporary) / "lesson" / "figures.py"
            script.parent.mkdir()
            shutil.copyfile(lesson / "figures.py", script)
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(svg_bytes(script.parent / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
