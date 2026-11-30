import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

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

    def test_descriptions_distinguish_window_interval_from_middle_half_of_blocks(self):
        lesson = Path(__file__).resolve().parent
        svg = ElementTree.fromstring(figures.direct_share())
        descriptions = [("SVG", svg.findtext("{*}desc"), "bootstrap interval", "middle half")]
        for name, interval, middle in (("README.md", "bootstrap interval", "middle half"),
                                       ("README.zh.md", "自助法区间", "中间一半")):
            markdown = (lesson / name).read_text(encoding="utf-8")
            image = re.search(r"!\[([^\]]*)\]\(figures/direct-share\.svg\)", markdown)
            self.assertIsNotNone(image, name)
            descriptions.append((name, image.group(1), interval, middle))

        for name, description, interval, middle in descriptions:
            with self.subTest(source=name):
                self.assertIn(f"{figures.FIRST_BLOCK}–{figures.LAST_BLOCK}", description)
                self.assertIn(f"{figures.WINDOW_SHARE:.2f}%", description)
                self.assertIn(f"{figures.BLOCK_MEDIAN:.2f}%", description)
                bootstrap_range = f"{figures.BOOTSTRAP_LOW:.2f}%–{figures.BOOTSTRAP_HIGH:.2f}%"
                quartile_range = f"{figures.FIRST_QUARTILE:.2f}%–{figures.THIRD_QUARTILE:.2f}%"
                self.assertRegex(description, interval + r"[^.。]*" + re.escape(bootstrap_range))
                self.assertRegex(description, middle + r"[^.。]*" + re.escape(quartile_range))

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
