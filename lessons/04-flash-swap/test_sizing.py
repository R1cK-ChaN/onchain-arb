"""Run the audited sizing example against the same Solidity used on the fork."""

from math import isqrt
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class SizingTest(unittest.TestCase):
    def test_integer_sizing_on_the_recorded_reserves(self):
        lesson = Path(__file__).resolve().parent
        forge = shutil.which("forge") or Path.home() / ".foundry/bin/forge"
        with tempfile.TemporaryDirectory() as temporary:
            run = subprocess.run(
                [
                    forge, "test", "--offline", "--root", lesson,
                    "--out", Path(temporary) / "out",
                    "--cache-path", Path(temporary) / "cache",
                    "--match-contract", "^SizingTest$", "-vv",
                ],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
        self.assertEqual(run.returncode, 0, run.stdout)
        self.assertIn("[PASS] test_RoundingAtBlock26499359()", run.stdout)
        self.assertIn("[PASS] test_NeighborAtBlock26527219()", run.stdout)

    def test_recorded_profits_reach_the_continuous_upper_bound_in_wei(self):
        # Post-sale reserves in (micro-USDC, wei) for the first and second pools.
        cases = [
            (26499359, 8_387_776_067_430, 4_928_061_714_331_568_094_561,
             102_020_670_104, 69_563_105_774_355_640_912, 326_701_945_810_022_594),
            (26527219, 8_272_881_997_871, 5_000_324_133_293_795_890_742,
             100_719_773_619, 70_490_295_246_670_939_076, 320_952_741_832_085_754),
        ]
        for block, usdc1, weth1, usdc2, weth2, profit in cases:
            with self.subTest(block=block):
                # Without the hop floors, x wei returns a*x/(b+c*x).
                a = 997**2 * usdc1 * weth2
                b = 1000**2 * weth1 * usdc2
                c = 997 * (1000 * usdc2 + 997 * usdc1)
                # The continuous peak is (a+b-2*sqrt(a*b))/c.
                # Rounding the subtracted root down gives an upper bound.
                upper_wei = (a + b - 2 * isqrt(a * b)) // c
                self.assertEqual(profit, upper_wei)


if __name__ == "__main__":
    unittest.main()
