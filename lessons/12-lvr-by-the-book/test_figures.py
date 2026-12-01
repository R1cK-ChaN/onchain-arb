"""Offline check for the fee comparison figure."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from figures import render, replay_shares
from lvr import Markout, Reading


def svg_bytes(directory):
    return {path.name: path.read_bytes() for path in directory.glob("*.svg")}


class FiguresTest(unittest.TestCase):
    def test_offline_figure_uses_each_rows_measured_profit_and_fees(self):
        totals = {name: Reading(profit=10, full=Markout(fees=fees, pool_net=2))
                  for name, fees in (("parent", 10), ("block", 20), ("1s later", 40))}
        with patch("data_source.load_window", return_value=()) as load, patch("lvr.compare", return_value=totals):
            rows = replay_shares()
        load.assert_called_once_with(26_519_000, 26_527_999, offline=True)
        self.assertEqual([(profit, giveaway) for _, profit, giveaway in rows],
                         [(10_000, 8_000), (5_000, 9_000), (2_500, 9_500)])
        self.assertIn("At block time, fee-band profit was 50.00%", render(rows))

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
