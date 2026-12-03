from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path
from typing import Iterable

from .model import Analysis, BomLine


GRADE_LABELS = {
    "clear": "Clear",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "critical": "Critical",
}

GRADE_COLORS = {
    "clear": "#58e6d9",
    "low": "#9bd66b",
    "medium": "#ffc857",
    "high": "#ff8a3d",
    "critical": "#ff4d5e",
}


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _money(value: float | None) -> str:
    if value is None:
        return "—"
    if value >= 1000:
        return f"${value:,.0f}"
    if value >= 10:
        return f"${value:,.2f}"
    return f"${value:,.3f}"


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}%"


def _coverage(line: BomLine) -> str:
    if line.stock_coverage is None:
        return "—"
    return f"{line.stock_coverage:.1f}×"


def _flag_chips(line: BomLine, limit: int = 3) -> str:
    chips = []
    for flag in line.flags[:limit]:
        chips.append(
            f'<span class="chip chip-{_e(flag.severity)}" title="{_e(flag.message)}">'
            f"{_e(flag.label)}</span>"
        )
    if len(line.flags) > limit:
        chips.append(f'<span class="chip chip-more">+{len(line.flags) - limit}</span>')
    return "".join(chips) if chips else '<span class="chip chip-clear">clear</span>'


def _risk_counts(analysis: Analysis) -> dict[str, int]:
    counts = {key: 0 for key in GRADE_LABELS}
    for line in analysis.lines:
        counts[line.grade] += 1
    return counts


def _dimension_flags(analysis: Analysis) -> list[tuple[str, int, str]]:
    eol = sum(1 for line in analysis.lines if line.lifecycle == "eol")
    short = sum(1 for line in analysis.lines if line.stock_coverage is not None and line.stock_coverage < 1)
    long_lead = sum(
        1 for line in analysis.lines if line.lead_time_weeks is not None and line.lead_time_weeks >= 16
    )
    single = sum(
        1
        for line in analysis.lines
        if not line.alternates and (line.criticality == "high" or line.lifecycle in {"eol", "nrnd"})
    )
    gaps = analysis.summary.get("data_gap_count", 0)
    return [
        ("End-of-life", eol, "critical" if eol else "clear"),
        ("Stock short", short, "critical" if short else "clear"),
        ("Long lead", long_lead, "high" if long_lead else "clear"),
        ("Single source", single, "high" if single else "clear"),
        ("Data gaps", gaps, "medium" if gaps else "clear"),
    ]


