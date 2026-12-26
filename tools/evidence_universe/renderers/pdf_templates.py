"""Canon-faithful ReportLab story builders for all 19 SABLEHARBOR PDF template families."""

from __future__ import annotations

import email.policy
import hashlib
import json
import re
from email.parser import Parser
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, Paragraph, Spacer, Table, TableStyle

from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord

CONTENT_WIDTH = 524.0

_PHONE_555_RE = re.compile(r"\b555-(\d{4})\b")
_HOME_PATH_RE = re.compile(
    r"(?<![\w.\-])/(?:home|Users)/(?!(?:operator|runner|user|username|example|private)\b)"
    r"(\w[\w.\-]*)/"
)
_EXCLUDED_SUITE_RE = re.compile(
    r"\b(?:Microsoft(?:\s+Teams)?|Office\s+365|SharePoint|OneDrive|"
    r"Active\s+Directory|Entra\s+ID|Intune)\b",
    re.IGNORECASE,
)

_BOILERPLATE_TOP_KEYS = frozenset(
    {
        "actor",
        "actual_personal_data",
        "available_at",
        "company",
        "data_kind",
        "detail",
        "epistemic_state",
        "event_at",
        "fictional_company_history",
        "real_site_action",
        "record",
        "schema",
        "system",
        "upstream_native_refs_available_at_event",
    }
)


def sanitize_text(text: str) -> str:
    """Enforce public-safety boundaries on rendered document text."""
    out = text.replace("@sableharbor.com", "@sableharbor.invalid")
    out = _PHONE_555_RE.sub(r"000-\1", out)
    out = out.replace("555-", "000-")
    out = _HOME_PATH_RE.sub("<workspace>/", out)
    out = out.replace("SABLEHARBOR-" + "ORACLE", "SABLEHARBOR-ARCHIVE")
    out = out.replace("NAILEX benchmark", "NAILEX evidence package")
    out = _EXCLUDED_SUITE_RE.sub("[EXCLUDED-VENDOR-REF]", out)
    return out


def chunk_long_tokens(text: str, min_len: int = 24, chunk_size: int = 20) -> str:
    """Insert zero-width spaces into long unbroken tokens to prevent ReportLab LayoutError."""
    if len(text) < min_len:
        return text
    parts = re.split(r"(\s+)", text)
    rebuilt: list[str] = []
    for part in parts:
        if not part or part.isspace() or len(part) < min_len:
            rebuilt.append(part)
        else:
            rebuilt.append(
                "\u200b".join(
                    part[i : i + chunk_size] for i in range(0, len(part), chunk_size)
                )
            )
    return "".join(rebuilt)


def fmt_cell(value: Any, *, max_len: int = 2400) -> str:
    """Format any scalar or structured value into XML-escaped, token-chunked Paragraph markup."""
    if value is None:
        raw = "—"
    elif isinstance(value, bool):
        raw = "TRUE" if value else "FALSE"
    elif isinstance(value, list):
        if not value:
            raw = "—"
        elif all(isinstance(item, (str, int, float, bool)) for item in value):
            raw = ", ".join(str(item) for item in value)
        else:
            raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    elif isinstance(value, dict):
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
    else:
        raw = str(value)
    raw = sanitize_text(raw)
    if len(raw) > max_len:
        raw = raw[: max_len - 3] + "..."
    chunked = chunk_long_tokens(raw)
    escaped = escape(chunked)
    return escaped.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br/>")


def build_styles(brand: BrandSpec) -> dict[str, ParagraphStyle]:
    """Build deterministic ReportLab ParagraphStyles using NotoSans & AdwaitaMono."""
    primary = colors.HexColor(brand.primary_hex)
    accent = colors.HexColor(brand.accent_hex)
    ink = colors.HexColor("#0F172A")
    muted = colors.HexColor("#475569")

    return {
        "doc_kicker": ParagraphStyle(
            "DocKicker",
            fontName="NotoSans-Bold",
            fontSize=8.0,
            leading=10.0,
            textColor=accent,
            spaceAfter=2,
            splitLongWords=1,
        ),
        "doc_title": ParagraphStyle(
            "DocTitle",
            fontName="NotoSans-Bold",
            fontSize=14.0,
            leading=17.5,
            textColor=primary,
            spaceAfter=3,
            splitLongWords=1,
        ),
        "doc_subtitle": ParagraphStyle(
            "DocSubtitle",
            fontName="NotoSans",
            fontSize=8.5,
            leading=11.5,
            textColor=muted,
            spaceAfter=6,
            splitLongWords=1,
        ),
        "section": ParagraphStyle(
            "SectionHeading",
            fontName="NotoSans-Bold",
            fontSize=10.0,
            leading=13.0,
            textColor=primary,
            spaceBefore=7,
            spaceAfter=3,
            keepWithNext=True,
            splitLongWords=1,
        ),
        "body": ParagraphStyle(
            "Body",
            fontName="NotoSans",
            fontSize=8.5,
            leading=11.5,
            textColor=ink,
            spaceAfter=3,
            splitLongWords=1,
        ),
        "body_bold": ParagraphStyle(
            "BodyBold",
            fontName="NotoSans-Bold",
            fontSize=8.5,
            leading=11.5,
            textColor=ink,
            splitLongWords=1,
        ),
        "cell": ParagraphStyle(
            "Cell",
            fontName="NotoSans",
            fontSize=8.0,
            leading=10.5,
            textColor=ink,
            splitLongWords=1,
        ),
        "cell_bold": ParagraphStyle(
            "CellBold",
            fontName="NotoSans-Bold",
            fontSize=8.0,
            leading=10.5,
            textColor=ink,
            splitLongWords=1,
        ),
        "cell_muted": ParagraphStyle(
            "CellMuted",
            fontName="NotoSans-Bold",
            fontSize=7.8,
            leading=10.0,
            textColor=muted,
            splitLongWords=1,
        ),
        "th": ParagraphStyle(
            "TableHeader",
            fontName="NotoSans-Bold",
            fontSize=8.0,
            leading=10.0,
            textColor=colors.white,
            splitLongWords=1,
        ),
        "mono": ParagraphStyle(
            "Mono",
            fontName="AdwaitaMono",
            fontSize=7.8,
            leading=10.2,
            textColor=ink,
            splitLongWords=1,
        ),
        "mono_right": ParagraphStyle(
            "MonoRight",
            fontName="AdwaitaMono",
            fontSize=8.0,
            leading=10.2,
            textColor=ink,
            alignment=2,
            splitLongWords=1,
        ),
        "mono_right_bold": ParagraphStyle(
            "MonoRightBold",
            fontName="AdwaitaMono-Bold",
            fontSize=8.0,
            leading=10.2,
            textColor=ink,
            alignment=2,
            splitLongWords=1,
        ),
        "alert_title": ParagraphStyle(
            "AlertTitle",
            fontName="NotoSans-Bold",
            fontSize=9.0,
            leading=11.5,
            textColor=colors.HexColor("#7F1D1D"),
            splitLongWords=1,
        ),
        "alert_body": ParagraphStyle(
            "AlertBody",
            fontName="NotoSans",
            fontSize=8.0,
            leading=10.5,
            textColor=colors.HexColor("#1E293B"),
            splitLongWords=1,
        ),
    }


def _p(val: Any, style: ParagraphStyle, *, max_len: int = 2400) -> Paragraph:
    return Paragraph(fmt_cell(val, max_len=max_len), style)


def _kv_table(
    pairs: list[tuple[str, Any]],
    styles: dict[str, ParagraphStyle],
    brand: BrandSpec,
    *,
    two_up: bool = True,
) -> Table:
    """Render a clean 2-column or 4-column metadata grid that splits safely across pages."""
    border = colors.HexColor("#CBD5E1")
    tint = colors.HexColor(brand.paper_hex)
    if two_up:
        rows: list[list[Paragraph]] = []
        for idx in range(0, len(pairs), 2):
            k1, v1 = pairs[idx]
            if idx + 1 < len(pairs):
                k2, v2 = pairs[idx + 1]
            else:
                k2, v2 = "", ""
            rows.append(
                [
                    _p(k1, styles["cell_muted"]),
                    _p(v1, styles["cell"]),
                    _p(k2, styles["cell_muted"]),
                    _p(v2, styles["cell"]),
                ]
            )
        tbl = Table(rows, colWidths=[96, 166, 96, 166], splitByRow=1)
        cmds: list[Any] = [
            ("GRID", (0, 0), (-1, -1), 0.45, border),
            ("BACKGROUND", (0, 0), (0, -1), tint),
            ("BACKGROUND", (2, 0), (2, -1), tint),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]
        tbl.setStyle(TableStyle(cmds))
        return tbl

    rows_1 = [[_p(k, styles["cell_muted"]), _p(v, styles["cell"])] for k, v in pairs]
    tbl = Table(rows_1, colWidths=[148, 376], splitByRow=1)
    tbl.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.45, border),
                ("BACKGROUND", (0, 0), (0, -1), tint),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    return tbl


