"""Run the audited sizing example against the lesson's Solidity code offline."""

from pathlib import Path
import shutil
import subprocess
import unittest


class SizingTest(unittest.TestCase):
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
