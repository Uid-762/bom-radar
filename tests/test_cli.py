import tempfile
import unittest
from pathlib import Path

from bom_radar.cli import main


class CliTest(unittest.TestCase):
    def test_demo_generates_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                import os

                os.chdir(directory)
                code = main(["demo", "--out", "demo", "--build-qty", "100"])
                self.assertEqual(code, 0)
                self.assertTrue((Path(directory) / "demo" / "report" / "bom-risk.html").exists())
                self.assertTrue((Path(directory) / "demo" / "report" / "bom-risk.md").exists())
            finally:
                os.chdir(previous)

    def test_fail_on_gate_returns_two(self):
        with tempfile.TemporaryDirectory() as directory:
            code = main(
                [
                    "analyze",
                    str(Path(__file__).parent / "fixtures" / "simple.csv"),
                    "--out",
                    str(Path(directory) / "out"),
                    "--fail-on",
                    "high",
                ]
            )
            self.assertEqual(code, 2)

    def test_init_writes_template(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "bom.csv"
            self.assertEqual(main(["init", str(target)]), 0)
            text = target.read_text(encoding="utf-8")
            self.assertIn("Designator", text)
            self.assertIn("MPN", text)


if __name__ == "__main__":
    unittest.main()

