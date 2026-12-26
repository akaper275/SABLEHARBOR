"""Deterministic OpenPyXL multi-tab XLSX workbook renderer and IPE_Query builder."""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord

try:
    from sable_harbor.exports.safety import spreadsheet_safe_value
except ImportError:  # pragma: no cover - fallback when src is not on sys.path
    _NUMERIC_TEXT_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")

    def spreadsheet_safe_value(value: Any) -> Any:
        if not isinstance(value, str) or not value:
            return value
        stripped = value.lstrip()
        if not stripped or value.startswith("'"):
            return value
        first = stripped[0]
        if first in "=@" or (first in "+-" and _NUMERIC_TEXT_RE.fullmatch(stripped) is None):
            return "'" + value
        return value


ACCOUNTING_FMT = '#,##0.00;(#,##0.00);"-"'
INTEGER_FMT = '#,##0;(#,##0);"-"'
PERCENT_FMT = "0.00%"
RATE_FMT = "0.0000"

FIXED_ZIP_DT = (2027, 12, 31, 0, 0, 0)
FIXED_ISO_DT = "2027-12-31T00:00:00Z"
FIXED_PY_DT = datetime(2027, 12, 31, 0, 0, 0, tzinfo=UTC)

_DECIMAL_STR_RE = re.compile(r"^\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*$")
_MODIFIED_RE = re.compile(rb"(<dcterms:modified\b[^>]*>)([^<]*)(</dcterms:modified>)")
_CREATED_RE = re.compile(rb"(<dcterms:created\b[^>]*>)([^<]*)(</dcterms:created>)")
_EMAIL_SABLEHARBOR_RE = re.compile(r"@sableharbor\.com\b", re.IGNORECASE)
_PHONE_555_RE = re.compile(r"\b555-(\d{4})\b")
_WORKSTATION_PATH_RE = re.compile(
    r"(?<![\w.\-])(?:/run)?/media/\w[\w.\-]*/"
    r"|(?<![\w.\-])/(?:home|Users)/\w[\w.\-]*/"
    r"|[A-Za-z]:\\{1,2}Users\\{1,2}(?:[^\\/\s]+\\{1,2})?"
)

_THIN_BORDER_COLOR = "CBD5E1"
_DARK_BORDER_COLOR = "334155"
_EXCEPTION_RED_HEX = "FCE8E6"
_EXCEPTION_AMBER_HEX = "FEF3C7"
_ZEBRA_HEX = "F8FAFC"
_TOTAL_BG_HEX = "EEF2F6"


def _hex6(color: str) -> str:
    cleaned = color.strip().lstrip("#").upper()
    if len(cleaned) == 6:
        return cleaned
    return "1E3A5F"


def _tint_hex(color: str, factor: float = 0.88) -> str:
    h = _hex6(color)
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    tr = round(r + (255 - r) * factor)
    tg = round(g + (255 - g) * factor)
    tb = round(b + (255 - b) * factor)
    return f"{tr:02X}{tg:02X}{tb:02X}"


