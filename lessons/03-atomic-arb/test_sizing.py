"""Run the audited sizing example against the lesson's Solidity code offline."""

from math import isqrt
from pathlib import Path
import shutil
import subprocess
import unittest


class SizingTest(unittest.TestCase):
    def test_split_and_joint_roots_at_block_26499325(self):
        # Reserves after the fork sale, in micro-USDC and wei.
        uni_usdc, uni_weth = 8_386_961_259_765, 4_928_539_045_596_859_287_675
        sushi_usdc, sushi_weth = 102_020_670_104, 69_563_105_774_355_640_912
        a = 997**2 * uni_usdc * sushi_weth
        b = 1000**2 * uni_weth * sushi_usdc
        c = 997 * (1000 * sushi_usdc + 997 * uni_usdc)
        self.assertEqual((isqrt(a) * isqrt(b) - b) // c, 4_406_347_091_505_514_387)
        self.assertEqual((isqrt(a * b) - b) // c, 4_406_347_091_505_514_388)

    def test_first_hop_rounding_at_block_26499325(self):
        forge = shutil.which("forge") or Path.home() / ".foundry/bin/forge"
        result = subprocess.run(
            [forge, "test", "--offline", "--match-contract", "^SizingTest$", "-vv"],
            cwd=Path(__file__).resolve().parent,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("[PASS] test_FirstHopRoundingAtBlock26499325()", result.stdout)