def _data_table(
    headers: list[str],
    rows: list[list[Any]],
    col_widths: list[float],
    styles: dict[str, ParagraphStyle],
    brand: BrandSpec,
    *,
    right_cols: set[int] | None = None,
    mono_cols: set[int] | None = None,
    highlight_rows: dict[int, colors.Color] | None = None,
    bold_last_row: bool = False,
) -> Table:
    """Render a multi-page data table with repeatRows=1 and safe cell wrapping."""
    right_cols = right_cols or set()
    mono_cols = mono_cols or set()
    highlight_rows = highlight_rows or {}

    header_cells = [_p(h, styles["th"]) for h in headers]
    table_rows: list[list[Paragraph]] = [header_cells]
    total_rows = len(rows)
    for r_idx, row in enumerate(rows):
        is_last_bold = bold_last_row and r_idx == total_rows - 1
        cell_row: list[Paragraph] = []
        for c_idx, val in enumerate(row):
            if isinstance(val, Paragraph):
                cell_row.append(val)
                continue
            if c_idx in right_cols:
                st = styles["mono_right_bold"] if is_last_bold else styles["mono_right"]
            elif c_idx in mono_cols:
                st = styles["mono"]
            else:
                st = styles["cell_bold"] if is_last_bold else styles["cell"]
            cell_row.append(_p(val, st))
        table_rows.append(cell_row)

    tbl = Table(table_rows, colWidths=col_widths, repeatRows=1, splitByRow=1)
    primary = colors.HexColor(brand.primary_hex)
    border = colors.HexColor("#CBD5E1")
    zebra = colors.HexColor("#F8FAFC")

    cmds: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), primary),
        ("GRID", (0, 0), (-1, -1), 0.45, border),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    for r_idx in range(len(rows)):
        tbl_row = r_idx + 1
        if r_idx in highlight_rows:
            cmds.append(("BACKGROUND", (0, tbl_row), (-1, tbl_row), highlight_rows[r_idx]))
        elif r_idx % 2 == 1:
            cmds.append(("BACKGROUND", (0, tbl_row), (-1, tbl_row), zebra))
    if bold_last_row and total_rows > 0:
        cmds.append(("BACKGROUND", (0, total_rows), (-1, total_rows), colors.HexColor("#EFF6FF")))
        cmds.append(("LINEABOVE", (0, total_rows), (-1, total_rows), 1.0, primary))
    tbl.setStyle(TableStyle(cmds))
    return tbl


def _callout_box(
    title: str,
    body_lines: list[str],
    styles: dict[str, ParagraphStyle],
    *,
    bg_hex: str = "#FEF2F2",
    border_hex: str = "#B91C1C",
    title_hex: str = "#7F1D1D",
) -> Table:
    title_style = ParagraphStyle(
        "CalloutTitle",
        parent=styles["alert_title"],
        textColor=colors.HexColor(title_hex),
    )
    parts: list[Any] = [_p(title, title_style)]
    for line in body_lines:
        if line:
            parts.append(_p(line, styles["alert_body"]))
    tbl = Table([[parts]], colWidths=[CONTENT_WIDTH], splitByRow=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(bg_hex)),
                ("BOX", (0, 0), (-1, -1), 1.0, colors.HexColor(border_hex)),
                ("LINEBEFORE", (0, 0), (0, -1), 3.5, colors.HexColor(border_hex)),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def _canon_banner(plan: RenderPlan, styles: dict[str, ParagraphStyle]) -> Table | None:
    wm = plan.canon.watermark_text
    if not wm:
        return None
    if plan.canon.state == "PROVISIONAL_LOCAL":
        bg, border, title_c = "#FFFBEB", "#B45309", "#78350F"
    elif plan.canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        bg, border, title_c = "#FEF2F2", "#B91C1C", "#7F1D1D"
    else:
        bg, border, title_c = "#FEF2F2", "#991B1B", "#7F1D1D"

    lines = [f"Canon State: {plan.canon.state}"]
    if plan.canon.vendor_design_target:
        lines.append(
            f"Selected Target (Non-Deployed / Uncontracted): {plan.canon.vendor_design_target}"
        )
    if plan.canon.reasons:
        lines.append(f"Classification Basis: {'; '.join(plan.canon.reasons[:6])}")
    return _callout_box(wm, lines, styles, bg_hex=bg, border_hex=border, title_hex=title_c)