class WorkbookTheme:
    """Consistent typography, fills, and borders derived from BrandSpec."""

    def __init__(self, brand: BrandSpec) -> None:
        primary = _hex6(brand.primary_hex)
        accent = _hex6(brand.accent_hex)
        paper = _hex6(brand.paper_hex)
        dark = _hex6(brand.dark_hex)
        soft = _tint_hex(primary, 0.90)

        self.primary_hex = primary
        self.accent_hex = accent

        self.title_font = Font(name="Noto Sans", size=13, bold=True, color="FFFFFF")
        self.subtitle_font = Font(name="Noto Sans", size=9, italic=True, color="E2E8F0")
        self.section_font = Font(name="Noto Sans", size=10, bold=True, color=dark)
        self.header_font = Font(name="Noto Sans", size=9, bold=True, color="FFFFFF")
        self.label_font = Font(name="Noto Sans", size=9, bold=True, color=dark)
        self.body_font = Font(name="Noto Sans", size=9, bold=False, color="0F172A")
        self.mono_font = Font(name="Adwaita Mono", size=8, bold=False, color="0F172A")
        self.total_font = Font(name="Noto Sans", size=9, bold=True, color=dark)
        self.banner_prov_font = Font(name="Noto Sans", size=10, bold=True, color="92400E")
        self.banner_err_font = Font(name="Noto Sans", size=10, bold=True, color="991B1B")

        self.title_fill = PatternFill("solid", fgColor=primary)
        self.accent_fill = PatternFill("solid", fgColor=accent)
        self.section_fill = PatternFill("solid", fgColor=soft)
        self.header_fill = PatternFill("solid", fgColor=primary)
        self.label_fill = PatternFill("solid", fgColor=paper)
        self.zebra_fill = PatternFill("solid", fgColor=_ZEBRA_HEX)
        self.total_fill = PatternFill("solid", fgColor=_TOTAL_BG_HEX)
        self.prov_fill = PatternFill("solid", fgColor=_EXCEPTION_AMBER_HEX)
        self.err_fill = PatternFill("solid", fgColor=_EXCEPTION_RED_HEX)

        thin = Side(border_style="thin", color=_THIN_BORDER_COLOR)
        med = Side(border_style="medium", color=_DARK_BORDER_COLOR)
        double = Side(border_style="double", color=_DARK_BORDER_COLOR)

        self.cell_border = Border(left=thin, right=thin, top=thin, bottom=thin)
        self.header_border = Border(left=thin, right=thin, top=med, bottom=med)
        self.total_border = Border(top=thin, bottom=double, left=thin, right=thin)

        self.align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
        self.align_right = Alignment(horizontal="right", vertical="center")
        self.align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)


def parse_decimal_number(value: Any, *, allow_int_string: bool = True) -> int | float | None:
    """Parse numeric values or string-encoded decimals via ``decimal.Decimal``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, dict):
        for k in ("amount", "value", "quantity", "total"):
            if k in value:
                return parse_decimal_number(value[k], allow_int_string=allow_int_string)
        return None
    if isinstance(value, str):
        s = value.strip()
        if not s or not _DECIMAL_STR_RE.fullmatch(s):
            return None
        if not allow_int_string and "." not in s:
            return None
        # Preserve leading-zero numeric codes (e.g., "0001") as text unless decimal "0.xx"
        digits_only = s.lstrip("+-")
        if (
            len(digits_only) > 1
            and digits_only.startswith("0")
            and not digits_only.startswith("0.")
        ):
            return None
        try:
            dec = Decimal(s)
        except InvalidOperation:
            return None
        if "." not in s and dec == dec.to_integral_value():
            return int(dec)
        return float(dec)
    return None


def _sanitize_cell_text(text: str) -> str:
    """Apply lightweight defense-in-depth public-safety text scrubbing."""
    out = _EMAIL_SABLEHARBOR_RE.sub("@sableharbor.invalid", text)
    out = _PHONE_555_RE.sub(r"000-\1", out)
    out = out.replace("555-", "000-")
    out = _WORKSTATION_PATH_RE.sub("<workspace>/", out)
    return out


def safe_cell_value(value: Any) -> Any:
    """Sanitize cell values for public-safety markers and Excel formula injection."""
    if not isinstance(value, str):
        return value
    return spreadsheet_safe_value(_sanitize_cell_text(value))


def safe_text(value: Any) -> str:
    """Convert arbitrary value to formula-safe, sanitized Excel string."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (dict, list)):
        text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    else:
        text = str(value)
    return str(safe_cell_value(text))


