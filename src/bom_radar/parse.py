from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from .model import BomLine


class BomParseError(ValueError):
    """Raised when a BOM cannot be understood."""


HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "designators": (
        "designator",
        "designators",
        "reference",
        "references",
        "refdes",
        "ref",
        "refs",
        "id",
    ),
    "qty": ("qty", "quantity", "count", "pcs", "amount"),
    "mpn": (
        "mpn",
        "part number",
        "partnumber",
        "manufacturer part number",
        "mfr part",
        "mfr part number",
        "manufacturer part",
        "part",
    ),
    "manufacturer": ("manufacturer", "mfr", "brand", "maker"),
    "description": (
        "description",
        "desc",
        "comment",
        "value",
        "component",
        "part description",
    ),
    "lcsc": (
        "lcsc",
        "lcsc part",
        "lcsc part number",
        "lcsc part no",
        "lcsc no",
        "jlcpcb part",
        "jlcpcb part number",
        "jlc part",
        "jlc part number",
        "supplier part",
        "supplier part number",
    ),
    "unit_price": (
        "unit price",
        "unitprice",
        "price",
        "price usd",
        "usd",
        "cost",
        "unit cost",
    ),
    "stock": ("stock", "inventory", "available", "available stock", "qty available"),
    "lifecycle": (
        "lifecycle",
        "life cycle",
        "status",
        "product status",
        "part status",
        "eol",
    ),
    "lead_time_weeks": (
        "lead time",
        "leadtime",
        "lead time weeks",
        "lead_time_weeks",
        "factory lead time",
        "lead",
    ),
    "alternates": (
        "alternates",
        "alternate",
        "alternate mpn",
        "substitutes",
        "substitute",
        "second source",
        "second source mpn",
    ),
    "criticality": ("criticality", "critical", "priority", "importance"),
    "notes": ("notes", "note", "remarks", "remark"),
}


CHINESE_ALIASES: dict[str, tuple[str, ...]] = {
    "designators": ("位号", "元件标号", "器件位号"),
    "qty": ("数量", "用量", "需求数量"),
    "mpn": ("型号", "料号", "物料型号", "制造商型号"),
    "manufacturer": ("制造商", "厂商", "品牌"),
    "description": ("描述", "规格", "名称"),
    "lcsc": ("立创料号", "立创编号", "商城料号"),
    "unit_price": ("单价", "价格"),
    "stock": ("库存", "现货"),
    "lifecycle": ("生命周期", "状态", "产品状态"),
    "lead_time_weeks": ("交期", "货期", "交货周期"),
    "alternates": ("替代料", "替代型号", "备选料号"),
    "criticality": ("关键性", "重要性", "优先级"),
    "notes": ("备注", "说明"),
}

for _canonical, _aliases in CHINESE_ALIASES.items():
    HEADER_ALIASES[_canonical] = HEADER_ALIASES[_canonical] + _aliases


HEADER_LOOKUP: dict[str, str] = {
    alias: canonical
    for canonical, aliases in HEADER_ALIASES.items()
    for alias in aliases
}


@dataclass
class ParsedBom:
    lines: list[BomLine] = field(default_factory=list)
    headers: list[str] = field(default_factory=list)
    column_map: dict[str, str] = field(default_factory=dict)
    encoding: str = "utf-8"
    delimiter: str = ","
    warnings: list[str] = field(default_factory=list)


def _normalize_header(value: str) -> str:
    value = value.replace("\ufeff", " ").strip().lower()
    value = re.sub(r"[_\-/]+", " ", value)
    value = re.sub(r"[^\w\u4e00-\u9fff ]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _detect_encoding(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            data.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    return "utf-8"


def _detect_delimiter(text: str) -> str:
    sample = "\n".join(text.splitlines()[:20])
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        counts = {delimiter: sample.count(delimiter) for delimiter in (",", ";", "\t")}
        return max(counts, key=counts.get)


def _find_header_row(rows: list[list[str]]) -> tuple[int, dict[str, int], list[str]]:
    best: tuple[int, int, dict[str, int], list[str]] | None = None
    for index, row in enumerate(rows[:30]):
        normalized = [_normalize_header(cell) for cell in row]
        mapping: dict[str, int] = {}
        for column_index, header in enumerate(normalized):
            canonical = HEADER_LOOKUP.get(header)
            if canonical and canonical not in mapping:
                mapping[canonical] = column_index
        score = len(mapping) + (3 if "qty" in mapping else 0) + (
            3 if "mpn" in mapping or "lcsc" in mapping else 0
        )
        if best is None or score > best[0]:
            best = (score, index, mapping, row)

    if best is None or best[0] < 3 or "qty" not in best[2]:
        raise BomParseError(
            "Could not find a BOM header row. Expected at least Quantity plus "
            "one of MPN / LCSC / Description."
        )

    return best[1], best[2], best[3]


def _clean(value: str | None) -> str:
    if value is None:
        return ""
    return str(value).strip()


def parse_number(value: str | None) -> float | None:
    """Parse human-formatted numbers such as ``1,234.50`` and ``€ 0.42``."""

    text = _clean(value)
    if not text or text.lower() in {"-", "—", "n/a", "na", "none", "unknown", "?"}:
        return None
    text = text.replace("$", "").replace("€", "").replace("£", "").replace("¥", "")
    text = text.replace("usd", "").replace("cny", "").replace("rmb", "")
    text = text.replace(" ", "").replace("+", "").replace(">", "").replace("<", "")
    text = text.replace("~", "")

    # European style: 1.234,56
    if "," in text and "." in text and text.rfind(",") > text.rfind("."):
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")

    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def parse_int(value: str | None) -> int | None:
    number = parse_number(value)
    if number is None:
        return None
    return int(number)


def parse_lead_time_weeks(value: str | None) -> float | None:
    text = _clean(value).lower()
    if not text or text in {"-", "—", "n/a", "na", "none", "unknown"}:
        return None
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*(day|days|week|weeks|wk|wks|month|months|mo|year|years|yr|yrs)",
        text,
    )
    if match:
        number = float(match.group(1))
        unit = match.group(2)
        if unit.startswith("day"):
            return round(number / 7, 1)
        if unit.startswith("month") or unit == "mo":
            return round(number * 4.345, 1)
        if unit.startswith("year") or unit.startswith("yr"):
            return round(number * 52, 1)
        return number
    return parse_number(text)


