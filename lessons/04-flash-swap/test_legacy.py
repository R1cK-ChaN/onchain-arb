"""Verify the two timer projects can be recovered without changing the checkout."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import legacy


class OriginalSourcesTest(unittest.TestCase):
    # The Git blob ID for the five bytes b"test\n".
    files = {"flash": ("sample", {"src/Test.sol": "9daeafb9864cf43055ae93beb0afd6c7d144bfa4"})}

    def test_save_and_verify_offline_without_git(self):
        with TemporaryDirectory() as directory, patch.object(legacy, "PROJECTS", self.files):
            data = Path(directory)
            with patch("legacy.subprocess.check_output", return_value=b"test\n") as git:
                root = legacy.prepare(data)["flash"]
            self.assertEqual(git.call_args.args[0][-1], f"{legacy.REVISION}:lessons/sample/src/Test.sol")
            self.assertEqual((root / "src/Test.sol").read_bytes(), b"test\n")
            with patch("legacy.subprocess.check_output", side_effect=AssertionError("unexpected git call")):
                self.assertEqual(legacy.prepare(data, offline=True)["flash"], root)
                self.assertEqual(legacy.prepare(data)["flash"], root)
                (root / "src/Test.sol").write_bytes(b"changed\n")
                with self.assertRaisesRegex(ValueError, "Original source"):
                    legacy.prepare(data, offline=True)

    def test_missing_source_stays_missing_offline(self):
        with TemporaryDirectory() as directory, patch.object(legacy, "PROJECTS", self.files):
            with patch("legacy.subprocess.check_output", side_effect=AssertionError("unexpected git call")):
                with self.assertRaises(FileNotFoundError):
                    legacy.prepare(Path(directory), offline=True)
            self.assertEqual(list(Path(directory).iterdir()), [])