def write_cell(
    ws: Worksheet,
    row: int,
    col: int,
    value: Any,
    theme: WorkbookTheme,
    *,
    is_numeric: bool = False,
    num_format: str | None = None,
    font: Font | None = None,
    fill: PatternFill | None = None,
    border: Border | None = None,
    alignment: Alignment | None = None,
) -> Any:
    """Write a cell safely, preserving live Excel formulas and parsing numeric strings."""
    cell = ws.cell(row=row, column=col)
    if isinstance(value, str) and value.startswith("="):
        cell.value = value
        cell.font = font or theme.body_font
        if num_format:
            cell.number_format = num_format
        cell.alignment = alignment or theme.align_right
    elif is_numeric:
        parsed = parse_decimal_number(value, allow_int_string=True)
        if parsed is not None:
            cell.value = parsed
            cell.font = font or theme.body_font
            if num_format:
                cell.number_format = num_format
            elif isinstance(parsed, int):
                cell.number_format = INTEGER_FMT
            else:
                cell.number_format = ACCOUNTING_FMT
            cell.alignment = alignment or theme.align_right
        else:
            cell.value = safe_text(value)
            cell.font = font or theme.body_font
            cell.alignment = alignment or theme.align_left
    else:
        # Auto-convert unambiguous decimal strings (with '.') unless already text-intended
        parsed_dec = (
            parse_decimal_number(value, allow_int_string=False)
            if isinstance(value, (str, Decimal, float))
            else None
        )
        if parsed_dec is not None:
            cell.value = parsed_dec
            cell.font = font or theme.body_font
            cell.number_format = num_format or ACCOUNTING_FMT
            cell.alignment = alignment or theme.align_right
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            cell.value = value
            cell.font = font or theme.body_font
            cell.number_format = num_format or (
                INTEGER_FMT if isinstance(value, int) else ACCOUNTING_FMT
            )
            cell.alignment = alignment or theme.align_right
        else:
            cell.value = safe_text(value)
            cell.font = font or theme.body_font
            cell.alignment = alignment or theme.align_left

    if fill is not None:
        cell.fill = fill
    if border is not None:
        cell.border = border
    return cell


def apply_sheet_chrome(
    ws: Worksheet,
    title: str,
    subtitle: str,
    plan: RenderPlan,
    theme: WorkbookTheme,
    *,
    max_col: int = 6,
) -> int:
    """Render branded row-1 header and mandatory row-2 canon/PROVISIONAL banner.

    Returns the next available row index (row 3 or row 4).
    """
    end_col = max(2, max_col)
    ws.views.sheetView[0].showGridLines = True

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=end_col)
    c1 = ws.cell(row=1, column=1, value=safe_text(f"{title}  |  {subtitle}"))
    c1.font = theme.title_font
    c1.fill = theme.title_fill
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 26

    next_row = 2
    if plan.canon.state == "PROVISIONAL_LOCAL":
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=end_col)
        c2 = ws.cell(
            row=2,
            column=1,
            value=safe_text(
                "PROVISIONAL / LOCAL_EXERCISE_ONLY — NOT ENTERPRISE OPERATING EFFECTIVENESS"
            ),
        )
        c2.font = theme.banner_prov_font
        c2.fill = theme.prov_fill
        c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 22
        next_row = 3
    elif plan.canon.state != "OPERATING_RECORDED":
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=end_col)
        c2 = ws.cell(
            row=2,
            column=1,
            value=safe_text(plan.canon.watermark_text or plan.canon.state),
        )
        c2.font = theme.banner_err_font
        c2.fill = theme.err_fill
        c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 22
        next_row = 3

    return next_row


def write_section_header(
    ws: Worksheet,
    row: int,
    label: str,
    theme: WorkbookTheme,
    *,
    max_col: int = 6,
) -> int:
    """Write a shaded section divider bar and return ``row + 1``."""
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max(2, max_col))
    cell = ws.cell(row=row, column=1, value=safe_text(label))
    cell.font = theme.section_font
    cell.fill = theme.section_fill
    cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[row].height = 20
    return row + 1


