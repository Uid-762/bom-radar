import unittest

from bom_radar.model import BomLine
from bom_radar.rules import analyze


def line(**kwargs) -> BomLine:
    defaults = dict(
        row=2,
        designators=["U1"],
        qty=1,
        mpn="PART-1",
        description="Demo part",
        lifecycle="active",
        stock=10000,
        unit_price=1.0,
        lead_time_weeks=4,
        alternates=["PART-1-ALT"],
    )
    defaults.update(kwargs)
    return BomLine(**defaults)


class RulesTest(unittest.TestCase):
    def test_eol_with_short_stock_is_critical(self):
        result = analyze(
            [line(lifecycle="eol", stock=10, alternates=[], criticality="high")],
            project_name="Test",
            build_qty=100,
        )
        self.assertEqual(result.overall_grade, "critical")
        self.assertGreaterEqual(result.overall_score, 80)
        codes = {flag.code for flag in result.lines[0].flags}
        self.assertIn("lifecycle.eol", codes)
        self.assertIn("stock.short", codes)
        self.assertIn("source.critical", codes)

    def test_healthy_line_is_clear(self):
        result = analyze([line()], project_name="Test", build_qty=100)
        self.assertEqual(result.overall_grade, "clear")
        self.assertEqual(result.overall_score, 0)

    def test_cost_and_required_quantity(self):
        result = analyze(
            [line(qty=3, unit_price=0.25, stock=1000)],
            project_name="Test",
            build_qty=10,
        )
        item = result.lines[0]
        self.assertEqual(item.required_qty, 30)
        self.assertEqual(item.extended_cost, 7.5)
        self.assertEqual(result.summary["total_cost"], 7.5)

    def test_unknown_data_creates_medium_risk(self):
        result = analyze(
            [line(stock=None, lifecycle="unknown", lead_time_weeks=None, unit_price=None)],
            project_name="Test",
        )
        codes = {flag.code for flag in result.lines[0].flags}
        self.assertIn("stock.unknown", codes)
        self.assertIn("lifecycle.unknown", codes)
        self.assertIn("data.price", codes)
        self.assertNotEqual(result.overall_grade, "clear")

    def test_worst_line_sets_project_grade(self):
        result = analyze(
            [
                line(mpn="SAFE", stock=10000),
                line(mpn="RISKY", lifecycle="eol", stock=0, alternates=[], criticality="high"),
            ],
            project_name="Test",
            build_qty=10,
        )
        self.assertEqual(result.overall_grade, "critical")
        self.assertEqual(result.lines[1].grade, "critical")

    def test_build_quantity_must_be_positive(self):
        with self.assertRaises(ValueError):
            analyze([line()], project_name="Test", build_qty=0)


if __name__ == "__main__":
    unittest.main()

