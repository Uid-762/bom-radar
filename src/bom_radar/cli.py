from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .demo import write_demo_bom
from .diff import diff_boms, render_diff_markdown, write_diff
from .model import RISK_ORDER
from .parse import BomParseError, load_bom, write_template
from .report import render_markdown, write_reports
from .rules import analyze


def _formats(value: str) -> list[str]:
    formats = [item.strip().lower() for item in value.split(",") if item.strip()]
    allowed = {"html", "md", "markdown", "json", "csv"}
    invalid = [item for item in formats if item not in allowed]
    if invalid:
        raise argparse.ArgumentTypeError(f"Unknown format(s): {', '.join(invalid)}")
    return formats or ["html", "md", "json", "csv"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bom-radar",
        description="Offline supply-chain risk analysis for hardware BOMs.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze_parser = subparsers.add_parser("analyze", help="Score a BOM and write reports.")
    analyze_parser.add_argument("bom", help="Path to a CSV/TSV BOM.")
    analyze_parser.add_argument("--build-qty", type=int, default=1, help="Units being built (default: 1).")
    analyze_parser.add_argument("--project", default=None, help="Project name for the report.")
    analyze_parser.add_argument(
        "--out",
        default="bom-radar-report",
        help="Output directory (default: bom-radar-report).",
    )
    analyze_parser.add_argument(
        "--format",
        type=_formats,
        default=["html", "md", "json", "csv"],
        help="Comma-separated output formats: html,md,json,csv.",
    )
    analyze_parser.add_argument(
        "--fail-on",
        choices=["none", "low", "medium", "high", "critical"],
        default="none",
        help="Exit with code 2 when the overall grade reaches this level.",
    )
    analyze_parser.add_argument("--quiet", action="store_true", help="Only print output paths.")

    diff_parser = subparsers.add_parser("diff", help="Compare two BOM revisions.")
    diff_parser.add_argument("old", help="Old BOM.")
    diff_parser.add_argument("new", help="New BOM.")
    diff_parser.add_argument("--build-qty", type=int, default=1, help="Units being built (default: 1).")
    diff_parser.add_argument("--out", default=None, help="Optional output directory.")

    demo_parser = subparsers.add_parser("demo", help="Generate a synthetic demo BOM and report.")
    demo_parser.add_argument("--out", default="bom-radar-demo", help="Demo directory.")
    demo_parser.add_argument("--build-qty", type=int, default=250, help="Synthetic build quantity.")

    init_parser = subparsers.add_parser("init", help="Write a CSV template.")
    init_parser.add_argument("path", nargs="?", default="bom-template.csv", help="Template path.")

    validate_parser = subparsers.add_parser("validate", help="Parse a BOM without generating reports.")
    validate_parser.add_argument("bom", help="Path to a CSV/TSV BOM.")

    return parser


def _analyze_file(
    bom_path: str,
    build_qty: int,
    project: str | None,
    out_dir: str,
    formats: list[str],
) -> tuple:
    parsed = load_bom(bom_path)
    source = Path(bom_path)
    analysis = analyze(
        parsed.lines,
        project_name=project or source.stem.replace("_", " ").replace("-", " ").title(),
        build_qty=build_qty,
        source_name=source.name,
        source_encoding=parsed.encoding,
    )
    paths = write_reports(analysis, out_dir, formats)
    return analysis, parsed, paths


def _print_summary(analysis, parsed, paths) -> None:
    counts = analysis.summary["risk_counts"]
    print()
    print(f"  BOM Risk Radar / {analysis.project_name}")
    print(f"  Grade: {analysis.overall_grade.upper()}  Score: {analysis.overall_score}/100  "
          f"Build: {analysis.build_qty:,}")
    print(f"  Lines: {analysis.summary['line_count']}  "
          f"High+Critical: {counts['high'] + counts['critical']}  "
          f"Cost at risk: ${analysis.summary['cost_at_risk']:,.2f}")
    for warning in parsed.warnings:
        print(f"  warning: {warning}")
    print("  Reports:")
    for label, path in paths.items():
        print(f"    {label:8} {path}")
    print()


def cmd_analyze(args: argparse.Namespace) -> int:
    analysis, parsed, paths = _analyze_file(
        args.bom,
        args.build_qty,
        args.project,
        args.out,
        args.format,
    )
    if not args.quiet:
        _print_summary(analysis, parsed, paths)
    threshold = args.fail_on
    if threshold != "none" and RISK_ORDER[analysis.overall_grade] >= RISK_ORDER[threshold]:
        print(
            f"bom-radar: risk gate failed: {analysis.overall_grade} >= {threshold}",
            file=sys.stderr,
        )
        return 2
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    old = load_bom(args.old)
    new = load_bom(args.new)
    diff = diff_boms(old.lines, new.lines, args.build_qty)
    markdown = render_diff_markdown(diff, Path(args.old).name, Path(args.new).name)
    print(markdown)
    if args.out:
        paths = write_diff(diff, args.out, Path(args.old).name, Path(args.new).name)
        print("Diff reports:")
        for label, path in paths.items():
            print(f"  {label:4} {path}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    out = Path(args.out)
    bom_path = write_demo_bom(out / "demo-bom.csv")
    analysis, parsed, paths = _analyze_file(
        str(bom_path),
        args.build_qty,
        "Nebula Sense Rev A",
        str(out / "report"),
        ["html", "md", "json", "csv"],
    )
    print(f"Demo BOM written to {bom_path}")
    _print_summary(analysis, parsed, paths)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    path = write_template(args.path)
    print(f"Template written to {path}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    parsed = load_bom(args.bom)
    print(f"OK: {len(parsed.lines)} lines, encoding {parsed.encoding}, delimiter {parsed.delimiter!r}")
    print("Columns:")
    for canonical, original in parsed.column_map.items():
        print(f"  {canonical:16} <- {original}")
    if parsed.warnings:
        print("Warnings:")
        for warning in parsed.warnings:
            print(f"  - {warning}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "analyze":
            return cmd_analyze(args)
        if args.command == "diff":
            return cmd_diff(args)
        if args.command == "demo":
            return cmd_demo(args)
        if args.command == "init":
            return cmd_init(args)
        if args.command == "validate":
            return cmd_validate(args)
    except (BomParseError, FileNotFoundError, ValueError) as error:
        print(f"bom-radar: {error}", file=sys.stderr)
        return 1
    parser.error("Unknown command")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

