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
    def test_observed_shares_fit_the_axis(self):
        for percent in (figures.WINDOW_SHARE, figures.BOOTSTRAP_LOW, figures.BOOTSTRAP_HIGH,
                        figures.BLOCK_MEDIAN, figures.FIRST_QUARTILE, figures.THIRD_QUARTILE):
            with self.subTest(percent=percent):
                self.assertGreaterEqual(figures.x(percent), 20)
                self.assertLessEqual(figures.x(percent), 340)

    def test_script_reproduces_saved_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = svg_files(lesson / "figures")
        self.assertTrue(expected)
        with tempfile.TemporaryDirectory() as temporary:
            script = Path(shutil.copy(lesson / "figures.py", temporary))
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(svg_files(script.parent / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
