import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class FiguresTest(unittest.TestCase):
    def test_script_reproduces_saved_figure(self):
        lesson = Path(__file__).resolve().parent
        figure = Path("figures/maker-value.svg")
        expected = (lesson / figure).read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            script = shutil.copy(lesson / "figures.py", temporary)
            generated = Path(temporary) / figure
            for run in (1, 2):
                with self.subTest(run=run):
                    subprocess.run([sys.executable, script], cwd=temporary, check=True)
                    self.assertEqual(generated.read_bytes(), expected)


if __name__ == "__main__":
    unittest.main()
