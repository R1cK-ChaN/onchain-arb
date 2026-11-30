import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


def svg_files(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_circles_match_published_episode_positions(self):
        lesson = Path(__file__).resolve().parent
        positions = re.findall(
            r"^\| [^|\n]+ \| (\d+) / \d+ / \d+ \| (\d+) / \d+ / \d+ \|",
            (lesson / "README.md").read_text(encoding="utf-8"), re.MULTILINE,
        )
        self.assertTrue(positions)
        expected = Counter()
        for opening, closing in positions:
            blocks = int(closing) - int(opening)
            label = {0: "Same block", 1: "Next block"}.get(blocks, f"{blocks} blocks later")
            expected[label] += 1

        svg = ET.parse(lesson / "figures" / "gap-closures.svg")
        plotted = {row.findtext("{*}text"): len(row.findall("{*}circle"))
                   for row in svg.findall("{*}g")}
        self.assertEqual(plotted, dict(expected))

    def test_script_reproduces_saved_figures(self):
        lesson = Path(__file__).resolve().parent
        expected = svg_files(lesson / "figures")
        self.assertTrue(expected)
        with tempfile.TemporaryDirectory() as temporary:
            script = shutil.copy(lesson / "figures.py", temporary)
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(svg_files(Path(temporary) / "figures"), expected)


if __name__ == "__main__":
    unittest.main()
