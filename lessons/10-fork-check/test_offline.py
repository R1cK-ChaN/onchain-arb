import shutil
import subprocess
import unittest
from pathlib import Path


class ForkChecksTest(unittest.TestCase):
    def test_offline_fixtures(self):
        lesson = Path(__file__).resolve().parent
        forge = shutil.which("forge") or str(Path.home() / ".foundry/bin/forge")
        run = subprocess.run(
            [forge, "test", "--offline", "--match-contract", ".*OfflineTest$", "-vv"],
            cwd=lesson,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        self.assertEqual(run.returncode, 0, run.stdout)
        for fixture in (
            "test_FlokiBalanceRevert",
            "test_PublishedRunRejectsChangedInputEvenWhenItsQuoteMatches",
            "test_EmptyCandidateArraysHaveZeroTotals",
            "test_ForwardedArrivalAndPreSwapExcess",
        ):
            with self.subTest(fixture=fixture):
                self.assertIn(f"[PASS] {fixture}()", run.stdout)


if __name__ == "__main__":
    unittest.main()
