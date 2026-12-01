"""Regenerate the lesson figures offline and compare their bytes."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import figures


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

    def test_chart_uses_the_pinned_reserves_for_its_label_and_width(self):
        pools = [("Uniswap V2", "0x01", 2_500_000, 500), ("SushiSwap", "0x02", 2_501_111, 500)]
        snapshot = (figures.BLOCK, "0x" + "ab" * 32, 7, pools)
        for mode in ("--online", "--offline"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "fee-band.svg"
                with (
                    patch.object(sys, "argv", ["figures.py", mode, "--output", str(output)]),
                    patch("gap.make_rpc") as make_rpc,
                    patch("gap.read_snapshot", return_value=snapshot) as read_snapshot,
                ):
                    figures.main()
                svg = output.read_text(encoding="utf-8")
                make_rpc.assert_called_once_with(offline=(mode == "--offline"))
                read_snapshot.assert_called_once_with(make_rpc.return_value, 26_527_856)
                self.assertIn(">4.44 bps</text>", svg)
                self.assertIn('y="90" width="19.98"', svg)
                self.assertIn(">60.27 bps</text>", svg)


if __name__ == "__main__":
    unittest.main()
