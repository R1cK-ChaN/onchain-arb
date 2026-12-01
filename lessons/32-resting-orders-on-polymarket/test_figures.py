import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from markouts import analyze, cents, utc
from resting_orders import rows


LESSON = Path(__file__).resolve().parent
RECORDING = LESSON / "data/observed.jsonl"


class FiguresTest(unittest.TestCase):
    @unittest.skipUnless(RECORDING.is_file(), "observed recording is not cached")
    def test_raw_values_regenerate_the_published_svg(self):
        with tempfile.TemporaryDirectory() as temporary:
            generated = Path(temporary) / "from-recording.svg"
            subprocess.run([sys.executable, "-B", LESSON / "figures.py", "--offline",
                            "--output", generated], check=True)
            self.assertEqual(generated.read_bytes(), (LESSON / "figures/maker-value.svg").read_bytes())

    def test_offline_output_cannot_overwrite_the_published_svg(self):
        published = LESSON / "figures/maker-value.svg"
        result = subprocess.run([sys.executable, "-B", LESSON / "figures.py", "--offline",
                                 "--output", published], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("choose a separate output", result.stderr)

    @unittest.skipUnless(RECORDING.is_file(), "observed recording is not cached")
    def test_figure_table_matches_replay(self):
        result = analyze(rows(RECORDING))
        table = (LESSON / "README.md").read_text(encoding="utf-8")
        self.assertIn(hashlib.sha256(RECORDING.read_bytes()).hexdigest(), table)
        figure = ET.parse(LESSON / "figures/maker-value.svg")
        date, start = utc(result.started_ms)[:-1].split("T")
        end = utc(result.ended_ms)[11:-1]
        self.assertIn(f"{date} · {start}–{end} UTC", [t.text for t in figure.findall("{*}text")])
        columns = figure.findall("{*}g")
        self.assertEqual(len(columns), len(result.horizons))
        for horizon, column in zip(result.horizons, columns):
            with self.subTest(horizon=horizon):
                marked = [f for f in result.fills if horizon in f.marks]
                n = len(marked)
                delays = [f.marks[horizon].read_ms - f.filled_ms for f in marked]
                delay = f"{min(delays) / 1000:.3f}–{max(delays) / 1000:.3f} s"
                sums = (sum(f.spread2 for f in marked),
                        sum(f.marks[horizon].drift2 for f in marked),
                        sum(f.marks[horizon].net2 for f in marked))
                spread, drift, net = [
                    ("+" if total > 0 else "") + cents(total, n).replace("-", "−")
                    for total in sums
                ]
                self.assertIn(
                    f"| {horizon} s | {n} of {len(result.fills)} | {delay} | "
                    f"{spread} | {drift} | **{net}** |", table)
                self.assertEqual([t.text for t in column.findall("{*}text")],
                                 [spread, net, f"{horizon} s target", f"{n} marked fills", delay])

    def test_script_reproduces_saved_figure(self):
        figure = Path("figures/maker-value.svg")
        expected = (LESSON / figure).read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            shutil.copy(LESSON / "README.md", temporary)
            script = shutil.copy(LESSON / "figures.py", temporary)
            generated = Path(temporary) / figure
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(generated.read_bytes(), expected)


if __name__ == "__main__":
    unittest.main()
