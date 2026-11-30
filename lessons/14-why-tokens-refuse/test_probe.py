"""Run the local Solidity fixtures without a fork."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class ProbeTest(unittest.TestCase):
    def test_offline_solidity_probes(self):
        forge = shutil.which("forge") or Path.home() / ".foundry/bin/forge"
        lesson = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as build:
            result = subprocess.run(
                [forge, "test", "--offline", "--root", lesson, "--match-contract", "^SearchTest$",
                 "--out", Path(build) / "out", "--cache-path", Path(build) / "cache"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("[PASS] test_OutgoingKeepsSmallerZeroCredit()", result.stdout)
        self.assertIn("[PASS] test_DustUsesTheOutputAssetOfEachLeg()", result.stdout)
