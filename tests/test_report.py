import csv
import tempfile
import unittest
from pathlib import Path

from bom_radar.model import BomLine
from bom_radar.report import render_html, render_markdown, write_reports
from bom_radar.rules import analyze


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.analysis = analyze(
            [
                BomLine(
                    row=2,
                    designators=["U1"],
                    qty=1,
                    mpn='<script>alert("x")</script>',
                    manufacturer="ACME & Sons",
                    description="A < B",
                    lifecycle="eol",
                    stock=0,
                    unit_price=2.5,
                    lead_time_weeks=30,
                    alternates=[],
                    criticality="high",
                )
            ],
            project_name="<Demo>",
            build_qty=10,
        )

    def test_html_escapes_user_content(self):
        html = render_html(self.analysis)
        self.assertIn("&lt;script&gt;alert", html)
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;Demo&gt;", html)
        self.assertIn("ACME &amp; Sons", html)

    def test_markdown_contains_actions_and_table(self):
        markdown = render_markdown(self.analysis)
        self.assertIn("BOM Risk Report", markdown)
        self.assertIn("Recommended actions", markdown)
        self.assertIn("Highest-risk lines", markdown)

    def test_write_all_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = write_reports(self.analysis, directory)
            self.assertEqual(set(paths), {"html", "md", "json", "csv"})
            for path in paths.values():
                self.assertTrue(path.exists())
                self.assertGreater(path.stat().st_size, 100)
            with paths["csv"].open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(rows[0]["risk_grade"], "critical")

    def test_unknown_format_raises(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                write_reports(self.analysis, directory, ["xml"])


if __name__ == "__main__":
    unittest.main()

