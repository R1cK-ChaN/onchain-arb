import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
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

    def test_online_and_offline_figures_follow_the_measured_rows(self):
        lesson = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = shutil.copy(lesson / "figures.py", root)
            for mode, subdir in (("--online", "fork"), ("--offline", "fork-replay")):
                directory = root / "data" / subdir / "26527251"
                directory.mkdir(parents=True)
                result = {"block": 26527251, "rows": {"a": {"outcome": "other gain"}, "b": {"outcome": "loss"}}}
                (directory / "results.json").write_text(json.dumps(result))
                subprocess.run([sys.executable, script, mode], cwd=root, check=True)
                svg = (directory / "round-trip-outcomes.svg").read_text()
                self.assertIn("2 pairs at their census inputs", svg)
                self.assertIn("Buy reverted (0), Sell reverted (0), Lost WETH (1), Broke even (0), Gained WETH (1)", svg)
            self.assertEqual(svg_files(root / "data/fork/26527251"), svg_files(root / "data/fork-replay/26527251"))
            self.assertFalse((root / "figures").exists())


if __name__ == "__main__":
    unittest.main()
