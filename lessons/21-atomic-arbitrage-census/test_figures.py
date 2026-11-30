import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_title_names_the_gain_and_fee_comparison(self):
        chart = Path(__file__).resolve().parent / "figures" / "gain-vs-fee.svg"
        root = ET.parse(chart).getroot()
        title = root.findtext("{*}title")
        self.assertIn("gain", title.lower())
        self.assertIn("execution fee", title.lower())
        self.assertIn(title, [node.text for node in root.findall("{*}text")])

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
