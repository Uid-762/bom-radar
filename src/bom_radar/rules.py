from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from .model import Analysis, BomLine, RiskFlag, grade_for_score


@dataclass(frozen=True)
class RuleConfig:
    build_qty: int = 1
    low_stock_multiplier: float = 5.0
    high_lead_weeks: float = 16.0


def _add(
    flags: list[RiskFlag],
    code: str,
    label: str,
    points: int,
    severity: str,
    message: str,
) -> None:
    if points > 0:
        flags.append(RiskFlag(code, label, points, severity, message))


def score_line(line: BomLine, config: RuleConfig) -> BomLine:
    flags: list[RiskFlag] = []
    line.required_qty = line.qty * max(1, config.build_qty)
    line.extended_cost = (
        round(line.unit_price * line.required_qty, 4)
        if line.unit_price is not None
        else None
    )
    line.stock_coverage = (
        round(line.stock / line.required_qty, 2)
        if line.stock is not None and line.required_qty > 0
        else None
    )

    if line.lifecycle == "eol":
        _add(
            flags,
            "lifecycle.eol",
            "End-of-life",
            45,
            "critical",
            "Part is obsolete, discontinued, or last-time-buy. Qualify a replacement.",
        )
    elif line.lifecycle == "nrnd":
        _add(
            flags,
            "lifecycle.nrnd",
            "NRND",
            28,
            "high",
            "Not recommended for new designs. Avoid introducing it into a new build.",
        )
    elif line.lifecycle == "unknown":
        _add(
            flags,
            "lifecycle.unknown",
            "Lifecycle unknown",
            8,
            "medium",
            "Lifecycle is missing or not recognized. Check the manufacturer page.",
        )
    elif line.lifecycle == "preview":
        _add(
            flags,
            "lifecycle.preview",
            "Preview part",
            8,
            "medium",
            "Preview or sampling status can hide availability and qualification risk.",
        )

    if line.stock is None:
        _add(
            flags,
            "stock.unknown",
            "Stock unknown",
            10,
            "medium",
            "No stock figure is available. Add stock data or verify with the distributor.",
        )
    elif line.stock_coverage is not None:
        if line.stock_coverage < 1:
            _add(
                flags,
                "stock.short",
                "Stock short",
                32,
                "critical",
                f"Only {line.stock:,} in stock for a {line.required_qty:,}-unit build. "
                "Buy or reserve material before release.",
            )
        elif line.stock_coverage < 2:
            _add(
                flags,
                "stock.tight",
                "Tight stock",
                22,
                "high",
                f"Stock covers {line.stock_coverage:.1f}× this build. Not enough buffer.",
            )
        elif line.stock_coverage < config.low_stock_multiplier:
            _add(
                flags,
                "stock.low",
                "Low buffer",
                12,
                "medium",
                f"Stock covers {line.stock_coverage:.1f}× this build. Consider a second source.",
            )

    if line.lead_time_weeks is None:
        _add(
            flags,
            "lead.unknown",
            "Lead time unknown",
            3,
            "low",
            "Lead time is missing. Add it for better production planning.",
        )
    elif line.lead_time_weeks >= max(26, config.high_lead_weeks * 1.6):
        _add(
            flags,
            "lead.extreme",
            "Extreme lead time",
            24,
            "critical",
            f"{line.lead_time_weeks:g}-week lead time can block the build.",
        )
    elif line.lead_time_weeks >= config.high_lead_weeks:
        _add(
            flags,
            "lead.high",
            "Long lead time",
            17,
            "high",
            f"{line.lead_time_weeks:g}-week lead time needs an early order or buffer stock.",
        )
    elif line.lead_time_weeks >= 8:
        _add(
            flags,
            "lead.watch",
            "Lead time watch",
            9,
            "medium",
            f"{line.lead_time_weeks:g}-week lead time should be tracked.",
        )

    if not line.alternates:
        if line.lifecycle in {"eol", "nrnd"}:
            _add(
                flags,
                "source.no_alternate",
                "No second source",
                12,
                "high",
                "No alternate is listed for a part with lifecycle risk.",
            )
        if line.criticality == "high":
            _add(
                flags,
                "source.critical",
                "Critical single source",
                12,
                "high",
                "Safety-, power-, or function-critical part has no alternate.",
            )

    if not line.mpn and not line.lcsc:
        _add(
            flags,
            "data.identity",
            "No MPN / LCSC",
            12,
            "high",
            "The line cannot be sourced or checked without a manufacturer or supplier part number.",
        )
    if line.unit_price is None:
        _add(
            flags,
            "data.price",
            "No price",
            4,
            "low",
            "Unit price is missing; cost-at-risk cannot be calculated.",
        )

    if line.criticality == "high":
        _add(
            flags,
            "criticality.high",
            "High criticality",
            8,
            "medium",
            "This part is marked critical to the design.",
        )
    elif line.criticality == "medium":
        _add(
            flags,
            "criticality.medium",
            "Medium criticality",
            4,
            "low",
            "This part is marked medium criticality.",
        )

    flags.sort(key=lambda flag: (flag.points, flag.severity), reverse=True)
    line.flags = flags
    line.score = min(100, sum(flag.points for flag in flags))
    line.grade = grade_for_score(line.score)
    return line