def render_markdown(analysis: Analysis) -> str:
    counts = _risk_counts(analysis)
    lines = [
        f"# BOM Risk Report — {analysis.project_name}",
        "",
        f"**Overall risk:** `{analysis.overall_grade.upper()}` ({analysis.overall_score}/100)  ",
        f"**Build quantity:** {analysis.build_qty:,}  ",
        f"**Generated:** {analysis.generated_at}  ",
        f"**Source:** `{analysis.source_name or 'BOM'}`",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|---|---:|",
        f"| BOM lines | {analysis.summary['line_count']} |",
        f"| Unique parts | {analysis.summary['part_count']} |",
        f"| Required components | {analysis.summary['total_required_qty']:,} |",
        f"| Estimated BOM cost | {_money(analysis.summary['total_cost'])} |",
        f"| Cost in high/critical risk | {_money(analysis.summary['cost_at_risk'])} "
        f"({_pct(analysis.summary['cost_at_risk_pct'])}) |",
        f"| Lines with data gaps | {analysis.summary['data_gap_count']} |",
        f"| Longest lead time | {analysis.summary['max_lead_time_weeks'] or '—'} weeks |",
        "",
        "### Risk distribution",
        "",
        "| Grade | Lines |",
        "|---|---:|",
    ]
    for grade in ("critical", "high", "medium", "low", "clear"):
        lines.append(f"| {GRADE_LABELS[grade]} | {counts[grade]} |")

    lines.extend(["", "## Recommended actions", ""])
    for recommendation in analysis.recommendations:
        lines.append(f"- {recommendation}")

    high_risk = [
        line for line in analysis.worst_lines if line.grade in {"critical", "high"}
    ][:12]
    lines.extend(
        [
            "",
            "## Highest-risk lines",
            "",
            "| Part | Designators | Qty | Stock | Lead | Score | Drivers |",
            "|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for line in high_risk:
        drivers = "; ".join(flag.label for flag in line.flags[:4]) or "—"
        lines.append(
            f"| {line.label.replace('|', '/')} | {line.designator_text.replace('|', '/')} | "
            f"{line.qty} | {_coverage(line)} | "
            f"{line.lead_time_weeks if line.lead_time_weeks is not None else '—'} | "
            f"{line.score} | {drivers} |"
        )
    if not high_risk:
        lines.append("| — | — | — | — | — | — | No high/critical lines |")

    gaps = [
        line
        for line in analysis.lines
        if line.stock is None or line.unit_price is None or line.lifecycle == "unknown"
    ]
    if gaps:
        lines.extend(["", "## Data gaps", ""])
        for line in gaps[:20]:
            missing = []
            if line.stock is None:
                missing.append("stock")
            if line.unit_price is None:
                missing.append("price")
            if line.lifecycle == "unknown":
                missing.append("lifecycle")
            lines.append(f"- **{line.label}** ({line.designator_text}): missing {', '.join(missing)}")

    lines.extend(
        [
            "",
            "## Method",
            "",
            "Scores are additive, explainable risk points capped at 100 per line. "
            "The project grade is the worst line grade, so one release-blocking part "
            "cannot be hidden by low-risk passives. This is a planning aid, not a "
            "substitute for distributor or manufacturer confirmation.",
            "",
            "<sub>Generated by BOM Risk Radar · offline, zero-dependency supply-chain review.</sub>",
            "",
        ]
    )
    return "\n".join(lines)


def render_csv(analysis: Analysis, path: Path) -> None:
    fieldnames = [
        "row",
        "designators",
        "quantity",
        "required_quantity",
        "mpn",
        "manufacturer",
        "description",
        "lcsc",
        "unit_price",
        "stock",
        "stock_coverage",
        "lifecycle",
        "lead_time_weeks",
        "alternates",
        "criticality",
        "risk_score",
        "risk_grade",
        "risk_drivers",
        "extended_cost",
        "notes",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for line in analysis.lines:
            writer.writerow(
                {
                    "row": line.row,
                    "designators": " ".join(line.designators),
                    "quantity": line.qty,
                    "required_quantity": line.required_qty,
                    "mpn": line.mpn,
                    "manufacturer": line.manufacturer,
                    "description": line.description,
                    "lcsc": line.lcsc,
                    "unit_price": "" if line.unit_price is None else f"{line.unit_price:.6g}",
                    "stock": "" if line.stock is None else line.stock,
                    "stock_coverage": "" if line.stock_coverage is None else line.stock_coverage,
                    "lifecycle": line.lifecycle,
                    "lead_time_weeks": "" if line.lead_time_weeks is None else line.lead_time_weeks,
                    "alternates": " | ".join(line.alternates),
                    "criticality": line.criticality,
                    "risk_score": line.score,
                    "risk_grade": line.grade,
                    "risk_drivers": " | ".join(flag.label for flag in line.flags),
                    "extended_cost": "" if line.extended_cost is None else f"{line.extended_cost:.6g}",
                    "notes": line.notes,
                }
            )


def _render_radar(analysis: Analysis) -> str:
    dims = _dimension_flags(analysis)
    max_value = max([value for _, value, _ in dims] + [1])
    bars = []
    for label, value, severity in dims:
        width = max(3 if value else 0, round(value / max_value * 100))
        bars.append(
            f'<div class="meter-row"><span>{_e(label)}</span>'
            f'<div class="meter"><i class="bar bar-{_e(severity)}" style="width:{width}%"></i></div>'
            f"<b>{value}</b></div>"
        )
    return "".join(bars)


def _render_risk_distribution(analysis: Analysis) -> str:
    counts = _risk_counts(analysis)
    total = max(1, len(analysis.lines))
    segments = []
    legend = []
    for grade in ("critical", "high", "medium", "low", "clear"):
        width = counts[grade] / total * 100
        if width:
            segments.append(
                f'<span class="dist-seg" style="width:{width:.2f}%;background:{GRADE_COLORS[grade]}"></span>'
            )
        legend.append(
            f'<span class="legend-item"><i style="background:{GRADE_COLORS[grade]}"></i>'
            f"{GRADE_LABELS[grade]} <b>{counts[grade]}</b></span>"
        )
    return (
        f'<div class="dist-bar">{"".join(segments)}</div>'
        f'<div class="legend">{"".join(legend)}</div>'
    )


def _render_row(line: BomLine, build_qty: int) -> str:
    flags = "".join(
        f'<li><span class="flag-dot flag-{_e(flag.severity)}"></span>'
        f"<b>{_e(flag.label)}</b> <em>+{flag.points}</em><br>{_e(flag.message)}</li>"
        for flag in line.flags
    )
    why = (
        f'<details class="why"><summary>{len(line.flags)} signal{"s" if len(line.flags) != 1 else ""}</summary>'
        f'<ul class="why-list">{flags}</ul></details>'
        if line.flags
        else '<span class="muted">No flags</span>'
    )
    part = (
        f'<div class="part"><span class="refs">{_e(line.designator_text)}</span>'
        f'<strong>{_e(line.label)}</strong>'
        f'<small>{_e(line.manufacturer or "Unknown manufacturer")}'
        f'{" · " + _e(line.description) if line.description and line.description != line.label else ""}'
        f"</small></div>"
    )
    stock = (
        f'<span class="num">{line.stock:,}</span><small>{_coverage(line)} cover</small>'
        if line.stock is not None
        else '<span class="num muted">Unknown</span>'
    )
    lead = (
        f'<span class="num">{line.lead_time_weeks:g}w</span>'
        if line.lead_time_weeks is not None
        else '<span class="num muted">—</span>'
    )
    return f"""
    <tr data-risk="{_e(line.grade)}" data-search="{_e((line.label + ' ' + line.designator_text + ' ' + line.manufacturer + ' ' + line.description).lower())}">
      <td>
        <div class="risk-cell">
          <span class="risk-badge risk-{_e(line.grade)}">{_e(GRADE_LABELS[line.grade])}</span>
          <span class="risk-score">{line.score}</span>
        </div>
        <div class="chips">{_flag_chips(line)}</div>
      </td>
      <td>{part}</td>
      <td class="right"><span class="num">{line.required_qty:,}</span><small>{line.qty} × {build_qty:,} build</small></td>
      <td>{stock}</td>
      <td>{lead}</td>
      <td class="right"><span class="num">{_money(line.extended_cost)}</span></td>
      <td>{why}</td>
    </tr>"""


def render_html(analysis: Analysis) -> str:
    counts = _risk_counts(analysis)
    markdown = render_markdown(analysis)
    grade_color = GRADE_COLORS[analysis.overall_grade]
    rows = "".join(_render_row(line, analysis.build_qty) for line in analysis.worst_lines)
    recommendations = "".join(
        f'<li><span>{index:02d}</span><p>{_e(text)}</p></li>'
        for index, text in enumerate(analysis.recommendations, start=1)
    )
    data_gap = analysis.summary.get("data_gap_count", 0)
    cost_at_risk_pct = analysis.summary.get("cost_at_risk_pct")
    score_angle = max(0, min(100, analysis.overall_score)) * 3.6
    markdown_json = (
        json.dumps(markdown)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    radar = _render_radar(analysis)
    distribution = _render_risk_distribution(analysis)
    source = analysis.source_name or "BOM"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/svg+xml" href="logo.svg">
<title>BOM Risk Radar — {_e(analysis.project_name)}</title>
<style>
:root {{
  --ink:#07110f;
  --ink-2:#0c1b18;
  --panel:#0f2420;
  --panel-2:#132c27;
  --line:#23453c;
  --text:#e7f2e9;
  --muted:#8fa9a0;
  --lime:#b7ff4a;
  --cyan:#58e6d9;
  --amber:#ffc857;
  --orange:#ff8a3d;
  --red:#ff4d5e;
  --grade:{grade_color};
  --mono:"Azeret Mono","Cascadia Mono","SFMono-Regular",Consolas,"Liberation Mono",monospace;
  --display:"Bahnschrift SemiCondensed","DIN Condensed","Arial Narrow",Impact,sans-serif;
}}
* {{ box-sizing:border-box; }}
html {{ background:var(--ink); }}
body {{
  margin:0; color:var(--text); background:
    radial-gradient(900px 500px at 85% -10%, rgba(88,230,217,.12), transparent 65%),
    radial-gradient(700px 400px at -10% 20%, rgba(183,255,74,.08), transparent 60%),
    var(--ink);
  font-family:var(--mono); font-size:14px; line-height:1.55;
}}
body:before {{
  content:""; position:fixed; inset:0; pointer-events:none; z-index:9; opacity:.25;
  background-image:linear-gradient(rgba(255,255,255,.02) 1px, transparent 1px);
  background-size:100% 4px;
}}
::selection {{ background:var(--lime); color:var(--ink); }}
a {{ color:var(--cyan); }}
.wrap {{ max-width:1500px; margin:0 auto; padding:26px 34px 60px; }}
.masthead {{
  display:flex; align-items:center; justify-content:space-between; gap:20px;
  padding-bottom:18px; border-bottom:1px solid var(--line);
}}
.brand {{ display:flex; align-items:center; gap:12px; letter-spacing:.14em; font-size:12px; font-weight:700; }}
.mark {{
  display:grid; place-items:center; width:26px; height:26px; border:1px solid var(--lime);
  color:var(--lime); border-radius:50%; box-shadow:0 0 26px rgba(183,255,74,.25);
  font-size:16px;
}}
.brand span:last-child {{ color:var(--muted); font-weight:400; }}
.meta {{ color:var(--muted); font-size:11px; text-align:right; letter-spacing:.04em; }}
.hero {{
  display:grid; grid-template-columns:minmax(0,1fr) 340px; gap:38px; align-items:end;
  padding:60px 0 34px;
}}
.eyebrow {{ color:var(--lime); letter-spacing:.2em; font-size:11px; margin:0 0 14px; }}
h1 {{
 font-family:var(--display); font-size:clamp(56px,8vw,126px); line-height:.86;
  letter-spacing:-.025em; margin:0 0 24px; font-weight:700; text-wrap:balance;
}}
.lede {{ color:#b9ccc3; max-width:760px; font-size:15px; margin:0 0 30px; }}
.lede strong {{ color:var(--text); }}
.hero-stats {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:1px; background:var(--line); border:1px solid var(--line); }}
.stat {{ background:var(--ink-2); padding:17px 16px 15px; min-height:92px; }}
.stat b {{ display:block; font-family:var(--display); font-size:34px; line-height:1; margin-bottom:9px; }}
.stat span {{ color:var(--muted); font-size:10px; letter-spacing:.1em; text-transform:uppercase; }}
.score-panel {{
  border:1px solid var(--line); background:linear-gradient(155deg,var(--panel-2),var(--ink-2));
  padding:24px; position:relative; overflow:hidden;
}}
.score-panel:after {{
  content:""; position:absolute; inset:8px; border:1px dashed rgba(143,169,160,.14); pointer-events:none;
}}
.score-ring {{
  width:220px; height:220px; margin:4px auto 22px; border-radius:50%;
  background:conic-gradient(var(--grade) 0 {score_angle}deg, #1a332d {score_angle}deg 360deg);
  display:grid; place-items:center; position:relative;
  box-shadow:0 0 70px color-mix(in srgb, var(--grade) 18%, transparent);
}}
.score-ring:before {{ content:""; position:absolute; inset:14px; border-radius:50%; background:var(--ink-2); }}
.score-inner {{ position:relative; text-align:center; z-index:1; }}
.score-inner b {{ display:block; font-family:var(--display); font-size:86px; line-height:.85; }}
.score-inner span {{ display:block; color:var(--grade); letter-spacing:.16em; font-size:11px; margin-top:12px; }}
.score-caption {{ color:var(--muted); text-align:center; font-size:11px; }}
.score-caption strong {{ color:var(--text); }}
.section {{ margin-top:26px; }}
.grid-2 {{ display:grid; grid-template-columns:1.05fr .95fr; gap:16px; }}
.panel {{ border:1px solid var(--line); background:rgba(15,36,32,.78); padding:22px; }}
.panel h2 {{ font-size:11px; letter-spacing:.18em; color:var(--lime); margin:0 0 19px; text-transform:uppercase; }}
.radar {{ display:grid; gap:15px; }}
.meter-row {{ display:grid; grid-template-columns:120px 1fr 28px; gap:12px; align-items:center; font-size:11px; }}
.meter-row span {{ color:#b9ccc3; }}
.meter-row b {{ text-align:right; font-size:12px; }}
.meter {{ height:9px; background:#16302a; border:1px solid #23453c; overflow:hidden; }}
.bar {{ display:block; height:100%; }}
.bar-critical {{ background:var(--red); box-shadow:0 0 20px rgba(255,77,94,.45); }}
.bar-high {{ background:var(--orange); }}
.bar-medium {{ background:var(--amber); }}
.bar-clear {{ background:var(--cyan); }}
.dist-bar {{ display:flex; height:22px; gap:2px; background:#0b1a17; border:1px solid var(--line); padding:3px; }}
.dist-seg {{ min-width:2px; }}
.legend {{ display:flex; flex-wrap:wrap; gap:10px 16px; margin-top:14px; color:var(--muted); font-size:10px; }}
.legend-item {{ display:flex; align-items:center; gap:6px; }}
.legend-item i {{ width:7px; height:7px; display:inline-block; }}
.legend-item b {{ color:var(--text); }}
.actions {{ list-style:none; margin:0; padding:0; display:grid; gap:1px; background:var(--line); border:1px solid var(--line); }}
.actions li {{ display:grid; grid-template-columns:34px 1fr; gap:13px; background:var(--ink-2); padding:13px 14px; }}
.actions li > span {{ color:var(--lime); font-size:10px; padding-top:2px; }}
.actions p {{ margin:0; color:#c7d8cf; font-size:12px; }}
.table-panel {{ margin-top:16px; padding:0; overflow:hidden; }}
.table-head {{ display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:14px; padding:18px 20px; border-bottom:1px solid var(--line); }}
.table-title {{ display:flex; align-items:baseline; gap:10px; }}
.table-title h2 {{ margin:0; }}
.table-title span {{ color:var(--muted); font-size:10px; }}
.tools {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; }}
.search {{ background:var(--ink); border:1px solid var(--line); color:var(--text); padding:9px 11px; min-width:220px; font:inherit; font-size:11px; outline:none; }}
.search:focus {{ border-color:var(--lime); }}
.filter {{ background:transparent; color:var(--muted); border:1px solid var(--line); padding:8px 10px; font:inherit; font-size:10px; cursor:pointer; }}
.filter.active {{ color:var(--ink); background:var(--lime); border-color:var(--lime); }}
.filter:hover {{ border-color:var(--lime); color:var(--text); }}
.table-scroll {{ overflow:auto; max-height:760px; }}
table {{ width:100%; border-collapse:collapse; min-width:1120px; }}
thead th {{ position:sticky; top:0; z-index:2; background:#0b1b18; color:var(--muted); text-align:left; font-size:9px; letter-spacing:.12em; text-transform:uppercase; padding:11px 12px; border-bottom:1px solid var(--line); }}
tbody td {{ padding:15px 12px; border-bottom:1px solid rgba(35,69,60,.65); vertical-align:top; }}
tbody tr:hover {{ background:rgba(183,255,74,.035); }}
tbody tr.hidden {{ display:none; }}
.num {{ font-variant-numeric:tabular-nums; white-space:nowrap; }}
td small {{ display:block; color:var(--muted); font-size:9px; margin-top:3px; white-space:nowrap; }}
.right {{ text-align:right; }}
.risk-cell {{ display:flex; align-items:center; gap:8px; }}
.risk-badge {{ display:inline-block; padding:3px 6px; font-size:8px; letter-spacing:.1em; text-transform:uppercase; border:1px solid; }}
.risk-score {{ font-size:11px; color:var(--muted); }}
.risk-critical {{ color:var(--red); border-color:var(--red); background:rgba(255,77,94,.08); }}
.risk-high {{ color:var(--orange); border-color:var(--orange); background:rgba(255,138,61,.08); }}
.risk-medium {{ color:var(--amber); border-color:var(--amber); background:rgba(255,200,87,.07); }}
.risk-low {{ color:#9bd66b; border-color:#9bd66b; background:rgba(155,214,107,.06); }}
.risk-clear {{ color:var(--cyan); border-color:var(--cyan); background:rgba(88,230,217,.05); }}
.chips {{ display:flex; flex-wrap:wrap; gap:3px; margin-top:8px; max-width:190px; }}
.chip {{ font-size:8px; padding:2px 5px; border:1px solid var(--line); color:var(--muted); }}
.chip-critical {{ color:var(--red); border-color:rgba(255,77,94,.45); }}
.chip-high {{ color:var(--orange); border-color:rgba(255,138,61,.45); }}
.chip-medium {{ color:var(--amber); border-color:rgba(255,200,87,.4); }}
.chip-low, .chip-clear {{ color:var(--cyan); }}
.chip-more {{ color:var(--muted); }}
.part strong {{ display:block; font-size:12px; color:var(--text); }}
.part small {{ white-space:normal; max-width:330px; }}
.refs {{ display:block; color:var(--lime); font-size:10px; margin-bottom:3px; }}
.muted {{ color:var(--muted); }}
.why summary {{ cursor:pointer; color:var(--cyan); font-size:10px; white-space:nowrap; }}
.why-list {{ position:static; width:330px; margin:8px 0 0; padding:14px 16px 14px 28px; list-style:none; background:#0a1916; border:1px solid var(--line); box-shadow:0 18px 50px rgba(0,0,0,.45); }}
.why-list li {{ margin:0 0 11px; color:var(--muted); font-size:10px; line-height:1.4; position:relative; }}
.why-list li:last-child {{ margin-bottom:0; }}
.why-list b {{ color:var(--text); }}
.why-list em {{ color:var(--orange); font-style:normal; }}
.flag-dot {{ position:absolute; left:-14px; top:5px; width:6px; height:6px; }}
.flag-critical {{ background:var(--red); }}
.flag-high {{ background:var(--orange); }}
.flag-medium {{ background:var(--amber); }}
.flag-low {{ background:var(--cyan); }}
.toolbar {{ display:flex; gap:8px; }}
.ghost {{ background:transparent; color:var(--text); border:1px solid var(--line); padding:9px 11px; font:inherit; font-size:10px; cursor:pointer; }}
.ghost:hover {{ border-color:var(--lime); color:var(--lime); }}
footer {{ display:flex; justify-content:space-between; gap:20px; margin-top:28px; padding-top:18px; border-top:1px solid var(--line); color:var(--muted); font-size:10px; }}
footer strong {{ color:var(--text); }}
@media (max-width:980px) {{
  .wrap {{ padding:18px; }}
  .hero {{ grid-template-columns:1fr; padding-top:34px; }}
  .hero-stats {{ grid-template-columns:repeat(2,1fr); }}
  .grid-2 {{ grid-template-columns:1fr; }}
  .score-panel {{ max-width:420px; }}
  .meta {{ display:none; }}
}}
@media (max-width:620px) {{
  h1 {{ font-size:54px; }}
  .hero-stats {{ grid-template-columns:1fr 1fr; }}
  .stat b {{ font-size:28px; }}
  .table-head {{ align-items:flex-start; }}
  .search {{ width:100%; min-width:0; }}
  footer {{ display:block; line-height:2; }}
}}
@media print {{
  body {{ background:#fff; color:#111; }}
  body:before, .tools, .toolbar {{ display:none; }}
  .wrap {{ max-width:none; padding:10mm; }}
  .panel, .score-panel {{ background:#fff; border-color:#bbb; }}
  .stat, .actions li {{ background:#f6f6f6; }}
  .table-scroll {{ max-height:none; overflow:visible; }}
  table {{ min-width:0; }}
  thead th {{ position:static; background:#eee; color:#111; }}
  .part strong, .actions p, .lede, .meter-row span {{ color:#111; }}
  .why-list {{ position:static; box-shadow:none; background:#fff; }}
}}
</style>
</head>
<body>
<div class="wrap">
  <header class="masthead">
    <div class="brand"><span class="mark">◉</span><span>BOM RISK RADAR</span><span>/ OFFLINE REVIEW</span></div>
    <div class="meta">GENERATED {_e(analysis.generated_at)}<br>SOURCE {_e(source)} · BUILD {analysis.build_qty:,}</div>
  </header>

  <section class="hero">
    <div>
      <p class="eyebrow">SUPPLY-CHAIN EXPOSURE / SCAN 001</p>
      <h1>{_e(analysis.project_name)}</h1>
      <p class="lede">A release-readiness scan of <strong>{analysis.summary['line_count']} BOM lines</strong> for
      lifecycle, availability, lead-time, sourcing, and data-quality risk. The worst line sets the
      project grade, because one unobtainable part can stop a build.</p>
      <div class="hero-stats">
        <div class="stat"><b>{analysis.summary['line_count']}</b><span>BOM lines</span></div>
        <div class="stat"><b>{analysis.summary['part_count']}</b><span>Unique parts</span></div>
        <div class="stat"><b>{counts['critical'] + counts['high']}</b><span>High + critical</span></div>
        <div class="stat"><b>{_money(analysis.summary['cost_at_risk'])}</b><span>Cost at risk ({_pct(cost_at_risk_pct)})</span></div>
      </div>
    </div>
    <aside class="score-panel">
      <div class="score-ring"><div class="score-inner"><b>{analysis.overall_score}</b><span>{_e(analysis.overall_grade.upper())}</span></div></div>
      <div class="score-caption">Worst-line risk score<br><strong>{analysis.average_score}</strong> average across BOM</div>
    </aside>
  </section>

  <section class="grid-2 section">
    <article class="panel">
      <h2>Risk distribution</h2>
      {distribution}
      <div style="height:22px"></div>
      <h2>Exposure by dimension</h2>
      <div class="radar">{radar}</div>
    </article>
    <article class="panel">
      <h2>Recommended actions</h2>
      <ol class="actions">{recommendations}</ol>
    </article>
  </section>

  <section class="panel table-panel">
    <div class="table-head">
      <div class="table-title"><h2>Line-by-line scan</h2><span id="row-count">{len(analysis.lines)} lines</span></div>
      <div class="tools">
        <input id="search" class="search" type="search" placeholder="Search part, MPN, designator…" aria-label="Search BOM">
        <button class="filter active" data-filter="all">All</button>
        <button class="filter" data-filter="critical">Critical</button>
        <button class="filter" data-filter="high">High</button>
        <button class="filter" data-filter="medium">Medium</button>
        <button class="filter" data-filter="clear">Clear</button>
      </div>
      <div class="toolbar">
        <button class="ghost" id="print">Print</button>
        <button class="ghost" id="copy">Copy Markdown</button>
      </div>
    </div>
    <div class="table-scroll">
      <table>
        <thead>
          <tr><th>Risk</th><th>Part</th><th class="right">Qty</th><th>Stock</th><th>Lead</th><th class="right">Ext. cost</th><th>Why</th></tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </section>

  <footer>
    <span><strong>BOM Risk Radar</strong> · additive, explainable risk scoring · {_e(analysis.build_qty)}-unit build</span>
    <span>{data_gap} data gap{'s' if data_gap != 1 else ''} · Verify all availability with distributors before ordering.</span>
  </footer>
</div>
<script>
const markdown = {markdown_json};
const rows = Array.from(document.querySelectorAll("tbody tr"));
const search = document.getElementById("search");
const filters = Array.from(document.querySelectorAll(".filter"));
let activeFilter = "all";
function applyFilters() {{
  const query = search.value.trim().toLowerCase();
  let visible = 0;
  for (const row of rows) {{
    const riskOK = activeFilter === "all" || row.dataset.risk === activeFilter;
    const searchOK = !query || row.dataset.search.includes(query);
    const show = riskOK && searchOK;
    row.classList.toggle("hidden", !show);
    if (show) visible++;
  }}
  document.getElementById("row-count").textContent = visible + " of " + rows.length + " lines";
}}
search.addEventListener("input", applyFilters);
for (const button of filters) {{
  button.addEventListener("click", () => {{
    activeFilter = button.dataset.filter;
    filters.forEach((item) => item.classList.toggle("active", item === button));
    applyFilters();
  }});
}}
document.getElementById("print").addEventListener("click", () => window.print());
document.getElementById("copy").addEventListener("click", async (event) => {{
  try {{
    await navigator.clipboard.writeText(markdown);
    event.target.textContent = "Copied";
    setTimeout(() => event.target.textContent = "Copy Markdown", 1400);
  }} catch (error) {{
    event.target.textContent = "Copy failed";
  }}
}});
</script>
</body>
</html>
"""


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "bom"


def write_reports(
    analysis: Analysis,
    out_dir: str | Path,
    formats: Iterable[str] = ("html", "md", "json", "csv"),
) -> dict[str, Path]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for file_format in formats:
        file_format = file_format.lower().strip()
        if file_format == "html":
            path = target / "bom-risk.html"
            path.write_text(render_html(analysis), encoding="utf-8")
        elif file_format in {"md", "markdown"}:
            path = target / "bom-risk.md"
            path.write_text(render_markdown(analysis), encoding="utf-8")
        elif file_format == "json":
            path = target / "bom-risk.json"
            path.write_text(json.dumps(analysis.as_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        elif file_format == "csv":
            path = target / "bom-risk.csv"
            render_csv(analysis, path)
        else:
            raise ValueError(f"Unknown report format: {file_format}")
        paths[file_format] = path
    return paths