def write_kv_block(
    ws: Worksheet,
    start_row: int,
    items: list[tuple[str, Any, bool]],
    theme: WorkbookTheme,
    *,
    value_col: int = 2,
) -> int:
    """Write a key-value metadata block. Each item is ``(label, value, is_numeric)``."""
    row = start_row
    for label, value, is_num in items:
        lc = ws.cell(row=row, column=1, value=safe_text(label))
        lc.font = theme.label_font
        lc.fill = theme.label_fill
        lc.border = theme.cell_border
        lc.alignment = theme.align_left

        write_cell(
            ws,
            row,
            value_col,
            value,
            theme,
            is_numeric=is_num,
            border=theme.cell_border,
        )
        ws.row_dimensions[row].height = 18
        row += 1
    return row


def write_table(
    ws: Worksheet,
    start_row: int,
    headers: list[str],
    rows: list[list[Any]],
    theme: WorkbookTheme,
    *,
    numeric_cols: set[int] | None = None,
    col_formats: dict[int, str] | None = None,
    highlight_rows: dict[int, PatternFill] | None = None,
    totals_row: list[Any] | None = None,
    freeze_header: bool = False,
) -> tuple[int, int, int]:
    """Write a styled table returning ``(header_row, first_data_row, next_row)``."""
    num_cols = numeric_cols or set()
    fmts = col_formats or {}
    hl = highlight_rows or {}

    header_row = start_row
    for c_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=c_idx, value=safe_text(h))
        cell.font = theme.header_font
        cell.fill = theme.header_fill
        cell.border = theme.header_border
        cell.alignment = theme.align_center
    ws.row_dimensions[header_row].height = 22

    first_data_row = header_row + 1
    cur_row = first_data_row
    for r_idx, row_vals in enumerate(rows):
        row_fill = hl.get(r_idx) or (theme.zebra_fill if r_idx % 2 == 1 else None)
        for c_idx in range(1, len(headers) + 1):
            val = row_vals[c_idx - 1] if c_idx - 1 < len(row_vals) else ""
            is_num = (c_idx - 1) in num_cols
            write_cell(
                ws,
                cur_row,
                c_idx,
                val,
                theme,
                is_numeric=is_num,
                num_format=fmts.get(c_idx - 1),
                fill=row_fill,
                border=theme.cell_border,
            )
        ws.row_dimensions[cur_row].height = 18
        cur_row += 1

    if totals_row is not None:
        for c_idx in range(1, len(headers) + 1):
            val = totals_row[c_idx - 1] if c_idx - 1 < len(totals_row) else ""
            is_num = (c_idx - 1) in num_cols
            write_cell(
                ws,
                cur_row,
                c_idx,
                val,
                theme,
                is_numeric=is_num,
                num_format=fmts.get(c_idx - 1),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        ws.row_dimensions[cur_row].height = 20
        cur_row += 1

    if freeze_header:
        ws.freeze_panes = f"A{first_data_row}"

    return header_row, first_data_row, cur_row


def autofit_sheet_columns(ws: Worksheet, *, min_width: int = 10, max_width: int = 48) -> None:
    """Deterministically size columns based on cell display length."""
    widths: dict[int, int] = {}
    for row in ws.iter_rows():
        for cell in row:
            if cell.coordinate in ws.merged_cells:
                continue
            val = cell.value
            if val is None:
                continue
            s = str(val)
            if s.startswith("="):
                length = 14
            else:
                lines = s.splitlines() or [s]
                length = max(len(line) for line in lines) + 3
            col_idx = cell.column
            if length > widths.get(col_idx, min_width):
                widths[col_idx] = min(max_width, max(min_width, length))
    for col_idx, width in sorted(widths.items()):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0


def build_ipe_query_sheet(
    wb: Workbook,
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: WorkbookTheme,
) -> Worksheet:
    """Create mandatory ``IPE_Query`` provenance tab on every XLSX workbook."""
    ws = wb.create_sheet(title="IPE_Query")
    row = apply_sheet_chrome(
        ws,
        "IPE QUERY & PROVENANCE REGISTER",
        f"{brand.display_name} | {record.system}",
        plan,
        theme,
        max_col=6,
    )

    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}

    actor = payload.get("actor") or detail.get("prepared_by") or record.system_owner
    if isinstance(actor, dict):
        actor_str = json.dumps(actor, sort_keys=True)
    else:
        actor_str = str(actor or record.system_owner)

    entity_val = (
        detail.get("entity_id")
        or detail.get("entity")
        or detail.get("company_code")
        or detail.get("owning_entity")
        or detail.get("legal_entity")
        or payload.get("company")
        or record.company
    )

    controls_str = (
        f"Primary: {plan.control.control_code} | "
        f"CCF: {', '.join(plan.control.ccf_controls) or 'NONE'} | "
        f"SOC 1: {', '.join(plan.control.soc1_criteria) or 'NONE'} | "
        f"SOC 2: {', '.join(plan.control.soc2_criteria) or 'NONE'}"
    )

    ext_params = {
        "system": record.system,
        "record": record.record,
        "version": record.version,
        "history_id": record.history_id,
        "branch": record.branch,
        "extension_id": record.extension_id,
        "origin": record.origin,
        "relationship": record.relationship,
        "source_path": record.source_path,
        "data_kind": payload.get("data_kind", "STRUCTURED_RECORD"),
        "schema": payload.get("schema", ""),
    }
    completeness_qual = (
        payload.get("qualification")
        or detail.get("scope")
        or detail.get("basis")
        or payload.get("epistemic_state")
        or "COMPLETE_FOR_DECLARED_SYSTEM_RECORD_SCOPE"
    )

    row = write_section_header(
        ws, row, "1. Information Produced by the Entity (IPE) Provenance", theme, max_col=6
    )
    kv_items: list[tuple[str, Any, bool]] = [
        ("Source System", record.system, False),
        ("Record ID", record.record, False),
        ("Version", record.version, True),
        ("History ID", record.history_id, False),
        ("Branch", record.branch, False),
        ("Extension ID", record.extension_id, False),
        ("Company", record.company, False),
        ("Entity", entity_val, False),
        ("Canon State", plan.canon.state, False),
        ("Event Timestamp (UTC)", record.event_at, False),
        ("Available Timestamp (UTC)", record.available_at, False),
        ("Imported Timestamp (UTC)", record.imported_at, False),
        ("Prepared By / Actor", actor_str, False),
        ("Control Codes (SH-CCF / SOC 1 / SOC 2)", controls_str, False),
        ("Source SHA-256", record.source_sha256, False),
        ("Delivered SHA-256", record.delivered_sha256, False),
        ("Extraction Query / Parameters", json.dumps(ext_params, sort_keys=True), False),
        ("Population Completeness Qualification", str(completeness_qual), False),
    ]
    row = write_kv_block(ws, row, kv_items, theme)

    # Flatten upstream_native_refs_available_at_event (or payload.source_sha256 map)
    ref_rows: list[list[Any]] = []
    upstream = payload.get("upstream_native_refs_available_at_event")
    if isinstance(upstream, dict):
        for ref_key in sorted(upstream):
            val = upstream[ref_key]
            items_list: list[tuple[str, Any]]
            if isinstance(val, list):
                items_list = [(f"{ref_key}[{i}]", elem) for i, elem in enumerate(val)]
            elif isinstance(val, dict) and "system" not in val and "sha256" not in val:
                items_list = [(f"{ref_key}.{sk}", sv) for sk, sv in sorted(val.items())]
            else:
                items_list = [(ref_key, val)]

            for label, item in items_list:
                if isinstance(item, dict):
                    ref_rows.append(
                        [
                            label,
                            item.get("system", ""),
                            item.get("record", ""),
                            item.get("version", ""),
                            item.get("event_at", ""),
                            item.get("sha256", ""),
                        ]
                    )
                else:
                    ref_rows.append([label, "", str(item or ""), "", "", ""])

    if isinstance(payload.get("source_sha256"), dict):
        for path_k, sha_v in sorted(payload["source_sha256"].items()):
            ref_rows.append(["source_sha256", path_k, "", "", "", sha_v])

    row += 1
    row = write_section_header(ws, row, "2. Upstream Native Refs", theme, max_col=6)
    headers = ["Ref Role", "Upstream System", "Record", "Version", "Event At (UTC)", "SHA-256"]
    if not ref_rows:
        ref_rows = [["(none)", "-", "-", 0, "-", "-"]]
    _, first_ref, next_row = write_table(ws, row, headers, ref_rows, theme, numeric_cols={3})
    last_ref = next_row - 1
    # Live formula summary of upstream references
    write_cell(
        ws,
        next_row,
        1,
        "Upstream Ref Count",
        theme,
        font=theme.total_font,
        fill=theme.total_fill,
        border=theme.total_border,
        alignment=theme.align_left,
    )
    write_cell(
        ws,
        next_row,
        2,
        f"=COUNTA(A{first_ref}:A{last_ref})",
        theme,
        num_format=INTEGER_FMT,
        font=theme.total_font,
        fill=theme.total_fill,
        border=theme.total_border,
    )

    autofit_sheet_columns(ws)
    return ws


