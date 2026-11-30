"""Offline checks for the published summary and the optional sample plot."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


LESSON = Path(__file__).resolve().parent


class FiguresTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.lesson = Path(temporary.name)
        shutil.copy(LESSON / "figures.py", self.lesson)

    def run_figures(self, *args, check=True):
        return subprocess.run(
            [sys.executable, "-B", "figures.py", *args], cwd=self.lesson,
            capture_output=True, text=True, check=check,
        )

    def test_after_gas_figure_reproduces_without_samples(self):
        expected = (LESSON / "figures" / "after-gas.svg").read_bytes()
        output = self.lesson / "figures" / "after-gas.svg"
        for run in (1, 2):
            with self.subTest(run=run):
                self.run_figures()
                self.assertEqual(output.read_bytes(), expected)

    def test_cached_sample_plot_and_check(self):
        shutil.copy(LESSON / "analysis.py", self.lesson)
        pool = {
            "sqrt_price_x96": 2**96, "weth_is_token0": True, "fee": 500,
            "buy_usdc": 100, "sell_usdc": 99, "gas_wei": 0,
        }
        chains = dict.fromkeys(("ethereum", "base", "arbitrum"), pool)
        samples = [{"target": time, "chains": chains} for time in (0, 300)]
        cache = self.lesson / "data" / "samples-1796014800-1796036400-300.json"
        cache.parent.mkdir()
        cache.write_text(json.dumps(samples), encoding="utf-8")

        self.run_figures()
        plot = self.lesson / "figures" / "gaps.svg"
        self.assertTrue(plot.is_file())
        self.run_figures("--check")

        custom = cache.rename(self.lesson / "custom.json")
        self.run_figures(custom, "--check")
        plot.write_bytes(b"stale")
        self.assertNotEqual(self.run_figures(custom, "--check", check=False).returncode, 0)
        self.assertEqual(plot.read_bytes(), b"stale")


if __name__ == "__main__":
    unittest.main()