def normalize_lifecycle(value: str | None) -> str:
    text = _clean(value).lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "unknown"
    if any(term in text for term in ("last time buy", "ltb", "eol", "end of life", "obsolete", "discontinued")):
        return "eol"
    if any(term in text for term in ("nrnd", "not recommended", "not for new", "mature")):
        return "nrnd"
    if any(term in text for term in ("preview", "sampling", "engineering sample")):
        return "preview"
    if any(
        term in text
        for term in ("active", "in production", "production", "preferred", "available", "normal", "released")
    ):
        return "active"
    return "unknown"


def normalize_criticality(value: str | None) -> str:
    text = _clean(value).lower()
    if text in {"high", "critical", "key", "safety", "1", "p1"}:
        return "high"
    if text in {"medium", "med", "2", "p2"}:
        return "medium"
    if text in {"low", "3", "p3"}:
        return "low"
    return "normal"


def _split_designators(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;\s]+", value) if part.strip()]


def _split_alternates(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[;|,]+", value) if part.strip()]


def load_bom(path: str | Path) -> ParsedBom:
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"BOM file not found: {source}")

    data = source.read_bytes()
    encoding = _detect_encoding(data)
    text = data.decode(encoding)
    delimiter = _detect_delimiter(text)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    rows = [row for row in rows if any(_clean(cell) for cell in row)]
    if not rows:
        raise BomParseError("The BOM file is empty.")

    header_index, column_map, header_row = _find_header_row(rows)
    parsed = ParsedBom(
        headers=[_clean(cell) for cell in header_row],
        column_map={canonical: header_row[index] for canonical, index in column_map.items()},
        encoding=encoding,
        delimiter=delimiter,
    )

    required_columns = {"qty", "mpn", "lcsc", "description"}
    if not required_columns.intersection(column_map):
        raise BomParseError("No part identity column was found (MPN, LCSC, or Description).")
    if "designators" not in column_map:
        parsed.warnings.append("No designator column found; rows will be identified by part number.")
    if "stock" not in column_map:
        parsed.warnings.append("No stock column found; availability risk will be marked as unknown.")
    if "lifecycle" not in column_map:
        parsed.warnings.append("No lifecycle column found; lifecycle risk will be marked as unknown.")

    def value(row: list[str], key: str) -> str:
        index = column_map.get(key)
        if index is None or index >= len(row):
            return ""
        return _clean(row[index])

    for row_number, row in enumerate(rows[header_index + 1 :], start=header_index + 2):
        qty_text = value(row, "qty")
        designators = _split_designators(value(row, "designators"))
        qty = parse_int(qty_text)
        if qty is None and designators:
            qty = len(designators)
        if qty is None or qty <= 0:
            continue

        mpn = value(row, "mpn")
        lcsc = value(row, "lcsc")
        description = value(row, "description")
        if not (mpn or lcsc or description):
            continue

        raw = {
            parsed.headers[index]: _clean(row[index])
            for index in range(min(len(parsed.headers), len(row)))
        }
        parsed.lines.append(
            BomLine(
                row=row_number,
                designators=designators,
                qty=qty,
                mpn=mpn,
                manufacturer=value(row, "manufacturer"),
                description=description,
                lcsc=lcsc,
                unit_price=parse_number(value(row, "unit_price")),
                stock=parse_int(value(row, "stock")),
                lifecycle=normalize_lifecycle(value(row, "lifecycle")),
                lead_time_weeks=parse_lead_time_weeks(value(row, "lead_time_weeks")),
                alternates=_split_alternates(value(row, "alternates")),
                criticality=normalize_criticality(value(row, "criticality")),
                notes=value(row, "notes"),
                raw=raw,
            )
        )

    if not parsed.lines:
        raise BomParseError("No BOM lines with a positive quantity were found.")
    return parsed


def write_template(path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "Designator,Quantity,MPN,Manufacturer,Description,LCSC Part #,"
        "Unit Price,Stock,Lifecycle,Lead Time,Alternates,Criticality,Notes\n"
        '"R1 R2",2,RC0402FR-0710KL,Yageo,10k 1% 0402,C25804,0.001,120000,'
        "Active,4 weeks,RC0402FR-0710K,normal,Example row — replace me\n",
        encoding="utf-8",
    )
    return target

