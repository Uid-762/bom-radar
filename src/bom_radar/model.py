from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


RISK_ORDER: dict[str, int] = {
    "clear": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


@dataclass
class RiskFlag:
    """One explainable reason why a BOM line received risk points."""

    code: str
    label: str
    points: int
    severity: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "points": self.points,
            "severity": self.severity,
            "message": self.message,
        }


@dataclass
class BomLine:
    row: int
    designators: list[str] = field(default_factory=list)
    qty: int = 0
    mpn: str = ""
    manufacturer: str = ""
    description: str = ""
    lcsc: str = ""
    unit_price: float | None = None
    stock: int | None = None
    lifecycle: str = "unknown"
    lead_time_weeks: float | None = None
    alternates: list[str] = field(default_factory=list)
    criticality: str = "normal"
    notes: str = ""
    raw: dict[str, str] = field(default_factory=dict)

    # Filled in by the rules engine.
    score: int = 0
    grade: str = "clear"
    flags: list[RiskFlag] = field(default_factory=list)
    required_qty: int = 0
    extended_cost: float | None = None
    stock_coverage: float | None = None

    @property
    def identity(self) -> str:
        return (self.mpn or self.lcsc or self.description).strip().lower()

    @property
    def label(self) -> str:
        return self.mpn or self.lcsc or self.description or f"Row {self.row}"

    @property
    def designator_text(self) -> str:
        return ", ".join(self.designators) if self.designators else "—"

    def as_dict(self) -> dict[str, Any]:
        return {
            "row": self.row,
            "designators": self.designators,
            "qty": self.qty,
            "mpn": self.mpn,
            "manufacturer": self.manufacturer,
            "description": self.description,
            "lcsc": self.lcsc,
            "unit_price": self.unit_price,
            "stock": self.stock,
            "lifecycle": self.lifecycle,
            "lead_time_weeks": self.lead_time_weeks,
            "alternates": self.alternates,
            "criticality": self.criticality,
            "notes": self.notes,
            "score": self.score,
            "grade": self.grade,
            "flags": [flag.as_dict() for flag in self.flags],
            "required_qty": self.required_qty,
            "extended_cost": self.extended_cost,
            "stock_coverage": self.stock_coverage,
        }


@dataclass
class Analysis:
    project_name: str
    build_qty: int
    lines: list[BomLine]
    generated_at: str
    source_name: str = ""
    source_encoding: str = "utf-8"
    overall_score: int = 0
    overall_grade: str = "clear"
    average_score: float = 0.0
    summary: dict[str, Any] = field(default_factory=dict)
    recommendations: list[str] = field(default_factory=list)

    @property
    def worst_lines(self) -> list[BomLine]:
        return sorted(
            self.lines,
            key=lambda line: (line.score, line.extended_cost or 0.0),
            reverse=True,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "project_name": self.project_name,
            "build_qty": self.build_qty,
            "generated_at": self.generated_at,
            "source_name": self.source_name,
            "source_encoding": self.source_encoding,
            "overall_score": self.overall_score,
            "overall_grade": self.overall_grade,
            "average_score": self.average_score,
            "summary": self.summary,
            "recommendations": self.recommendations,
            "lines": [line.as_dict() for line in self.lines],
        }


def grade_for_score(score: int) -> str:
    if score >= 80:
        return "critical"
    if score >= 60:
        return "high"
    if score >= 35:
        return "medium"
    if score > 0:
        return "low"
    return "clear"


def worst_grade(*grades: str) -> str:
    return max(grades, key=lambda grade: RISK_ORDER.get(grade, 0), default="clear")

