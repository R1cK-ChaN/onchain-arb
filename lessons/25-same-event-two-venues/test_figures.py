import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from figures import WEATHER_COSTS


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_weather_alt_text_includes_size_and_unit_costs(self):
        lesson = Path(__file__).resolve().parent
        for name in ("README.md", "README.zh.md"):
            with self.subTest(readme=name):
                contents = (lesson / name).read_text(encoding="utf-8")
                alt = re.search(r"!\[([^\]]+)\]\(figures/weather-costs\.svg\)", contents)
                self.assertIsNotNone(alt)
                self.assertIn("100", alt[1])
                for _, cost in WEATHER_COSTS:
                    self.assertIn(f"${cost}", alt[1])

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
