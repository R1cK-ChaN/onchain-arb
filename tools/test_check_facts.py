"""Offline tests for the protocol fact checker."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_facts import REGISTRY, check_registry, main


ENTRY = "### PF-1\n- **Source:** a contract\n- **Checked:** 2024-02-29\n"


class RegistryTest(unittest.TestCase):
    def test_duplicate_and_missing_metadata_are_reported_per_entry(self):
        text = ENTRY + "## Another venue\n### PF-1\n- **Source:**  \n"
        problems = []
        self.assertEqual(check_registry(text, problems), {"PF-1"})
        self.assertEqual(len(problems), 3)
        self.assertTrue(all("docs/protocol-facts.md:5: PF-1" in p for p in problems))
        self.assertIn("duplicates line 1", problems[0])
        self.assertIn("**Source:**", problems[1])
        self.assertIn("**Checked:**", problems[2])

    def test_checks_calendar_date_and_zero_padded_format(self):
        for invalid in ("2023-02-29", "2026-13-05", "2026-4-01", "20261130", ""):
            with self.subTest(invalid=invalid):
                problems = []
                check_registry(ENTRY.replace("2024-02-29", invalid), problems)
                self.assertEqual(len(problems), 1)
                self.assertIn("**Checked:**", problems[0])

    def test_another_sections_metadata_and_fenced_examples_do_not_count(self):
        text = ("### PF-7\n````markdown\n" + ENTRY + "```\n````\n"
                "## Another venue\n**Source:** a book\n**Checked:** 2024-01-01\n")
        problems = []
        self.assertEqual(check_registry(text, problems), {"PF-7"})
        self.assertEqual(len(problems), 2)


class LessonCitationTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / REGISTRY).parent.mkdir()
        (self.root / REGISTRY).write_text(ENTRY, encoding="utf-8")
        self.lesson = self.root / "lessons/01-demo"
        (self.lesson / "src").mkdir(parents=True)

    def run_check(self):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = main(self.root)
        return status, output.getvalue()

    def test_reports_all_dangling_citations_in_nested_files_and_translations(self):
        (self.lesson / "src/Probe.sol").write_text("// PF-40, PF-41\n", encoding="utf-8")
        (self.lesson / "README.zh.md").write_text("说明\n见PF-42。\n", encoding="utf-8")
        status, output = self.run_check()
        self.assertEqual(status, 1)
        self.assertIn("lessons/01-demo/src/Probe.sol:1: unknown fact PF-40", output)
        self.assertIn("lessons/01-demo/src/Probe.sol:1: unknown fact PF-41", output)
        self.assertIn("lessons/01-demo/README.zh.md:2: unknown fact PF-42", output)

    def test_binary_data_and_generated_artifacts_are_skipped(self):
        (self.lesson / "out").mkdir()
        (self.lesson / "out/contract.json").write_text("PF-55", encoding="utf-8")
        (self.lesson / "figure.png").write_bytes(b"\x00PF-56")
        (self.lesson / "notes").write_text("PF-1. XPF-57 and PF-58a.\n", encoding="utf-8")
        status, output = self.run_check()
        self.assertEqual(status, 0, output)


if __name__ == "__main__":
    unittest.main()