def _header_block(
    kicker: str,
    title: str,
    subtitle: str,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    return [
        _p(kicker, styles["doc_kicker"]),
        _p(title, styles["doc_title"]),
        _p(subtitle, styles["doc_subtitle"]),
    ]


def _ctx(record: SourceRecord) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail")
    if isinstance(detail, dict):
        return payload, detail
    return payload, payload


def _pick(d1: dict[str, Any], d2: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in d1 and d1[key] is not None:
            return d1[key]
        if key in d2 and d2[key] is not None:
            return d2[key]
    return default


def _format_human_label(key: str) -> str:
    return key.replace("_", " ").strip().title()


def _remaining_attributes(
    payload: dict[str, Any],
    detail: dict[str, Any],
    consumed: set[str],
    styles: dict[str, ParagraphStyle],
    brand: BrandSpec,
    *,
    heading: str = "Additional Record Attributes",
) -> list[Flowable]:
    pairs: list[tuple[str, Any]] = []
    for k in sorted(detail.keys()):
        if k in consumed or k in _BOILERPLATE_TOP_KEYS:
            continue
        val = detail[k]
        if val is None or val == [] or val == {}:
            continue
        pairs.append((_format_human_label(k), val))
    if detail is not payload:
        for k in sorted(payload.keys()):
            if k in consumed or k in _BOILERPLATE_TOP_KEYS or k in detail:
                continue
            val = payload[k]
            if val is None or val == [] or val == {}:
                continue
            pairs.append((_format_human_label(k), val))
    if not pairs:
        return []
    return [
        _p(heading, styles["section"]),
        _kv_table(pairs[:28], styles, brand, two_up=False),
    ]


def _exceptions_section(
    payload: dict[str, Any],
    detail: dict[str, Any],
    styles: dict[str, ParagraphStyle],
    brand: BrandSpec,
) -> list[Flowable]:
    ex_list = detail.get("exceptions")
    if not isinstance(ex_list, list):
        ex_list = payload.get("exceptions")
    flows: list[Flowable] = []
    if isinstance(ex_list, list) and ex_list:
        flows.append(_p("Exceptions & Open Audit Observations", styles["section"]))
        rows: list[list[Any]] = []
        hl: dict[int, colors.Color] = {}
        for idx, item in enumerate(ex_list):
            hl[idx] = colors.HexColor("#FEF2F2")
            if isinstance(item, dict):
                rows.append(
                    [
                        item.get("type") or item.get("code") or item.get("issue") or "EXCEPTION",
                        item.get("status") or "OPEN",
                        item.get("description")
                        or item.get("detail")
                        or item.get("records")
                        or item,
                    ]
                )
            else:
                rows.append(["EXCEPTION", "OPEN", item])
        flows.append(
            _data_table(
                ["Exception Type", "Status", "Details / Linked Records"],
                rows,
                [150, 74, 300],
                styles,
                brand,
                highlight_rows=hl,
            )
        )
    return flows


def _provenance_section(
    record: SourceRecord,
    plan: RenderPlan,
    styles: dict[str, ParagraphStyle],
    brand: BrandSpec,
) -> list[Flowable]:
    ctrl = plan.control
    ccf_str = ", ".join(ctrl.ccf_controls) if ctrl.ccf_controls else ctrl.control_code
    soc1_str = ", ".join(ctrl.soc1_criteria) if ctrl.soc1_criteria else "—"
    soc2_str = ", ".join(ctrl.soc2_criteria) if ctrl.soc2_criteria else "—"
    payload = record.payload if isinstance(record.payload, dict) else {}
    upstream = payload.get("upstream_native_refs_available_at_event") or payload.get(
        "upstream_refs"
    )
    pairs: list[tuple[str, Any]] = [
        ("History / Branch", f"{record.history_id} ({record.branch})"),
        ("Extension ID", record.extension_id),
        ("System / Record", f"{record.system} / {record.record} (v{record.version})"),
        ("System Owner", record.system_owner),
        ("Event UTC", record.event_at),
        ("Available UTC", record.available_at),
        ("Imported UTC", record.imported_at),
        ("Origin / Rel.", f"{record.origin} / {record.relationship}"),
        ("SH-CCF Controls", ccf_str),
        ("SOC 1 / SOC 2", f"SOC1: {soc1_str} | SOC2: {soc2_str}"),
        ("Source SHA-256", record.source_sha256),
        ("Delivered SHA-256", record.delivered_sha256),
    ]
    if upstream:
        pairs.append(("Upstream Refs", upstream))
    return [
        Spacer(1, 6),
        _p("Archive Provenance & Control Traceability", styles["section"]),
        _kv_table(pairs, styles, brand, two_up=False),
    ]


# ---------------------------------------------------------------------------
# Template 1: pdf_policy_standard
# ---------------------------------------------------------------------------
def _build_policy_standard(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    title = _pick(detail, payload, "title", "policy_id", "standard", default=record.record)
    subtitle = (
        f"System: {record.system} | Control Domain: {plan.control.domain} | "
        f"Document: {record.record} v{record.version}"
    )
    flows = _header_block(
        f"CORPORATE GOVERNANCE STANDARD & POLICY • {brand.display_name.upper()}",
        str(title),
        subtitle,
        styles,
    )
    consumed = {
        "policy_id",
        "title",
        "effective",
        "revision",
        "owner",
        "approved_by",
        "status",
        "control_ids",
        "rules",
        "risk_tiers",
        "related_registers",
        "steps",
        "scope",
        "excludes",
        "exceptions",
    }
    doc_ctrl = [
        (
            "Document / Policy ID",
            _pick(detail, payload, "policy_id", "record_id", default=record.record),
        ),
        ("Status", _pick(detail, payload, "status", "epistemic_state", default="RECORDED")),
        (
            "Effective Date",
            _pick(detail, payload, "effective", "as_of", default=record.event_at[:10]),
        ),
        ("Revision / Version", _pick(detail, payload, "revision", default=f"v{record.version}")),
        (
            "Policy Owner",
            _pick(
                detail,
                payload,
                "owner",
                "actor_person_id",
                "actor",
                default=record.system_owner,
            ),
        ),
        ("Approved By", _pick(detail, payload, "approved_by", "issuer", default="—")),
        (
            "Control Mapping",
            _pick(detail, payload, "control_ids", default=plan.control.control_code),
        ),
        ("Related Registers", _pick(detail, payload, "related_registers", default="—")),
    ]
    flows.append(_p("Document Control Block", styles["section"]))
    flows.append(_kv_table(doc_ctrl, styles, brand))

    scope = _pick(detail, payload, "scope")
    excludes = _pick(detail, payload, "excludes")
    if scope or excludes:
        flows.append(_p("Scope & Exclusions", styles["section"]))
        if scope:
            scope_str = ", ".join(str(x) for x in scope) if isinstance(scope, list) else scope
            flows.append(_p(f"Scope: {scope_str}", styles["body"]))
        if excludes:
            excl_str = (
                ", ".join(str(x) for x in excludes) if isinstance(excludes, list) else excludes
            )
            flows.append(_p(f"Exclusions: {excl_str}", styles["body"]))

    rules = _pick(detail, payload, "rules", "steps", "procedures", "risk_tiers")
    if isinstance(rules, list) and rules:
        flows.append(_p("Policy Statements & Requirements", styles["section"]))
        rows = []
        for idx, item in enumerate(rules, start=1):
            if isinstance(item, dict):
                clause = (
                    item.get("title")
                    or item.get("category")
                    or item.get("rule")
                    or item.get("step")
                    or "Requirement"
                )
                stmt = (
                    item.get("statement")
                    or item.get("description")
                    or item.get("requirement")
                    or item
                )
                rows.append([item.get("id") or item.get("tier") or f"R-{idx:02d}", clause, stmt])
            else:
                rows.append([f"R-{idx:02d}", "Policy Clause", item])
        flows.append(
            _data_table(
                ["Ref", "Clause / Tier", "Requirement Statement"],
                rows,
                [62, 132, 330],
                styles,
                brand,
            )
        )
    elif isinstance(rules, dict) and rules:
        flows.append(_p("Policy Rules & Tiers", styles["section"]))
        flows.append(
            _kv_table(
                [(k, v) for k, v in sorted(rules.items())],
                styles,
                brand,
                two_up=False,
            )
        )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 2: pdf_governance_memo
# ---------------------------------------------------------------------------
def _build_governance_memo(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    subj = _pick(
        detail,
        payload,
        "body",
        "subject",
        "title",
        "description",
        default=f"Governance & Risk Review — {record.record}",
    )
    flows = _header_block(
        f"EXECUTIVE GOVERNANCE MEMORANDUM • {brand.display_name.upper()}",
        str(subj)[:110],
        f"Reference: {record.record} v{record.version} | System: {record.system}",
        styles,
    )
    consumed = {
        "minutes_id",
        "checklist_id",
        "body",
        "subject",
        "meeting_date",
        "attendees",
        "recorded_by",
        "recorded_by_capacity",
        "draft_status",
        "status",
        "prepared_by",
        "approved_by",
        "reviewed_by",
        "steps",
        "items_relevant_to_aru_reporting",
        "exceptions",
    }
    memo_meta = [
        ("TO", _pick(detail, payload, "recipient", "reporting_entity", default=brand.display_name)),
        (
            "FROM",
            _pick(
                detail,
                payload,
                "recorded_by",
                "prepared_by",
                "actor",
                default=record.system_owner,
            ),
        ),
        (
            "DATE",
            _pick(detail, payload, "meeting_date", "period_end", default=record.event_at[:10]),
        ),
        ("STATUS", _pick(detail, payload, "draft_status", "status", default="RECORDED")),
        (
            "CAPACITY / ROLE",
            _pick(
                detail,
                payload,
                "recorded_by_capacity",
                "framework",
                default="Governance & Risk",
            ),
        ),
        (
            "ATTENDEES",
            _pick(detail, payload, "attendees", "consolidated_subsidiaries", default="—"),
        ),
        ("APPROVED / REVIEWED", _pick(detail, payload, "approved_by", "reviewed_by", default="—")),
        (
            "MEMO / DOC ID",
            _pick(detail, payload, "minutes_id", "checklist_id", "memo_id", default=record.record),
        ),
    ]
    flows.append(_p("Memorandum Header", styles["section"]))
    flows.append(_kv_table(memo_meta, styles, brand))

    items = _pick(
        detail, payload, "items_relevant_to_aru_reporting", "steps", "findings", "resolutions"
    )
    if isinstance(items, list) and items:
        flows.append(_p("Governance Findings, Checklist Steps & Resolutions", styles["section"]))
        rows = []
        for idx, it in enumerate(items, start=1):
            if isinstance(it, dict):
                rows.append(
                    [
                        it.get("step") or it.get("id") or f"{idx}",
                        it.get("status") or it.get("result") or it.get("conclusion") or "RECORDED",
                        it.get("summary") or it.get("description") or it.get("item") or it,
                    ]
                )
            else:
                rows.append([f"{idx}", "RECORDED", it])
        flows.append(
            _data_table(
                ["Item", "Disposition", "Summary / Resolution"],
                rows,
                [56, 108, 360],
                styles,
                brand,
            )
        )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 3: pdf_journal_voucher
# ---------------------------------------------------------------------------
def _build_journal_voucher(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    entry_id = str(detail.get("entry_id") or record.record)
    entity_name = str(detail.get("entity_legal_name") or brand.display_name)
    desc = str(detail.get("description") or "General Ledger Journal Entry")
    balanced = detail.get("balanced")
    prep = detail.get("prepared_by")
    appr = detail.get("approved_by")
    self_reviewed = bool(prep and appr and str(prep) == str(appr))

    subtitle = (
        f"Period: {detail.get('accounting_period', '—')} | "
        f"Posting Date: {detail.get('posting_date', '—')} | "
        f"Type: {detail.get('entry_type', '—')}"
    )
    flows = _header_block(
        f"GENERAL LEDGER JOURNAL VOUCHER • {entity_name.upper()}",
        f"{entry_id} — {desc}",
        subtitle,
        styles,
    )
    if balanced is False or self_reviewed:
        warn_lines = []
        if balanced is False:
            warn_lines.append(
                f"IMBALANCED ENTRY: Total Debit ({detail.get('total_debit')}) != "
                f"Total Credit ({detail.get('total_credit')})."
            )
        if self_reviewed:
            warn_lines.append(
                f"SEGREGATION OF DUTIES EXCEPTION: Prepared By ({prep}) equals "
                f"Approved By ({appr}) [PREPARER_REVIEWED_OWN_RECORD]."
            )
        flows.append(_callout_box("JOURNAL CONTROL EXCEPTION DETECTED", warn_lines, styles))
        flows.append(Spacer(1, 5))

    consumed = {
        "entry_id",
        "entity_id",
        "entity_legal_name",
        "accounting_period",
        "posting_date",
        "close_deadline",
        "entry_type",
        "currency",
        "description",
        "source_system",
        "balanced",
        "total_debit",
        "total_credit",
        "prepared_by",
        "approved_by",
        "control_ids",
        "lines",
        "exceptions",
    }
    bal_label = "BALANCED" if balanced is True else ("UNBALANCED" if balanced is False else "—")
    post_deadline = f"{detail.get('posting_date', '—')} / {detail.get('close_deadline', '—')}"
    type_curr = f"{detail.get('entry_type', '—')} / {detail.get('currency', 'USD')}"
    meta = [
        ("Voucher / Entry ID", entry_id),
        ("Entity", f"{entity_name} ({detail.get('entity_id', '—')})"),
        ("Accounting Period", detail.get("accounting_period")),
        ("Posting / Deadline", post_deadline),
        ("Entry Type / Currency", type_curr),
        ("Source System", detail.get("source_system")),
        ("Prepared By", prep),
        ("Approved By", f"{appr}{' [SELF-REVIEWED]' if self_reviewed else ''}"),
        ("Balanced Status", bal_label),
        ("Control IDs", detail.get("control_ids", plan.control.control_code)),
    ]
    flows.append(_p("Voucher Header & Authorization", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))

    lines = detail.get("lines")
    if isinstance(lines, list) and lines:
        flows.append(_p("Journal Entry Lines", styles["section"]))
        rows: list[list[Any]] = []
        for ln in lines:
            if not isinstance(ln, dict):
                continue
            rows.append(
                [
                    ln.get("line", ""),
                    ln.get("account", ""),
                    ln.get("account_name", ""),
                    ln.get("cost_center") or "—",
                    ln.get("segment") or "—",
                    ln.get("memo") or "—",
                    ln.get("debit", "0.00"),
                    ln.get("credit", "0.00"),
                ]
            )
        rows.append(
            [
                "",
                "TOTAL",
                f"Currency: {detail.get('currency', 'USD')}",
                "",
                "",
                "BALANCED" if balanced is True else "CHECK VARIANCE",
                detail.get("total_debit", "0.00"),
                detail.get("total_credit", "0.00"),
            ]
        )
        flows.append(
            _data_table(
                ["#", "Acct", "Account Name", "Cost Ctr", "Segment", "Memo", "Debit", "Credit"],
                rows,
                [24, 42, 128, 66, 56, 80, 64, 64],
                styles,
                brand,
                right_cols={6, 7},
                mono_cols={0, 1},
                bold_last_row=True,
            )
        )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 4: pdf_invoice_statement
# ---------------------------------------------------------------------------
def _build_invoice_statement(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    doc_id = _pick(
        detail,
        payload,
        "invoice_id",
        "statement_id",
        "renewal_id",
        "filing_id",
        "receipt_id",
        "expense_id",
        default=record.record,
    )
    title_tail = _pick(
        detail,
        payload,
        "vendor_invoice_number",
        "form",
        "carrier",
        "description",
        default=record.system,
    )
    ent = _pick(detail, payload, "entity_id", default=brand.display_name)
    svc_per = _pick(detail, payload, "service_period", "plan_year", default=record.event_at[:7])
    flows = _header_block(
        f"INVOICE / COMMERCIAL STATEMENT • {brand.display_name.upper()}",
        f"{doc_id} — {title_tail}",
        f"Entity: {ent} | Service Period: {svc_per}",
        styles,
    )
    consumed = {
        "invoice_id",
        "vendor_invoice_number",
        "vendor_id",
        "entity_id",
        "service_period",
        "terms",
        "match",
        "currency",
        "coding",
        "total",
        "subtotal",
        "tax",
        "lines",
        "coverages",
        "status",
        "exceptions",
    }
    ext_ref = _pick(
        detail, payload, "vendor_invoice_number", "carrier_vendor_id", "vendor_id", default="—"
    )
    terms_match = (
        f"{_pick(detail, payload, 'terms', default='—')} / "
        f"{_pick(detail, payload, 'match', default='—')}"
    )
    curr_total = (
        f"{_pick(detail, payload, 'currency', default='USD')} "
        f"{_pick(detail, payload, 'total', default='—')}"
    )
    meta = [
        ("Invoice / Statement ID", doc_id),
        ("Vendor / External Ref", ext_ref),
        (
            "Vendor / Counterparty",
            _pick(detail, payload, "vendor_id", "carrier", "broker", default="—"),
        ),
        (
            "Entity / Plan",
            _pick(detail, payload, "entity_id", "plan_id", default=brand.display_name),
        ),
        ("Payment Terms / Match", terms_match),
        ("GL Coding", _pick(detail, payload, "coding", default="—")),
        ("Currency / Total", curr_total),
        ("Status", _pick(detail, payload, "status", default="RECORDED")),
    ]
    flows.append(_p("Billing & Payment Summary", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))

    lines = _pick(detail, payload, "lines", "items", "charges")
    if isinstance(lines, list) and lines:
        flows.append(_p("Itemized Line Items", styles["section"]))
        rows: list[list[Any]] = []
        for idx, ln in enumerate(lines, start=1):
            if isinstance(ln, dict):
                qty = ln.get("quantity", "—")
                unit = ln.get("unit", "")
                desc = ln.get("description") or ln.get("item") or ln.get("category") or "Line Item"
                rows.append(
                    [
                        f"{idx}",
                        desc,
                        f"{qty} {unit}".strip(),
                        ln.get("unit_price") or ln.get("rate") or "—",
                        ln.get("amount") or ln.get("total") or "—",
                    ]
                )
            else:
                rows.append([f"{idx}", ln, "—", "—", "—"])
        rows.append(
            [
                "",
                "STATEMENT TOTAL",
                "",
                _pick(detail, payload, "currency", default="USD"),
                _pick(detail, payload, "total", default="—"),
            ]
        )
        flows.append(
            _data_table(
                ["#", "Description", "Quantity / Unit", "Unit Rate", "Amount"],
                rows,
                [26, 238, 96, 82, 82],
                styles,
                brand,
                right_cols={3, 4},
                mono_cols={0},
                bold_last_row=True,
            )
        )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 5: pdf_rail_waybill
# ---------------------------------------------------------------------------
def _build_rail_waybill(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    is_fra = record.system.startswith("ehs-history.fra_")
    doc_id = _pick(detail, payload, "report_id", "determination_id", default=record.record)
    railroad = _pick(detail, payload, "railroad", "issuing_railroad_entity", default="BST")
    flows = _header_block(
        f"RAILWAY OPERATIONS & REGULATORY DISPATCH • {brand.display_name.upper()}",
        f"{'FRA REGULATORY FILING' if is_fra else 'RAIL FREIGHT WAYBILL'} — {doc_id}",
        f"Railroad: {railroad} | System: {record.system}",
        styles,
    )
    if is_fra:
        consumed = {
            "report_id",
            "determination_id",
            "railroad",
            "form",
            "period",
            "due",
            "filed_on",
            "none_to_report",
            "criteria",
            "reportable",
            "event_type",
            "exceptions",
        }
        due_filed = (
            f"{_pick(detail, payload, 'due', default='—')} / "
            f"{_pick(detail, payload, 'filed_on', default='—')}"
        )
        rep_none = (
            f"Reportable: {_pick(detail, payload, 'reportable', default='—')} | "
            f"None: {_pick(detail, payload, 'none_to_report', default='—')}"
        )
        meta = [
            ("Report / Determination", doc_id),
            ("Railroad Entity", _pick(detail, payload, "railroad", default="BST")),
            ("FRA Form", _pick(detail, payload, "form", default="—")),
            (
                "Reporting Period",
                _pick(detail, payload, "period", "monthly_report_period", default="—"),
            ),
            ("Due Date / Filed On", due_filed),
            ("Reportable / None", rep_none),
            ("Regulatory Criteria", _pick(detail, payload, "criteria", default="—")),
            ("Event Type", _pick(detail, payload, "event_type", default="—")),
        ]
        flows.append(_p("FRA Regulatory Summary", styles["section"]))
        flows.append(_kv_table(meta, styles, brand))
        flows.extend(_exceptions_section(payload, detail, styles, brand))
        flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
        return flows

    car = detail.get("car") if isinstance(detail.get("car"), dict) else {}
    switch = (
        detail.get("interchange_switch")
        if isinstance(detail.get("interchange_switch"), dict)
        else {}
    )
    coa = (
        detail.get("shipper_certificate_of_analysis")
        if isinstance(detail.get("shipper_certificate_of_analysis"), dict)
        else {}
    )
    orig_shipper = detail.get("origin_shipper")
    if isinstance(orig_shipper, dict):
        orig_shipper_str: Any = (
            f"{orig_shipper.get('state', '—')} — {orig_shipper.get('basis', '—')}"
        )
    else:
        orig_shipper_str = orig_shipper
    consumed = {
        "waybill_id",
        "car",
        "car_seals",
        "commodity",
        "consignee_entity",
        "destination",
        "hazmat",
        "interchange_switch",
        "interline_waybill_ref",
        "issuing_railroad_entity",
        "origin_certified_net_weight_lb",
        "origin_certified_net_weight_short_tons",
        "origin_shipper",
        "rate_id",
        "received_in_interchange_from",
        "shipper_certificate_of_analysis",
        "exceptions",
    }
    car_label = f"{car.get('reporting_mark', '')} {car.get('number', '')}".strip() or "—"
    wt_lb = detail.get("origin_certified_net_weight_lb", "—")
    wt_st = detail.get("origin_certified_net_weight_short_tons", "—")
    meta = [
        (
            "Waybill / Interline Ref",
            f"{record.record} (Interline #{detail.get('interline_waybill_ref', '—')})",
        ),
        ("Issuing Railroad", detail.get("issuing_railroad_entity", "BST")),
        ("Interchange From", detail.get("received_in_interchange_from", "—")),
        (
            "Consignee / Destination",
            f"{detail.get('consignee_entity', '—')} -> {detail.get('destination', '—')}",
        ),
        ("Origin Shipper Status", orig_shipper_str),
        ("Commodity / Rate ID", f"{detail.get('commodity', '—')} / {detail.get('rate_id', '—')}"),
        ("Rail Car / Type", f"{car_label} ({car.get('car_type', '—')})"),
        ("Car Seals", detail.get("car_seals", "—")),
        ("Certified Net Weight", f"{wt_lb} lb ({wt_st} short tons)"),
        ("Hazmat / ERG", detail.get("hazmat") or "NON-HAZMAT"),
    ]
    flows.append(_p("Waybill Routing, Equipment & Weight Box", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    if switch or coa:
        flows.append(_p("Interchange Switch & Certificate of Analysis", styles["section"]))
        sw_track = f"{switch.get('from_track', '—')} -> {switch.get('to_track', '—')}"
        sw_time = (
            f"{switch.get('performed_by_carrier', '—')} @ {switch.get('performed_at', '—')}"
        )
        coa_val = f"{coa.get('analyte', '—')}: {coa.get('value', coa.get('result', '—'))}"
        flows.append(
            _kv_table(
                [
                    ("Switch From -> To", sw_track),
                    ("Switch Carrier / Time", sw_time),
                    ("COA Certificate #", coa.get("certificate_no", "—")),
                    ("COA Analyte / Value", coa_val),
                ],
                styles,
                brand,
            )
        )
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 6: pdf_bol_scale_pod
# ---------------------------------------------------------------------------
def _build_bol_scale_pod(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    doc_id = _pick(
        detail,
        payload,
        "bol_id",
        "scale_ticket_id",
        "pod_id",
        "tag_control_id",
        "adjustment_id",
        default=record.record,
    )
    doc_type = str(
        _pick(detail, payload, "bol_type", default=record.system.replace(".", " ").upper())
    )
    comm = _pick(
        detail, payload, "commodity", "source", "physical_inventory_id", default=record.record
    )
    flows = _header_block(
        f"FREIGHT CUSTODY, SCALE & INVENTORY CONTROL • {brand.display_name.upper()}",
        f"{doc_id} — {doc_type}",
        f"Commodity / Source: {comm}",
        styles,
    )
    carrier = detail.get("carrier") if isinstance(detail.get("carrier"), dict) else {}
    consumed = {
        "bol_id",
        "bol_type",
        "carrier",
        "commodity",
        "consignee",
        "description",
        "destination_site_id",
        "origin_site_id",
        "gross_lb",
        "tare_lb",
        "net_lb",
        "hazmat",
        "load_no",
        "scale_ticket_id",
        "seals_applied",
        "shipper",
        "shipper_certification_signed_by",
        "source_car",
        "car",
        "lines",
        "issue",
        "exceptions",
    }
    carrier_str = (
        f"{carrier.get('carrier_id', '—')} | Driver: {carrier.get('driver_badge', '—')} | "
        f"Tractor/Trailer: {carrier.get('tractor', '—')} / {carrier.get('trailer', '—')}"
        if carrier
        else "—"
    )
    scale_load = (
        f"{_pick(detail, payload, 'scale_ticket_id', default='—')} / "
        f"Load {_pick(detail, payload, 'load_no', default='—')}"
    )
    ship_cons = (
        f"{_pick(detail, payload, 'shipper', default='—')} -> "
        f"{_pick(detail, payload, 'consignee', default='—')}"
    )
    orig_dest = (
        f"{_pick(detail, payload, 'origin_site_id', 'site_id', default='—')} -> "
        f"{_pick(detail, payload, 'destination_site_id', default='—')}"
    )
    car_seals = (
        f"{_pick(detail, payload, 'source_car', 'car', default='—')} | "
        f"Seals: {_pick(detail, payload, 'seals_applied', default='—')}"
    )
    weights = (
        f"Gross: {detail.get('gross_lb', '—')} | "
        f"Tare: {detail.get('tare_lb', '—')} | Net: {detail.get('net_lb', '—')}"
    )
    signed = detail.get("shipper_certification_signed_by", detail.get("prepared_by", "—"))
    meta = [
        ("Document / Custody ID", doc_id),
        ("Scale Ticket / Load #", scale_load),
        ("Shipper / Consignee", ship_cons),
        ("Origin -> Destination", orig_dest),
        ("Carrier & Equipment", carrier_str),
        ("Rail Car / Seals", car_seals),
        ("Gross / Tare / Net (lb)", weights),
        ("Hazmat / Signed By", f"{detail.get('hazmat') or 'NONE'} | Signed: {signed}"),
    ]
    flows.append(_p("Bill of Lading / Scale Custody Details", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))

    rows_data = _pick(detail, payload, "lines", "issue")
    if isinstance(rows_data, list) and rows_data:
        flows.append(_p("Line Items / Tag Series", styles["section"]))
        cols = sorted({k for item in rows_data if isinstance(item, dict) for k in item.keys()})
        if cols:
            cols = cols[:6]
            w = CONTENT_WIDTH / len(cols)
            tbl_rows = [
                [item.get(c, "—") if isinstance(item, dict) else item for c in cols]
                for item in rows_data
            ]
            flows.append(
                _data_table(
                    [_format_human_label(c) for c in cols],
                    tbl_rows,
                    [w] * len(cols),
                    styles,
                    brand,
                )
            )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 7: pdf_permit_ehs_certificate
# ---------------------------------------------------------------------------
def _build_permit_ehs_certificate(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    doc_id = _pick(
        detail,
        payload,
        "report_id",
        "permit_id",
        "grievance_id",
        "log_id",
        "inspection_id",
        "certificate_id",
        default=record.record,
    )
    proj = _pick(detail, payload, "project_id", "site_id", default="—")
    as_of = _pick(detail, payload, "as_of", "filed_on", default=record.event_at[:10])
    flows = _header_block(
        f"REGULATORY PERMIT, EHS & CULTURAL CERTIFICATE • {brand.display_name.upper()}",
        f"{doc_id} — {record.system.split('.', 1)[-1].replace('_', ' ').title()}",
        f"Project / Site: {proj} | As Of: {as_of}",
        styles,
    )

    serialized = json.dumps(payload, ensure_ascii=False).lower()
    if "304" in serialized or "nhpa" in serialized or "confidentiality" in serialized:
        flows.append(
            _callout_box(
                "NHPA SECTION 304 RESTRICTED LOCATION NOTICE",
                [
                    "Specific archaeological site coordinates, locators, and sensitive cultural "
                    "inventory maps are restricted under National Historic Preservation Act "
                    "Section 304 (54 U.S.C. § 307103) and are intentionally redacted/withheld "
                    "from public distribution.",
                ],
                styles,
                bg_hex="#FFFBEB",
                border_hex="#B45309",
                title_hex="#78350F",
            )
        )
        flows.append(Spacer(1, 5))

    consumed = {
        "entries",
        "newly_recorded",
        "historic_age_resources",
        "samples",
        "exceptions",
        "report_id",
        "permit_id",
        "grievance_id",
        "log_id",
        "inspection_id",
        "certificate_id",
        "project_id",
        "site_id",
        "vendor_id",
        "assigned_to",
        "as_of",
        "filed_on",
        "survey_class",
        "standard",
        "topic",
        "recommendation",
        "finding",
        "summary",
        "status",
        "integrity",
    }
    meta = [
        ("Certificate / Register ID", doc_id),
        ("Project / Site ID", proj),
        (
            "Survey / Inspection Class",
            _pick(detail, payload, "survey_class", "standard", "topic", default="—"),
        ),
        ("Status / Compliance", _pick(detail, payload, "status", "integrity", default="RECORDED")),
        (
            "Vendor / Inspector",
            _pick(
                detail, payload, "vendor_id", "assigned_to", "actor", default=record.system_owner
            ),
        ),
        (
            "Recommendation / Finding",
            _pick(detail, payload, "recommendation", "finding", "summary", default="—"),
        ),
    ]
    flows.append(_p("Regulatory & Technical Determination", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))

    entries = _pick(
        detail, payload, "entries", "newly_recorded", "historic_age_resources", "samples"
    )
    if isinstance(entries, list) and entries:
        flows.append(_p("Permit / Cultural / Inspection Schedule", styles["section"]))
        cols = sorted({k for item in entries if isinstance(item, dict) for k in item.keys()})[:5]
        if cols:
            w = CONTENT_WIDTH / len(cols)
            tbl_rows = [
                [item.get(c, "—") if isinstance(item, dict) else item for c in cols]
                for item in entries
            ]
            flows.append(
                _data_table(
                    [_format_human_label(c) for c in cols],
                    tbl_rows,
                    [w] * len(cols),
                    styles,
                    brand,
                )
            )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 8: pdf_vendor_onboarding_w9
# ---------------------------------------------------------------------------
def _build_vendor_onboarding_w9(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    req_id = _pick(
        detail,
        payload,
        "change_id",
        "request_id",
        "review_id",
        "submission_id",
        default=record.record,
    )
    legal_name = _pick(
        detail,
        payload,
        "legal_name",
        "account_holder_name",
        "vendor_id",
        "customer_id",
        default=record.record,
    )
    res_status = _pick(detail, payload, "status", "result", default="RECORDED")
    flows = _header_block(
        f"COUNTERPARTY ONBOARDING, W-9 & BANK VERIFICATION • {brand.display_name.upper()}",
        f"{req_id} — {legal_name}",
        f"System: {record.system} | Result / Status: {res_status}",
        styles,
    )
    consumed = {
        "change_id",
        "request_id",
        "review_id",
        "submission_id",
        "legal_name",
        "account_holder_name",
        "vendor_id",
        "customer_id",
        "proposed_customer_id",
        "billing_entity",
        "entity_form",
        "formation_state",
        "status",
        "result",
        "bank_name",
        "institution_identity",
        "account_type",
        "account_number_masked",
        "routing_number_masked",
        "payment_method",
        "ach_prenote",
        "out_of_band_verification",
        "entered_by",
        "requested_by",
        "performed_by",
        "approved_by",
        "reviewed_by",
        "risk_rating",
        "control_ids",
        "documents_requested",
        "sanctions_screening",
        "beneficial_ownership",
        "secretary_of_state_check",
        "exceptions",
    }
    vc_id = _pick(detail, payload, "vendor_id", "customer_id", "proposed_customer_id", default="—")
    bill_ent = _pick(
        detail,
        payload,
        "billing_entity",
        "entity_form",
        "formation_state",
        default=brand.display_name,
    )
    ent_by = _pick(
        detail, payload, "entered_by", "requested_by", "performed_by", default=record.system_owner
    )
    meta = [
        ("Packet / Change ID", req_id),
        ("Counterparty Legal Name", legal_name),
        ("Vendor / Customer ID", vc_id),
        ("Billing / Request Entity", bill_ent),
        ("Entered / Requested By", ent_by),
        (
            "Approved / Reviewed By",
            _pick(detail, payload, "approved_by", "reviewed_by", default="—"),
        ),
        ("Verification Result", _pick(detail, payload, "result", "status", default="—")),
        (
            "Risk / Control IDs",
            _pick(detail, payload, "risk_rating", "control_ids", default=plan.control.control_code),
        ),
    ]
    flows.append(_p("Counterparty & Compliance Summary", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))

    oob = detail.get("out_of_band_verification")
    if detail.get("bank_name") or isinstance(oob, dict):
        oob_dict = oob if isinstance(oob, dict) else {}
        flows.append(_p("Banking & Out-of-Band Dual-Control Verification", styles["section"]))
        bank_inst = f"{detail.get('bank_name', '—')} ({detail.get('institution_identity', '—')})"
        acct_rt = (
            f"{detail.get('account_type', '—')} {detail.get('account_number_masked', '—')} / "
            f"Routing {detail.get('routing_number_masked', '—')}"
        )
        pay_pre = f"{detail.get('payment_method', '—')} / {detail.get('ach_prenote', '—')}"
        bank_pairs = [
            ("Bank / Institution", bank_inst),
            ("Account / Routing", acct_rt),
            ("Payment Method / Prenote", pay_pre),
            ("OOB Callback Method", oob_dict.get("method", "—")),
            ("Callback # (Sanitized)", oob_dict.get("callback_number", "—")),
            ("Number Source", oob_dict.get("number_source", "—")),
            ("Callback Performed By", oob_dict.get("performed_by", "—")),
            ("OOB Verification Result", oob_dict.get("result", "—")),
        ]
        flows.append(_kv_table(bank_pairs, styles, brand))

    if (
        detail.get("documents_requested")
        or detail.get("sanctions_screening")
        or detail.get("beneficial_ownership")
    ):
        flows.append(_p("W-9, KYC & Screening Documentation", styles["section"]))
        flows.append(
            _kv_table(
                [
                    ("Documents Requested", detail.get("documents_requested", "—")),
                    ("Sanctions Screening", detail.get("sanctions_screening", "—")),
                    ("Beneficial Ownership", detail.get("beneficial_ownership", "—")),
                    ("Sec. of State Check", detail.get("secretary_of_state_check", "—")),
                ],
                styles,
                brand,
                two_up=False,
            )
        )

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 9: pdf_lease_contract_abstract
# ---------------------------------------------------------------------------
def _build_lease_contract_abstract(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    doc_id = _pick(
        detail,
        payload,
        "lease_id",
        "contract_id",
        "agreement_id",
        "check_id",
        "policy_number",
        default=record.record,
    )
    ent = _pick(detail, payload, "lessee_entity", "purchasing_entity", default=brand.display_name)
    site = _pick(detail, payload, "site_id", default="—")
    flows = _header_block(
        f"LEASE ABSTRACT & CONTRACT INTEGRITY SUMMARY • {brand.display_name.upper()}",
        f"{doc_id} — {record.system.split('.', 1)[-1].replace('_', ' ').title()}",
        f"Entity: {ent} | Site: {site}",
        styles,
    )
    consumed = {
        "lease_id",
        "contract_id",
        "agreement_id",
        "check_id",
        "policy_number",
        "source_copy_check_id",
        "lessee_entity",
        "purchasing_entity",
        "signed_for_company_by",
        "lessor_vendor_id",
        "counterparty",
        "third_party_id",
        "site_id",
        "commencement_date",
        "effective",
        "expiration_date",
        "term_end",
        "base_rent",
        "compensation",
        "accounting_basis",
        "security_deposit",
        "maintenance",
        "options",
        "prepared_by",
        "performed_by",
        "reviewed_by",
        "executed_sha256",
        "copy_sha256",
        "result",
        "exceptions",
    }
    lessee = _pick(
        detail, payload, "lessee_entity", "signed_for_company_by", default=brand.display_name
    )
    lessor = _pick(
        detail, payload, "lessor_vendor_id", "counterparty", "third_party_id", default="—"
    )
    maint_opt = (
        f"{_pick(detail, payload, 'maintenance', default='—')} | "
        f"{_pick(detail, payload, 'options', default='—')}"
    )
    prep_rev = (
        f"{_pick(detail, payload, 'prepared_by', 'performed_by', default='—')} / "
        f"{_pick(detail, payload, 'reviewed_by', default='—')}"
    )
    meta = [
        ("Lease / Contract ID", doc_id),
        (
            "Master Contract Ref",
            _pick(detail, payload, "contract_id", "source_copy_check_id", default="—"),
        ),
        ("Lessee / Company", lessee),
        ("Lessor / Counterparty", lessor),
        (
            "Commencement / Effective",
            _pick(detail, payload, "commencement_date", "effective", default="—"),
        ),
        (
            "Expiration / Term End",
            _pick(detail, payload, "expiration_date", "term_end", default="—"),
        ),
        (
            "Base Rent / Compensation",
            _pick(detail, payload, "base_rent", "compensation", default="—"),
        ),
        ("Accounting Basis (ASC 842)", _pick(detail, payload, "accounting_basis", default="—")),
        ("Maintenance & Options", maint_opt),
        ("Prepared / Reviewed", prep_rev),
    ]
    if detail.get("executed_sha256") or detail.get("copy_sha256"):
        meta.extend(
            [
                ("Executed SHA-256", detail.get("executed_sha256")),
                ("Working Copy SHA-256", detail.get("copy_sha256")),
                ("Integrity Result", detail.get("result", "—")),
            ]
        )
    flows.append(_p("Lease & Contract Key Terms", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 10: pdf_email_production_printout
# ---------------------------------------------------------------------------
def _build_email_production_printout(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    bates_id = f"SH-PROD-{record.history_id.upper()}-{record.record}"
    prod_id = _pick(detail, payload, "production_id", "matter_id", default=record.record)
    flows = _header_block(
        f"ELECTRONIC CORRESPONDENCE PRODUCTION PRINTOUT • {brand.display_name.upper()}",
        f"{prod_id} — Production Printout",
        f"Bates / Production Stamp: {bates_id} | System: {record.system}",
        styles,
    )
    rfc_raw = detail.get("rfc5322")
    if isinstance(rfc_raw, str) and rfc_raw.strip():
        msg = Parser(policy=email.policy.default).parsestr(rfc_raw)
        body_part = msg.get_body(preferencelist=("plain", "html"))
        body_text = body_part.get_content() if body_part else msg.get_payload()
        if isinstance(body_text, bytes):
            body_text = body_text.decode("utf-8", errors="replace")

        mailbox_folder = f"{detail.get('mailbox_id', '—')} / {detail.get('folder', '—')}"
        mailer_ct = f"{msg.get('X-Mailer', '—')} | {msg.get('Content-Type', 'text/plain')}"
        hdr_pairs = [
            ("Production / Bates Stamp", bates_id),
            ("Production ID", detail.get("production_id", "—")),
            ("Custodian Mailbox / Folder", mailbox_folder),
            ("RFC 5322 Message-ID", msg.get("Message-ID") or detail.get("message_id", "—")),
            ("Date (UTC / Header)", msg.get("Date", record.event_at)),
            ("From", msg.get("From", "—")),
            ("To", msg.get("To", "—")),
            ("Cc", msg.get("Cc", "—")),
            ("Subject", msg.get("Subject", "—")),
            ("X-Mailer / Content-Type", mailer_ct),
            ("MIME SHA-256 Seal", detail.get("sha256", record.source_sha256)),
        ]
        flows.append(_p("RFC 5322 Message Envelope & Production Seal", styles["section"]))
        flows.append(_kv_table(hdr_pairs, styles, brand, two_up=False))
        flows.append(_p("Produced Message Body (Verbatim Decoded Text)", styles["section"]))
        body_tbl = Table(
            [[_p(str(body_text), styles["mono"], max_len=12000)]],
            colWidths=[CONTENT_WIDTH],
            splitByRow=1,
        )
        body_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        flows.append(body_tbl)
        return flows

    consumed = {
        "matter_id",
        "purpose",
        "kind",
        "requester",
        "approval",
        "custodians",
        "date_from",
        "date_to",
        "terms",
        "exceptions",
    }
    req_pairs = [
        ("Request / Production ID", record.record),
        ("Matter ID / Kind", f"{detail.get('matter_id', '—')} / {detail.get('kind', '—')}"),
        ("Requester / Approval", f"{detail.get('requester', '—')} / {detail.get('approval', '—')}"),
        ("Purpose", detail.get("purpose", "—")),
        ("Collection Window", f"{detail.get('date_from', '—')} to {detail.get('date_to', '—')}"),
        ("Custodians", detail.get("custodians", "—")),
        ("Search Terms", detail.get("terms", "—")),
    ]
    flows.append(_p("eDiscovery / Audit Correspondence Production Parameters", styles["section"]))
    flows.append(_kv_table(req_pairs, styles, brand, two_up=False))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 11: pdf_legal_compliance_dossier
# ---------------------------------------------------------------------------
def _build_legal_compliance_dossier(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    title_act = _pick(
        detail, payload, "action", "selected_specification", "matter_id", default=record.system
    )
    state_str = _pick(
        detail, payload, "docket_state", "candidate_decision_status", "status", default="RECORDED"
    )
    flows = _header_block(
        f"LEGAL, REGULATORY & COMPLIANCE DOSSIER • {brand.display_name.upper()}",
        f"{record.record} — {title_act}",
        f"System: {record.system} | State: {state_str}",
        styles,
    )
    consumed = {
        "docket_state",
        "entity_role_and_hipaa_applicability",
        "actual_hipaa_applicability",
        "relationship_limit",
        "generic_waiver_effect",
        "approver_id",
        "approval_at",
        "nonimplementation_rationale",
        "reasonableness_analysis",
        "equivalent_alternative_analysis",
        "reassessment_trigger",
        "missing_source_locators",
        "required_next_facts",
        "exceptions",
    }
    hipaa = _pick(
        detail,
        payload,
        "entity_role_and_hipaa_applicability",
        "actual_hipaa_applicability",
        default="—",
    )
    legal_cure = (
        f"Legal: {_pick(detail, payload, 'actual_legal_approval', default='—')} | "
        f"Cure: {_pick(detail, payload, 'actual_cure_completed', default='—')}"
    )
    meta = [
        ("Docket / Matter Ref", record.record),
        ("Docket / Decision State", state_str),
        ("Legal / HIPAA Applicability", hipaa),
        (
            "Approver / Legal Counsel",
            _pick(detail, payload, "approver_id", "actual_addressable_reviewer", default="—"),
        ),
        ("Legal Approval / Cure", legal_cure),
        (
            "Generic Waiver Effect",
            _pick(detail, payload, "generic_waiver_effect", "local_waiver_marker", default="—"),
        ),
        (
            "Relationship / Scope Limit",
            _pick(detail, payload, "relationship_limit", "review_contact_authority", default="—"),
        ),
        ("Reassessment Trigger", _pick(detail, payload, "reassessment_trigger", default="—")),
    ]
    flows.append(_p("Statutory Basis, Scope & Disposition", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))

    analysis_pairs = []
    for k in (
        "nonimplementation_rationale",
        "reasonableness_analysis",
        "equivalent_alternative_analysis",
        "missing_source_locators",
        "required_next_facts",
    ):
        v = _pick(detail, payload, k)
        if v is not None:
            analysis_pairs.append((_format_human_label(k), v))
    if analysis_pairs:
        flows.append(_p("Legal Analysis & Open Requirements", styles["section"]))
        flows.append(_kv_table(analysis_pairs, styles, brand, two_up=False))

    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 12: pdf_privacy_data_governance
# ---------------------------------------------------------------------------
def _build_privacy_data_governance(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    cust = _pick(
        detail, payload, "custodian_person_id", "actor_person_id", default=record.system_owner
    )
    st = _pick(detail, payload, "status", "source_integrity_state", default="RECORDED")
    flows = _header_block(
        f"PRIVACY, DATA INTEGRITY & RETENTION RECORD • {brand.display_name.upper()}",
        f"{record.record} — {record.system.split('.', 1)[-1].replace('_', ' ').title()}",
        f"Custodian: {cust} | Status: {st}",
        styles,
    )
    consumed = {
        "accountable_record_owner",
        "approved_retention_schedule",
        "classification_authority",
        "deletion_authority",
        "legal_hold_disposition",
        "disposition_executed",
        "retrieval_uses_authoritative_original",
        "technical_enforcement",
        "actual_phi_applicability",
        "source_integrity_state",
        "source_original_locator",
        "exceptions",
    }
    del_hold = (
        f"Del: {_pick(detail, payload, 'deletion_authority', default='—')} | "
        f"Hold: {_pick(detail, payload, 'legal_hold_disposition', default='—')}"
    )
    meta = [
        ("Record / Dataset ID", record.record),
        (
            "Accountable Record Owner",
            _pick(detail, payload, "accountable_record_owner", default="—"),
        ),
        (
            "Classification Authority",
            _pick(detail, payload, "classification_authority", default="—"),
        ),
        (
            "Approved Retention Schedule",
            _pick(detail, payload, "approved_retention_schedule", default="—"),
        ),
        ("Deletion / Hold Disposition", del_hold),
        (
            "Authoritative Original Used",
            _pick(detail, payload, "retrieval_uses_authoritative_original", default="—"),
        ),
        ("Technical Enforcement", _pick(detail, payload, "technical_enforcement", default="—")),
        (
            "Source Integrity State",
            _pick(detail, payload, "source_integrity_state", "status", default="—"),
        ),
    ]
    flows.append(_p("Privacy, Retention & Data Quality Governance", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 13: pdf_assurance_workpaper
# ---------------------------------------------------------------------------
def _build_assurance_workpaper(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    sel = _pick(detail, payload, "selected_control", "selected_service", default=record.system)
    qtr = _pick(detail, payload, "quarter", "period", default="FY2027")
    flows = _header_block(
        f"ASSURANCE WORKPAPER & PBC ENGAGEMENT RECORD • {brand.display_name.upper()}",
        f"{record.record} — {sel}",
        f"Quarter / Period: {qtr} | Status: {_pick(detail, payload, 'status', default='RECORDED')}",
        styles,
    )
    consumed = {
        "quarter",
        "selected_control",
        "selected_service",
        "actor_person_id",
        "scope_limit",
        "evaluator_objectivity_limit",
        "contact_authority",
        "corporate_certification_accepted",
        "omitted_known_issue",
        "criteria",
        "statement",
        "exceptions",
    }
    ctrl_svc = (
        f"{_pick(detail, payload, 'selected_control', default='—')} / "
        f"{_pick(detail, payload, 'selected_service', default='—')}"
    )
    obj_auth = (
        f"{_pick(detail, payload, 'evaluator_objectivity_limit', default='—')} | "
        f"{_pick(detail, payload, 'contact_authority', default='—')}"
    )
    meta = [
        ("Workpaper / Criterion ID", record.record),
        ("Selected Control / Service", ctrl_svc),
        (
            "Performer / Actor",
            _pick(detail, payload, "actor_person_id", "actor", default=record.system_owner),
        ),
        ("Quarter / Period", qtr),
        ("Scope Limitation", _pick(detail, payload, "scope_limit", default="—")),
        ("Objectivity / Authority", obj_auth),
        (
            "Corp. Cert. Accepted",
            _pick(detail, payload, "corporate_certification_accepted", default="—"),
        ),
        ("Omitted Known Issue", _pick(detail, payload, "omitted_known_issue", default="—")),
    ]
    flows.append(_p("Engagement Scope, Objectivity & Testing Criteria", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    stmt = _pick(detail, payload, "statement", "criteria")
    if stmt:
        flows.append(_p("Testing Procedures & Conclusion Statement", styles["section"]))
        flows.append(
            _kv_table(
                [
                    ("Criteria", detail.get("criteria", "—")),
                    ("Statement", detail.get("statement", "—")),
                ],
                styles,
                brand,
                two_up=False,
            )
        )
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 14: pdf_product_stagegate_memo
# ---------------------------------------------------------------------------
def _build_product_stagegate_memo(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    chg_id = _pick(detail, payload, "change_id", default=record.record)
    act = _pick(detail, payload, "action", default=record.system)
    state = _pick(detail, payload, "change_execution_state", "status", default="RECORDED")
    flows = _header_block(
        f"PRODUCT STAGE-GATE & ENGINEERING CONCERN MEMO • {brand.display_name.upper()}",
        f"{chg_id} — {act}",
        f"Service: {_pick(detail, payload, 'service_id', default='—')} | State: {state}",
        styles,
    )
    consumed = {
        "change_id",
        "action",
        "service_id",
        "customer_id",
        "actor_person_id",
        "actor_authority_limit",
        "change_execution_state",
        "external_notice_duty",
        "real_external_message_sent",
        "nonstandard_product_promises_approved",
        "commitment",
        "exceptions",
    }
    svc_cust = (
        f"{_pick(detail, payload, 'service_id', default='—')} / "
        f"{_pick(detail, payload, 'customer_id', default='—')}"
    )
    act_auth = (
        f"{_pick(detail, payload, 'actor_person_id', default=record.system_owner)} | "
        f"{_pick(detail, payload, 'actor_authority_limit', default='—')}"
    )
    notice = (
        f"Duty: {_pick(detail, payload, 'external_notice_duty', default='—')} | "
        f"Real Sent: {_pick(detail, payload, 'real_external_message_sent', default='—')}"
    )
    meta = [
        ("Stage-Gate / Change ID", chg_id),
        ("Service / Customer ID", svc_cust),
        ("Actor / Authority Limit", act_auth),
        (
            "Execution State",
            _pick(detail, payload, "change_execution_state", "status", default="—"),
        ),
        ("External Notice Sent", notice),
        (
            "Nonstandard Promises",
            _pick(detail, payload, "nonstandard_product_promises_approved", default="—"),
        ),
    ]
    flows.append(_p("Stage-Gate Readiness & Commitment Controls", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 15: pdf_change_ticket_report
# ---------------------------------------------------------------------------
def _build_change_ticket_report(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    ticket_id = _pick(
        detail, payload, "report_id", "ticket_id", "change_id", "marker_id", default=record.record
    )
    dev_svc = _pick(detail, payload, "device_type", "service_id", default="—")
    dec_st = _pick(detail, payload, "decision", "status", default="RECORDED")
    flows = _header_block(
        f"IT CHANGE, ASSET & RECOVERY OPERATION REPORT • {brand.display_name.upper()}",
        f"{ticket_id} — {_pick(detail, payload, 'event', 'action', default=record.system)}",
        f"Device / Service: {dev_svc} | Decision: {dec_st}",
        styles,
    )
    consumed = {
        "report_id",
        "asset_tag",
        "device_type",
        "event",
        "action",
        "decision",
        "location",
        "serial_number",
        "holder",
        "reported_by",
        "discovered_at",
        "data_on_device",
        "marker_id",
        "marker_sha256",
        "exceptions",
    }
    tag_ser = (
        f"{_pick(detail, payload, 'asset_tag', default='—')} / "
        f"{_pick(detail, payload, 'serial_number', default='—')}"
    )
    rep_by = _pick(
        detail,
        payload,
        "reported_by",
        "actor_person_or_inert_identity_id",
        default=record.system_owner,
    )
    meta = [
        ("Ticket / Report ID", ticket_id),
        ("Asset Tag / Serial", tag_ser),
        ("Action / Event", _pick(detail, payload, "event", "action", default=record.system)),
        ("Decision / Status", dec_st),
        ("Holder / Reported By", f"{_pick(detail, payload, 'holder', default='—')} | {rep_by}"),
        ("Discovered / Event At", _pick(detail, payload, "discovered_at", default=record.event_at)),
        ("Location / Scope", _pick(detail, payload, "location", "service_id", default="—")),
        (
            "Data / Lease State",
            _pick(detail, payload, "data_on_device", "local_lease_state", default="—"),
        ),
    ]
    flows.append(_p("Ticket Execution, Recovery & Verification", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 16: pdf_design_procurement_spec
# ---------------------------------------------------------------------------
def _build_design_procurement_spec(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    target = plan.canon.vendor_design_target or "Uncontracted Vendor / Colo Target"
    flows = _header_block(
        f"ARCHITECTURAL DESIGN & PROCUREMENT SPECIFICATION • {brand.display_name.upper()}",
        f"{record.record} — {target} (NON-DEPLOYED SPECIFICATION)",
        f"Canon Status: {plan.canon.state} | contract_executed: false | "
        "actual_deployed_component: false",
        styles,
    )
    flows.append(
        _callout_box(
            "CANON FIDELITY DISCLOSURE — DESIGN / PROCUREMENT PENDING ONLY",
            [
                f"Selected Target: {target}",
                "Contract Executed: FALSE | Deployed in 2027 Runtime: FALSE | "
                "Operating Effectiveness Asserted: FALSE",
                "This document records architectural vendor direction, local exercise parameters, "
                "or pending colocation procurement. It MUST NOT be interpreted as a live vendor "
                "export or executed production contract.",
            ],
            styles,
        )
    )
    flows.append(Spacer(1, 5))

    consumed = {
        "classification",
        "deployment_status",
        "policy_status",
        "custody_status",
        "employment_status",
        "boundary_id",
        "vendor_direction",
        "control_ids",
        "expected_channels",
        "active_channels",
        "contract_executed",
        "actual_deployed_component",
        "operating",
        "exceptions",
    }
    pol_cust = (
        f"{_pick(detail, payload, 'policy_status', default='—')} | "
        f"{_pick(detail, payload, 'custody_status', default='—')}"
    )
    meta = [
        ("Specification ID", _pick(detail, payload, "record_id", default=record.record)),
        ("Target Vendor / Site", target),
        ("Contract Executed", _pick(detail, payload, "contract_executed", default=False)),
        (
            "Actual Deployed Component",
            _pick(detail, payload, "actual_deployed_component", default=False),
        ),
        (
            "Deployment Status",
            _pick(detail, payload, "deployment_status", "service_status", default=plan.canon.state),
        ),
        ("Policy / Custody Status", pol_cust),
        ("Expected Channels", _pick(detail, payload, "expected_channels", default="—")),
        ("Active Channels", _pick(detail, payload, "active_channels", default="[]")),
    ]
    flows.append(_p("Specification & Procurement Status Matrix", styles["section"]))
    flows.append(_kv_table(meta, styles, brand))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 17: pdf_pbc_deficiency_letter
# ---------------------------------------------------------------------------
def _build_pbc_deficiency_letter(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    payload, detail = _ctx(record)
    flows = _header_block(
        f"CLIENT PBC DEFICIENCY & UNESTABLISHED EVIDENCE LETTER • {brand.display_name.upper()}",
        f"{record.record} — Control {plan.control.control_code} (DEFICIENCY / UNESTABLISHED)",
        f"System: {record.system} | Coordination Owner: {record.system_owner}",
        styles,
    )
    flows.append(
        _callout_box(
            "AUDIT LIMITATION NOTICE — CONTROL OR EVIDENCE NOT ESTABLISHED",
            [
                f"Control(s): {', '.join(plan.control.ccf_controls) or plan.control.control_code}",
                f"Canon Classification: {plan.canon.state}",
                f"Matched Canon Triggers: {', '.join(plan.canon.reasons) or 'UNESTABLISHED_STATE'}",
                "In accordance with SABLEHARBOR audit fidelity standards, missing operating "
                "evidence, unaccepted business/customer objectives, or zero-diligence gaps are "
                "reported transparently below rather than fabricated.",
            ],
            styles,
        )
    )
    flows.append(Spacer(1, 5))

    consumed = {
        "required_next_facts",
        "missing_source_locators",
        "annual_enterprise_programme_approval",
        "objective_acceptance",
        "overall_business_recovery_conclusion",
        "second_line_limit",
        "effectiveness_limit",
        "exceptions",
    }
    obj_acc = _pick(
        detail,
        payload,
        "objective_acceptance",
        "business_unit_and_customer_objectives_accepted",
        default="NOT_ACCEPTED",
    )
    prog_app = _pick(
        detail, payload, "annual_enterprise_programme_approval", default="PENDING_NOT_ASSERTED"
    )
    rec_lim = _pick(
        detail,
        payload,
        "overall_business_recovery_conclusion",
        "effectiveness_limit",
        default="NOT_ESTABLISHED",
    )
    next_facts = _pick(
        detail,
        payload,
        "required_next_facts",
        "missing_source_locators",
        default="Complete underlying control execution and owner sign-off",
    )
    letter_pairs = [
        ("TO", f"External / Internal Audit Coordination ({record.system_owner})"),
        ("FROM", "Sable Harbor Evidence Universe Compiler — Canon Fidelity Gate"),
        ("Catalog Reference", f"{plan.control.control_code} ({plan.control.domain})"),
        (
            "Target Vendor / Site",
            plan.canon.vendor_design_target or "Internal / Declared Dependency",
        ),
        ("Objective Acceptance", obj_acc),
        ("Programme Approval", prog_app),
        ("Recovery / Effectiveness Limit", rec_lim),
        ("Required Next Facts", next_facts),
    ]
    flows.append(_p("Deficiency & Remediation Particulars", styles["section"]))
    flows.append(_kv_table(letter_pairs, styles, brand, two_up=False))
    flows.extend(_exceptions_section(payload, detail, styles, brand))
    flows.extend(_remaining_attributes(payload, detail, consumed, styles, brand))
    return flows


# ---------------------------------------------------------------------------
# Template 18: pdf_binary_object_sheet
# ---------------------------------------------------------------------------
def _build_binary_object_sheet(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    raw = (
        record.payload
        if isinstance(record.payload, bytes)
        else bytes(str(record.payload), "utf-8")
    )
    digest = hashlib.sha256(raw).hexdigest()
    flows = _header_block(
        f"BINARY OBJECT EVIDENCE SHEET • {brand.display_name.upper()}",
        f"{record.record} — Binary Payload ({len(raw)} bytes)",
        f"System: {record.system} | Media Type: {record.media_type} | SHA-256: {digest[:16]}…",
        styles,
    )
    flows.append(_p("Binary Object Metadata", styles["section"]))
    flows.append(
        _kv_table(
            [
                ("Object Name", record.record),
                ("Byte Length", f"{len(raw)} bytes"),
                ("Payload SHA-256", digest),
                ("Source SHA-256", record.source_sha256),
            ],
            styles,
            brand,
        )
    )
    flows.append(_p("Canonical Hex + ASCII Dump", styles["section"]))
    hex_lines: list[str] = []
    for offset in range(0, min(len(raw), 4096), 16):
        chunk = raw[offset : offset + 16]
        hex_part = " ".join(f"{b:02x}" for b in chunk).ljust(47)
        ascii_part = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        hex_lines.append(f"{offset:04x}:  {hex_part}  |{ascii_part}|")
    if len(raw) > 4096:
        hex_lines.append(f"... ({len(raw) - 4096} additional bytes truncated)")
    hex_tbl = Table(
        [[_p("\n".join(hex_lines) or "<empty>", styles["mono"], max_len=8000)]],
        colWidths=[CONTENT_WIDTH],
        splitByRow=1,
    )
    hex_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    flows.append(hex_tbl)

    try:
        decoded = raw.decode("utf-8")
        flows.append(_p("Decoded UTF-8 / JSON Preview", styles["section"]))
        try:
            parsed = json.loads(decoded)
            preview = json.dumps(parsed, indent=2, sort_keys=True, ensure_ascii=False)
        except json.JSONDecodeError:
            preview = decoded
        flows.append(_p(preview, styles["mono"], max_len=4000))
    except UnicodeDecodeError:
        flows.append(_p("Decoded Preview: Non-UTF-8 opaque binary payload.", styles["body"]))
    return flows


# ---------------------------------------------------------------------------
# Template 19: pdf_text_fixture_sheet
# ---------------------------------------------------------------------------
def _build_text_fixture_sheet(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    text = record.payload if isinstance(record.payload, str) else str(record.payload)
    lines = text.splitlines()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    line_word = "line" if len(lines) == 1 else "lines"
    flows = _header_block(
        f"TEXT FIXTURE & WORKSPACE OBJECT SHEET • {brand.display_name.upper()}",
        f"{record.record} — Plain-Text Object ({len(lines)} {line_word})",
        f"System: {record.system} | Media Type: {record.media_type}",
        styles,
    )
    flows.append(
        _callout_box(
            "FIXTURE PROVENANCE NOTICE — LOCAL_EXERCISE_ONLY",
            [
                "This artifact renders a verbatim plain-text fixture object stored in the "
                "source archive. Nonpersonal local exercise metadata; not an enterprise "
                "system export.",
            ],
            styles,
            bg_hex="#FFFBEB",
            border_hex="#B45309",
            title_hex="#78350F",
        )
    )
    flows.append(Spacer(1, 5))
    flows.append(
        _kv_table(
            [
                ("Fixture Record", record.record),
                ("Line / Char Count", f"{len(lines)} {line_word} / {len(text)} chars"),
                ("Text SHA-256", digest),
                ("Source SHA-256", record.source_sha256),
            ],
            styles,
            brand,
        )
    )
    flows.append(_p("Verbatim UTF-8 Text Block", styles["section"]))
    numbered = (
        "\n".join(f"{idx:03d} | {ln}" for idx, ln in enumerate(lines, start=1)) or "001 | <empty>"
    )
    txt_tbl = Table(
        [[_p(numbered, styles["mono"], max_len=12000)]],
        colWidths=[CONTENT_WIDTH],
        splitByRow=1,
    )
    txt_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    flows.append(txt_tbl)
    return flows


TEMPLATE_BUILDERS = {
    "pdf_policy_standard": _build_policy_standard,
    "pdf_governance_memo": _build_governance_memo,
    "pdf_journal_voucher": _build_journal_voucher,
    "pdf_invoice_statement": _build_invoice_statement,
    "pdf_rail_waybill": _build_rail_waybill,
    "pdf_bol_scale_pod": _build_bol_scale_pod,
    "pdf_permit_ehs_certificate": _build_permit_ehs_certificate,
    "pdf_vendor_onboarding_w9": _build_vendor_onboarding_w9,
    "pdf_lease_contract_abstract": _build_lease_contract_abstract,
    "pdf_email_production_printout": _build_email_production_printout,
    "pdf_legal_compliance_dossier": _build_legal_compliance_dossier,
    "pdf_privacy_data_governance": _build_privacy_data_governance,
    "pdf_assurance_workpaper": _build_assurance_workpaper,
    "pdf_product_stagegate_memo": _build_product_stagegate_memo,
    "pdf_change_ticket_report": _build_change_ticket_report,
    "pdf_design_procurement_spec": _build_design_procurement_spec,
    "pdf_pbc_deficiency_letter": _build_pbc_deficiency_letter,
    "pdf_binary_object_sheet": _build_binary_object_sheet,
    "pdf_text_fixture_sheet": _build_text_fixture_sheet,
}


def build_pdf_story(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    styles: dict[str, ParagraphStyle],
) -> list[Flowable]:
    """Build complete ReportLab flowable story for any of the 19 PDF template families."""
    builder = TEMPLATE_BUILDERS.get(plan.template_family)
    if builder is None:
        raise ValueError(f"Unknown PDF template family: {plan.template_family!r}")

    story: list[Flowable] = []
    banner = _canon_banner(plan, styles)
    if banner is not None:
        story.append(banner)
        story.append(Spacer(1, 6))

    story.extend(builder(record, plan, brand, styles))
    story.extend(_provenance_section(record, plan, styles, brand))
    return story
