"""Offline reproduction check for the quoted sale gains figure."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_script_reproduces_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = svg_files(lesson / "figures")
        self.assertIn("quoted-sale-gains.svg", expected)
        with tempfile.TemporaryDirectory() as directory:
            scratch = Path(directory) / lesson.name
            scratch.mkdir()
            script = scratch / "figures.py"
            shutil.copyfile(lesson / "figures.py", script)
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=directory, check=True)
                    self.assertEqual(svg_files(scratch / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
