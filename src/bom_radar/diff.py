from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .model import BomLine


@dataclass
class LineChange:
    kind: str
    label: str
    old: BomLine | None = None
    new: BomLine | None = None
    changes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "label": self.label,
            "old": self.old.as_dict() if self.old else None,
            "new": self.new.as_dict() if self.new else None,
            "changes": self.changes,
        }


@dataclass
class BomDiff:
    old_count: int
    new_count: int
    added: list[LineChange] = field(default_factory=list)
    removed: list[LineChange] = field(default_factory=list)
    changed: list[LineChange] = field(default_factory=list)
    old_cost: float = 0.0
    new_cost: float = 0.0
    build_qty: int = 1

    @property
    def cost_delta(self) -> float:
        return round(self.new_cost - self.old_cost, 2)

    def as_dict(self) -> dict:
        return {
            "old_count": self.old_count,
            "new_count": self.new_count,
            "build_qty": self.build_qty,
            "old_cost": self.old_cost,
            "new_cost": self.new_cost,
            "cost_delta": self.cost_delta,
            "added": [item.as_dict() for item in self.added],
            "removed": [item.as_dict() for item in self.removed],
            "changed": [item.as_dict() for item in self.changed],
        }


def _aggregate(lines: Iterable[BomLine]) -> dict[str, BomLine]:
    grouped: dict[str, BomLine] = {}
    for line in lines:
        key = line.identity or f"row:{line.row}"
        existing = grouped.get(key)
        if existing is None:
            grouped[key] = BomLine(
                row=line.row,
                designators=list(line.designators),
                qty=line.qty,
                mpn=line.mpn,
                manufacturer=line.manufacturer,
                description=line.description,
                lcsc=line.lcsc,
                unit_price=line.unit_price,
                stock=line.stock,
                lifecycle=line.lifecycle,
                lead_time_weeks=line.lead_time_weeks,
                alternates=list(line.alternates),
                criticality=line.criticality,
                notes=line.notes,
                raw=dict(line.raw),
            )
            continue
        existing.qty += line.qty
        existing.designators.extend(x for x in line.designators if x not in existing.designators)
        if existing.unit_price is None:
            existing.unit_price = line.unit_price
        if existing.stock is None:
            existing.stock = line.stock
        if existing.lead_time_weeks is None:
            existing.lead_time_weeks = line.lead_time_weeks
        if existing.lifecycle == "unknown":
            existing.lifecycle = line.lifecycle
        existing.alternates = list(dict.fromkeys(existing.alternates + line.alternates))
    return grouped


def _fmt(value: object, suffix: str = "") -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        value = f"{value:g}"
    return f"{value}{suffix}"


def _compare(old: BomLine, new: BomLine) -> list[str]:
    changes: list[str] = []
    if old.qty != new.qty:
        changes.append(f"qty {old.qty} → {new.qty}")
    if old.unit_price != new.unit_price:
        changes.append(f"unit price {_fmt(old.unit_price)} → {_fmt(new.unit_price)}")
    if old.lifecycle != new.lifecycle:
        changes.append(f"lifecycle {old.lifecycle} → {new.lifecycle}")
    if old.lead_time_weeks != new.lead_time_weeks:
        changes.append(f"lead time {_fmt(old.lead_time_weeks, 'w')} → {_fmt(new.lead_time_weeks, 'w')}")
    if old.stock != new.stock:
        changes.append(f"stock {_fmt(old.stock)} → {_fmt(new.stock)}")
    if old.alternates != new.alternates:
        changes.append("alternates changed")
    if old.designators != new.designators:
        changes.append(
            f"designators {', '.join(old.designators) or '—'} → {', '.join(new.designators) or '—'}"
        )
    return changes


def diff_boms(old_lines: Iterable[BomLine], new_lines: Iterable[BomLine], build_qty: int = 1) -> BomDiff:
    old_map = _aggregate(old_lines)
    new_map = _aggregate(new_lines)
    result = BomDiff(
        old_count=len(old_map),
        new_count=len(new_map),
        build_qty=build_qty,
        old_cost=round(
            sum(
                line.unit_price * line.qty * build_qty
                for line in old_map.values()
                if line.unit_price is not None
            ),
            2,
        ),
        new_cost=round(
            sum(
                line.unit_price * line.qty * build_qty
                for line in new_map.values()
                if line.unit_price is not None
            ),
            2,
        ),
    )
    for key in sorted(new_map.keys() - old_map.keys()):
        line = new_map[key]
        result.added.append(LineChange("added", line.label, new=line))
    for key in sorted(old_map.keys() - new_map.keys()):
        line = old_map[key]
        result.removed.append(LineChange("removed", line.label, old=line))
    for key in sorted(old_map.keys() & new_map.keys()):
        old, new = old_map[key], new_map[key]
        changes = _compare(old, new)
        if changes:
            result.changed.append(LineChange("changed", new.label, old=old, new=new, changes=changes))
    return result


def render_diff_markdown(diff: BomDiff, old_name: str = "old BOM", new_name: str = "new BOM") -> str:
    lines = [
        "# BOM Diff",
        "",
        f"**Build quantity:** {diff.build_qty:,}  ",
        f"**Old:** `{old_name}` — {diff.old_count} parts, ${diff.old_cost:,.2f}  ",
        f"**New:** `{new_name}` — {diff.new_count} parts, ${diff.new_cost:,.2f}  ",
        f"**Delta:** {diff.cost_delta:+,.2f} USD",
        "",
        "## Summary",
        "",
        "| Added | Removed | Changed |",
        "|---:|---:|---:|",
        f"| {len(diff.added)} | {len(diff.removed)} | {len(diff.changed)} |",
    ]

    if diff.added:
        lines.extend(["", "## Added", ""])
        for item in diff.added:
            assert item.new is not None
            lines.append(
                f"- **{item.label}** ({item.new.designator_text}) — "
                f"{item.new.qty} pcs, {_fmt(item.new.unit_price)} USD"
            )
    if diff.removed:
        lines.extend(["", "## Removed", ""])
        for item in diff.removed:
            assert item.old is not None
            lines.append(
                f"- **{item.label}** ({item.old.designator_text}) — "
                f"{item.old.qty} pcs, {_fmt(item.old.unit_price)} USD"
            )
    if diff.changed:
        lines.extend(["", "## Changed", ""])
        for item in diff.changed:
            lines.append(f"- **{item.label}**: " + "; ".join(item.changes))
    if not (diff.added or diff.removed or diff.changed):
        lines.extend(["", "No part, quantity, price, lifecycle, or sourcing changes detected."])
    lines.append("")
    return "\n".join(lines)


def write_diff(diff: BomDiff, out_dir: str | Path, old_name: str, new_name: str) -> dict[str, Path]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    md_path = target / "bom-diff.md"
    json_path = target / "bom-diff.json"
    md_path.write_text(render_diff_markdown(diff, old_name, new_name), encoding="utf-8")
    json_path.write_text(json.dumps(diff.as_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return {"md": md_path, "json": json_path}

