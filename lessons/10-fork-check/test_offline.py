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
        self.assertIn("test_FlokiBalanceRevert()", run.stdout)


if __name__ == "__main__":
    unittest.main()
