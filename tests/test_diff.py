import unittest

from bom_radar.diff import diff_boms, render_diff_markdown
from bom_radar.model import BomLine


def part(mpn: str, qty: int = 1, price: float = 1.0, lifecycle: str = "active") -> BomLine:
    return BomLine(
        row=2,
        designators=["U1"],
        qty=qty,
        mpn=mpn,
        description="Demo",
        unit_price=price,
        stock=1000,
        lifecycle=lifecycle,
        lead_time_weeks=4,
    )


class DiffTest(unittest.TestCase):
    def test_added_removed_changed(self):
        result = diff_boms(
            [part("A", qty=1, price=1.0), part("B")],
            [part("A", qty=2, price=1.2), part("C")],
            build_qty=10,
        )
        self.assertEqual([item.label for item in result.added], ["C"])
        self.assertEqual([item.label for item in result.removed], ["B"])
        self.assertEqual(len(result.changed), 1)
        self.assertIn("qty 1 → 2", result.changed[0].changes)
        self.assertEqual(result.old_cost, 20.0)
        self.assertEqual(result.new_cost, 34.0)

    def test_grouped_duplicate_mpns(self):
        first = part("A", qty=1)
        first.designators = ["R1"]
        second = part("A", qty=2)
        second.designators = ["R2"]
        merged = part("A", qty=3)
        merged.designators = ["R1", "R2"]
        result = diff_boms([first, second], [merged], build_qty=1)
        self.assertEqual(len(result.changed), 0)
        self.assertEqual(result.old_cost, 3.0)

    def test_markdown_renders(self):
        result = diff_boms([part("A")], [part("B")], build_qty=2)
        markdown = render_diff_markdown(result)
        self.assertIn("## Added", markdown)
        self.assertIn("## Removed", markdown)
        self.assertIn("USD", markdown)


if __name__ == "__main__":
    unittest.main()