def _build_recommendations(lines: list[BomLine], cost_at_risk: float, total_cost: float) -> list[str]:
    recommendations: list[str] = []
    eol = [line for line in lines if line.lifecycle == "eol"]
    nrnd = [line for line in lines if line.lifecycle == "nrnd"]
    short = [line for line in lines if line.stock_coverage is not None and line.stock_coverage < 1]
    no_alt = [
        line
        for line in lines
        if not line.alternates and (line.criticality == "high" or line.lead_time_weeks and line.lead_time_weeks >= 16)
    ]
    gaps = [
        line
        for line in lines
        if line.stock is None or line.unit_price is None or line.lifecycle == "unknown"
    ]
    long_lead = [
        line
        for line in lines
        if line.lead_time_weeks is not None and line.lead_time_weeks >= 16
    ]

    if eol:
        names = ", ".join(line.label for line in eol[:4])
        recommendations.append(f"Qualify replacements for end-of-life parts: {names}.")
    if nrnd:
        names = ", ".join(line.label for line in nrnd[:4])
        recommendations.append(f"Do not introduce NRND parts into the next revision: {names}.")
    if short:
        names = ", ".join(line.label for line in short[:4])
        recommendations.append(f"Buy or reserve stock now; these lines cannot cover the build: {names}.")
    if no_alt:
        names = ", ".join(line.label for line in no_alt[:4])
        recommendations.append(f"Add a qualified second source for critical / long-lead parts: {names}.")
    if long_lead:
        recommendations.append(
            f"Place orders for {len(long_lead)} long-lead line(s) before the design freeze."
        )
    if gaps:
        recommendations.append(
            f"Fill missing lifecycle, stock, or price data for {len(gaps)} line(s)."
        )
    if total_cost > 0 and cost_at_risk / total_cost >= 0.35:
        recommendations.append(
            f"{cost_at_risk / total_cost:.0%} of BOM cost is in high/critical-risk lines. "
            "Review the top risks before committing the build."
        )
    if not recommendations:
        recommendations.append("No major supply-chain red flags found. Re-check before each build.")
    return recommendations


def analyze(
    lines: Iterable[BomLine],
    *,
    project_name: str,
    build_qty: int = 1,
    source_name: str = "",
    source_encoding: str = "utf-8",
) -> Analysis:
    if build_qty < 1:
        raise ValueError("build_qty must be at least 1")

    config = RuleConfig(build_qty=build_qty)
    scored = [score_line(line, config) for line in lines]
    if not scored:
        raise ValueError("Cannot analyze an empty BOM")

    scores = [line.score for line in scored]
    overall_score = max(scores)
    overall_grade = grade_for_score(overall_score)
    average_score = round(sum(scores) / len(scores), 1)

    counts = {grade: 0 for grade in ("clear", "low", "medium", "high", "critical")}
    for line in scored:
        counts[line.grade] += 1

    total_cost = round(sum(line.extended_cost for line in scored if line.extended_cost is not None), 2)
    cost_at_risk = round(
        sum(
            line.extended_cost
            for line in scored
            if line.extended_cost is not None and line.grade in {"high", "critical"}
        ),
        2,
    )
    lifecycle_counts: dict[str, int] = {}
    for line in scored:
        lifecycle_counts[line.lifecycle] = lifecycle_counts.get(line.lifecycle, 0) + 1

    summary = {
        "line_count": len(scored),
        "part_count": len({line.identity for line in scored if line.identity}),
        "total_required_qty": sum(line.required_qty for line in scored),
        "total_cost": total_cost,
        "cost_at_risk": cost_at_risk,
        "cost_at_risk_pct": round(cost_at_risk / total_cost * 100, 1) if total_cost else None,
        "risk_counts": counts,
        "lifecycle_counts": lifecycle_counts,
        "data_gap_count": sum(
            1
            for line in scored
            if line.stock is None or line.unit_price is None or line.lifecycle == "unknown"
        ),
        "no_alternate_count": sum(1 for line in scored if not line.alternates),
        "max_lead_time_weeks": max(
            (line.lead_time_weeks for line in scored if line.lead_time_weeks is not None),
            default=None,
        ),
    }
    recommendations = _build_recommendations(scored, cost_at_risk, total_cost)

    return Analysis(
        project_name=project_name,
        build_qty=build_qty,
        lines=scored,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        source_name=source_name,
        source_encoding=source_encoding,
        overall_score=overall_score,
        overall_grade=overall_grade,
        average_score=average_score,
        summary=summary,
        recommendations=recommendations,
    )