def _normalize_core_xml(data: bytes) -> bytes:
    data = _MODIFIED_RE.sub(
        lambda m: m.group(1) + FIXED_ISO_DT.encode("ascii") + m.group(3),
        data,
    )
    data = _CREATED_RE.sub(
        lambda m: m.group(1) + FIXED_ISO_DT.encode("ascii") + m.group(3),
        data,
    )
    return data


def save_deterministic_xlsx(wb: Workbook, output_path: Path) -> None:
    """Serialize ``wb`` deterministically with sorted ZIP entries & pinned timestamps."""
    wb.properties.created = FIXED_PY_DT
    wb.properties.modified = FIXED_PY_DT
    wb.properties.creator = "Sable Harbor Evidence Compiler"
    wb.properties.lastModifiedBy = "Sable Harbor Evidence Compiler"

    raw_buf = io.BytesIO()
    wb.save(raw_buf)
    raw_buf.seek(0)

    out_buf = io.BytesIO()
    with (
        zipfile.ZipFile(raw_buf, "r") as zin,
        zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zout,
    ):
        infos = sorted(zin.infolist(), key=lambda info: info.filename)
        for info in infos:
            payload = zin.read(info.filename)
            if info.filename == "docProps/core.xml":
                payload = _normalize_core_xml(payload)
            elif info.filename == "docProps/app.xml":
                payload = payload.replace(
                    b"Microsoft Excel Compatible / ", b"Sable Harbor Spreadsheet / "
                ).replace(b"Microsoft Excel", b"Sable Harbor Spreadsheet")
            elif info.filename == "xl/theme/theme1.xml":
                payload = payload.replace(b'typeface="Microsoft ', b'typeface="Noto Sans ')
            new_info = zipfile.ZipInfo(filename=info.filename, date_time=FIXED_ZIP_DT)
            new_info.compress_type = zipfile.ZIP_DEFLATED
            new_info.create_system = 3  # Unix
            new_info.external_attr = (0o644 & 0xFFFF) << 16
            zout.writestr(new_info, payload)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.tmp.{os.getpid()}.",
        dir=str(output_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(out_buf.getvalue())
        os.replace(tmp_path, output_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def render_xlsx(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Render an authentic multi-tab styled XLSX workbook with live formulas & IPE_Query."""
    from tools.evidence_universe.renderers.xlsx_templates import build_xlsx_workbook

    wb = openpyxl.Workbook()
    theme = WorkbookTheme(brand)
    build_xlsx_workbook(wb, record, plan, brand, theme)
    if "IPE_Query" not in wb.sheetnames:
        build_ipe_query_sheet(wb, record, plan, brand, theme)
    save_deterministic_xlsx(wb, output_path)
