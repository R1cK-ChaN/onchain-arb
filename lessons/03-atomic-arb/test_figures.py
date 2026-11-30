"""Regenerate the lesson figures offline and compare their bytes."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class FiguresTest(unittest.TestCase):
    def test_script_reproduces_saved_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = {svg.name: svg.read_bytes() for svg in (lesson / "figures").glob("*.svg")}
        self.assertTrue(expected, "No saved SVGs")
        with tempfile.TemporaryDirectory() as directory:
            script = shutil.copy(lesson / "figures.py", directory)
            output = Path(directory) / "figures"
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=directory, check=True)
                    self.assertEqual({svg.name: svg.read_bytes() for svg in output.glob("*.svg")}, expected)


if __name__ == "__main__":
    unittest.main()
