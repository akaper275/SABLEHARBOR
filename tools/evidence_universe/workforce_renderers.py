"""Deterministic multi-format binary renderers for Workforce, ESOP, Governance & Mosaic artifacts.

Builds directly on ``tools/evidence_universe`` (ReportLab 5.2, OpenPyXL, Pillow, and the 11
official ``BrandSpec`` palettes in ``brands.py``) to produce byte-for-byte reproducible:

1. Branded, stamped, scanned & truly vector-redacted ``.pdf`` documents:
   - Board, F&I, and CHC packets with roll-call tables, ``Assumption of Risk`` dissents, and
     true vector redactions (``[WITHHELD — PRIV-ATTY-CLIENT]`` / ``[WITHHELD — BAND-2 RESTRICTED]``)
     where withheld underlying text is physically omitted from the PDF content stream.
   - ESOP Trustee 409A Valuation & Repurchase Notice ``.pdf`` (6-week trustee appraisal delay &
     ERISA/IRC §401(a)(28) lump-sum -> 5-year installment put-note switch; unleveraged & leveraged).
   - ``16:9`` dark-title All-Hands & F&I presentation slide-deck ``.pdf``s
     (``BRAND_STANDARDS.md`` §7) with vector burn/headroom charts and moderated Q&A slides.
   - 200-DPI scan-textured, ``0.4°``-deskewed signed lender waivers & ``SH-PNC-001`` Continuity
     Review charters with ``RECEIVED / BOARD PORTAL`` stamps, plus BDC SOI & Cal-WARN/WARN PDFs.
2. OpenPyXL live-formula ``.xlsx`` workbooks with authentic human spreadsheet pathology:
   - Multi-version ``v1`` -> ``v3_FINAL_AL_edits.xlsx`` drift, yellow hardcoded CFO overrides,
     margin ``Comment`` notes, collapsed/hidden columns, values-only paste variances, and ``OPEN``
     reconciliation timing items across Liquidity/Trapped Cash, Cohort Utilization/Realization,
     Out-of-Cycle Bus-Factor Matrix, and OWBPA 45-Day / ``ASC 420`` Severance workpapers.
3. 2400x1500 5-platform ``.png`` console captures (``tavistock_hr``, ``ledgerline_erp``,
   ``keystave_identity``/``keystave_endpoint``, ``facility_acs``, ``brightquill_admin`` & chat UI).
4. Time-coded ``.vtt`` WebVTT All-Hands stage transcripts.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import random
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import openpyxl
import reportlab.rl_config
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from tools.evidence_universe._common import (
    REPO_ROOT,
    atomic_write_bytes,
    resolve_font_paths,
    sanitize_text,
)
from tools.evidence_universe.brands import BRAND_SPECS
from tools.evidence_universe.models import (
    BrandSpec,
    CanonClassification,
    ControlMapping,
    RenderPlan,
    SourceRecord,
)
from tools.evidence_universe.renderers.pdf_renderer import (
    BOTTOM_MARGIN,
    CONTENT_HEIGHT,
    CONTENT_WIDTH,
    LEFT_MARGIN,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    RIGHT_MARGIN,
    TOP_MARGIN,
    NumberedCanvas,
    _ensure_fonts_registered,
    _fit_box,
    _get_cached_logo_png,
    _short_utc,
    _truncate_to_width,
)
from tools.evidence_universe.renderers.pdf_templates import (
    build_styles,
    fmt_cell,
)
from tools.evidence_universe.renderers.png_renderer import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    draw_clipped_text,
    measure_text,
    render_png,
    wrap_text_lines,
)
from tools.evidence_universe.renderers.png_themes import PNG_THEMES
from tools.evidence_universe.renderers.xlsx_renderer import (
    ACCOUNTING_FMT,
    INTEGER_FMT,
    PERCENT_FMT,
    WorkbookTheme,
    apply_sheet_chrome,
    autofit_sheet_columns,
    build_ipe_query_sheet,
    save_deterministic_xlsx,
    write_kv_block,
    write_section_header,
    write_table,
)

reportlab.rl_config.useA85 = 0

SLIDE_WIDTH = 960.0
SLIDE_HEIGHT = 540.0
SCAN_DPI = 200
SCAN_WIDTH_PX = 1700  # 8.5 in * 200 DPI
SCAN_HEIGHT_PX = 2200  # 11.0 in * 200 DPI
DEFAULT_DESKEW_DEG = 0.4

CIRCLE_RANK: dict[str, int] = {
    "PUBLIC": 0,
    "ALL_STAFF": 1,
    "LINE_MGMT": 2,
    "DEAL_PREP_NDA": 3,
    "BOARD_EXEC": 4,
}

EXEMPTION_MARKERS: dict[str, str] = {
    "PRIV-ATTY-CLIENT": "[WITHHELD — PRIV-ATTY-CLIENT]",
    "BAND-2 RESTRICTED": "[WITHHELD — BAND-2 RESTRICTED]",
    "DEAL-PREP-NDA": "[WITHHELD — BAND-2 RESTRICTED]",
}

CFO_OVERRIDE_YELLOW = "FFF2CC"
EXCEPTION_RED = "FCE8E6"
EXCEPTION_AMBER = "FEF3C7"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def circle_permits(viewer_circle: str, required_circle: str) -> bool:
    """Return True iff ``viewer_circle`` is cleared to observe ``required_circle``."""
    v_rank = CIRCLE_RANK.get(viewer_circle.strip().upper(), 0)
    r_rank = CIRCLE_RANK.get(required_circle.strip().upper(), 4)
    return v_rank >= r_rank


def exemption_stamp(code: str | None) -> str:
    key = (code or "BAND-2 RESTRICTED").strip().upper()
    return EXEMPTION_MARKERS.get(key, f"[WITHHELD — {sanitize_text(key)}]")


def get_brand(brand_slug: str | None) -> BrandSpec:
    slug = (brand_slug or "sable-harbor").strip().lower()
    return BRAND_SPECS.get(slug, BRAND_SPECS["sable-harbor"])


def _resolved_logo_brand(brand: BrandSpec) -> BrandSpec:
    """Anchor BrandSpec asset paths against REPO_ROOT for cwd-independent PDF loading."""
    return replace(
        brand,
        logo_light_path=str(REPO_ROOT / brand.logo_light_path),
        logo_dark_path=str(REPO_ROOT / brand.logo_dark_path),
        mark_path=str(REPO_ROOT / brand.mark_path),
    )


def _make_record_and_plan(
    *,
    artifact_id: str,
    rel_path: str,
    fmt: str,
    template_family: str,
    title: str,
    system: str,
    record_id: str,
    event_at: str,
    brand_slug: str = "sable-harbor",
    ui_vendor: str | None = None,
    control_code: str = "SH-GOV-WF-001",
    domain: str = "Governance & Workforce Continuity",
    canon_state: str = "OPERATING_RECORDED",
    watermark_text: str | None = None,
    system_owner: str = "P031",
    history_id: str = "workforce-mosaic",
    version: int = 1,
    payload: dict[str, Any] | None = None,
) -> tuple[SourceRecord, RenderPlan]:
    body = payload or {}
    payload_bytes = json.dumps(body, sort_keys=True, ensure_ascii=True).encode("utf-8")
    digest = sha256_bytes(payload_bytes)
    rec = SourceRecord(
        history_id=history_id,
        branch="MOSAIC-SIM",
        company="SABLE-HARBOR-REFERENCE",
        system=system,
        record=record_id,
        version=version,
        extension_id="WORKFORCE-MOSAIC-V1",
        event_at=event_at,
        available_at=event_at,
        imported_at=event_at,
        origin="SYNTHETIC_SIMULATION",
        media_type="application/json",
        source_path=f"{system}/{record_id}.json",
        source_sha256=digest,
        delivered_sha256=digest,
        relationship="PRIMARY_EVIDENCE",
        system_owner=system_owner,
        provenance={"generator": "tools.evidence_universe.workforce_renderers"},
        payload=body,
    )
    plan = RenderPlan(
        artifact_id=artifact_id,
        rel_path=rel_path,
        fmt=fmt,  # type: ignore[arg-type]
        template_family=template_family,
        ui_vendor=ui_vendor,
        brand_slug=brand_slug,
        slot_key=f"{system}:{record_id}:v{version}",
        title=title,
        control=ControlMapping(
            control_code=control_code,
            ccf_controls=(control_code,),
            soc1_criteria=("CC1.2", "CC2.2"),
            soc2_criteria=("CC1.3", "CC5.2"),
            domain=domain,
        ),
        canon=CanonClassification(
            state=canon_state,  # type: ignore[arg-type]
            reasons=("Workforce mosaic simulation record",),
            watermark_text=watermark_text,
            vendor_design_target=None,
        ),
        supersedes=None,
    )
    return rec, plan


# ---------------------------------------------------------------------------
# True Vector Redaction Flowables (withheld text NEVER enters ReportLab)
# ---------------------------------------------------------------------------


class VectorRedactionBar(Flowable):
    """Opaque black vector redaction block whose underlying secret is never passed in."""

    def __init__(
        self,
        width: float,
        *,
        marker: str = "[WITHHELD — BAND-2 RESTRICTED]",
        redacted_lines: int = 2,
        section_hint: str = "",
    ) -> None:
        super().__init__()
        self.bar_width = float(width)
        self.marker = sanitize_text(marker)
        self.redacted_lines = max(1, min(8, int(redacted_lines)))
        self.section_hint = sanitize_text(section_hint)
        self.bar_height = 14.0 + (self.redacted_lines - 1) * 11.0 + 6.0

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        w = min(self.bar_width, availWidth)
        return w, self.bar_height

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        # Outer subtle frame
        c.setFillColor(colors.HexColor("#111827"))
        c.setStrokeColor(colors.HexColor("#030712"))
        c.setLineWidth(0.6)
        top_y = self.bar_height - 15.0
        c.rect(0.0, top_y, self.bar_width, 13.5, stroke=1, fill=1)

        # Crisp exemption code stamp inside top redaction bar (no underlying text exists!)
        label = self.marker
        if self.section_hint:
            label = f"{self.marker}  //  {self.section_hint}"
        c.setFont("AdwaitaMono-Bold", 7.4)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.drawString(
            6.0,
            top_y + 3.8,
            _truncate_to_width(label, "AdwaitaMono-Bold", 7.4, self.bar_width - 12.0),
        )

        # Subsequent redacted line bars with deterministic fractional tail width
        for idx in range(1, self.redacted_lines):
            y = top_y - idx * 11.0
            frac = 0.94 if idx < self.redacted_lines - 1 else 0.68
            c.setFillColor(colors.HexColor("#090D16"))
            c.rect(0.0, y + 1.5, self.bar_width * frac, 8.8, stroke=0, fill=1)
        c.restoreState()


class InlineRedactionCell(Flowable):
    """Single-cell opaque vector redaction bar for table cells."""

    def __init__(self, width: float, marker: str = "[WITHHELD — BAND-2 RESTRICTED]") -> None:
        super().__init__()
        self.cell_width = max(48.0, float(width))
        self.marker = sanitize_text(marker)

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        return min(self.cell_width, availWidth), 13.0

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        w = self.cell_width
        c.setFillColor(colors.HexColor("#090D16"))
        c.rect(0.0, 1.0, w, 11.0, stroke=0, fill=1)
        c.setFont("AdwaitaMono-Bold", 6.7)
        c.setFillColor(colors.HexColor("#F8FAFC"))
        c.drawString(4.0, 3.6, _truncate_to_width(self.marker, "AdwaitaMono-Bold", 6.7, w - 8.0))
        c.restoreState()


def _build_letterhead_pdf(
    story: list[Flowable],
    *,
    brand: BrandSpec,
    record: SourceRecord,
    plan: RenderPlan,
    badge_label: str,
    badge_bg: str,
    badge_fg: str,
    output_path: Path,
) -> dict[str, Any]:
    """Render a multi-page branded corporate PDF using deterministic NumberedCanvas."""
    _ensure_fonts_registered()
    resolved_brand = _resolved_logo_brand(brand)
    logo_bytes, logo_px_w, logo_px_h = _get_cached_logo_png(resolved_brand.logo_light_path)
    short_utc = _short_utc(record.event_at)
    accent_color = colors.HexColor(brand.accent_hex)
    primary_color = colors.HexColor(brand.primary_hex)

    def _draw_chrome(canv: canvas.Canvas, _doc: BaseDocTemplate) -> None:
        canv.saveState()
        if plan.canon.watermark_text:
            canv.saveState()
            wm = sanitize_text(plan.canon.watermark_text)
            canv.setFillColor(colors.HexColor("#991B1B"), alpha=0.08)
            canv.setFont("NotoSans-Bold", 28.0)
            canv.translate(PAGE_WIDTH / 2.0, PAGE_HEIGHT / 2.0)
            canv.rotate(34.0)
            canv.drawCentredString(0.0, 0.0, wm)
            canv.restoreState()

        draw_w, draw_h = _fit_box(logo_px_w, logo_px_h, 142.0, 34.0)
        logo_y = 740.0 + (34.0 - draw_h) / 2.0
        canv.drawImage(
            ImageReader(io.BytesIO(logo_bytes)),
            LEFT_MARGIN,
            logo_y,
            width=draw_w,
            height=draw_h,
            preserveAspectRatio=True,
            mask="auto",
        )

        right_x = PAGE_WIDTH - RIGHT_MARGIN
        clean_badge = sanitize_text(badge_label)
        bw = pdfmetrics.stringWidth(clean_badge, "NotoSans-Bold", 7.2)
        pill_w = min(245.0, bw + 14.0)
        pill_x = right_x - pill_w
        pill_y = 763.5
        canv.setFillColor(colors.HexColor(badge_bg))
        canv.setStrokeColor(colors.HexColor(badge_fg))
        canv.setLineWidth(0.6)
        canv.roundRect(pill_x, pill_y, pill_w, 13.5, 3.0, stroke=1, fill=1)
        canv.setFont("NotoSans-Bold", 7.2)
        canv.setFillColor(colors.HexColor(badge_fg))
        canv.drawCentredString(pill_x + pill_w / 2.0, pill_y + 4.0, clean_badge)

        meta1 = _truncate_to_width(
            sanitize_text(f"{brand.display_name} | {record.history_id}"),
            "NotoSans-Bold",
            7.5,
            255.0,
        )
        canv.setFont("NotoSans-Bold", 7.5)
        canv.setFillColor(primary_color)
        canv.drawRightString(right_x, 752.5, meta1)

        meta2 = _truncate_to_width(
            sanitize_text(f"{record.record} • v{record.version}"),
            "AdwaitaMono",
            7.2,
            255.0,
        )
        canv.setFont("AdwaitaMono", 7.2)
        canv.setFillColor(colors.HexColor("#475569"))
        canv.drawRightString(right_x, 742.0, meta2)

        canv.setStrokeColor(accent_color)
        canv.setLineWidth(1.1)
        canv.line(LEFT_MARGIN, 734.0, right_x, 734.0)

        canv.setStrokeColor(colors.HexColor("#CBD5E1"))
        canv.setLineWidth(0.6)
        canv.line(LEFT_MARGIN, 48.0, right_x, 48.0)

        left_footer = _truncate_to_width(
            sanitize_text(
                f"Sable Harbor Corporate Archive | {plan.control.control_code} | "
                f"{record.source_sha256[:12]}"
            ),
            "NotoSans",
            7.5,
            330.0,
        )
        canv.setFont("NotoSans", 7.5)
        canv.setFillColor(colors.HexColor("#475569"))
        canv.drawString(LEFT_MARGIN, 30.0, left_footer)
        canv.restoreState()

    buf = io.BytesIO()
    frame = Frame(
        LEFT_MARGIN,
        BOTTOM_MARGIN,
        CONTENT_WIDTH,
        CONTENT_HEIGHT,
        leftPadding=0.0,
        rightPadding=0.0,
        topPadding=0.0,
        bottomPadding=0.0,
        id="body",
    )
    doc = BaseDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=LEFT_MARGIN,
        rightMargin=RIGHT_MARGIN,
        topMargin=TOP_MARGIN,
        bottomMargin=BOTTOM_MARGIN,
        title=sanitize_text(plan.title)[:120],
        author="Sable Harbor Evidence Compiler",
        subject=sanitize_text(f"{record.system} | {plan.control.control_code}"),
        creator="tools.evidence_universe.workforce_renderers",
        invariant=1,
    )
    doc.addPageTemplates(
        [PageTemplate(id="main", frames=[frame], onPage=_draw_chrome, pagesize=letter)]
    )
    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: NumberedCanvas(*args, footer_utc=short_utc, **kwargs),
    )
    pdf_bytes = buf.getvalue()
    atomic_write_bytes(Path(output_path), pdf_bytes)
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(pdf_bytes),
        "bytes": len(pdf_bytes),
        "media_type": "application/pdf",
    }


def _styled_table(
    headers: list[str],
    rows: list[list[Any]],
    col_widths: list[float],
    styles: dict[str, Any],
    brand: BrandSpec,
) -> Table:
    th_row = [Paragraph(fmt_cell(h), styles["th"]) for h in headers]
    body_rows: list[list[Any]] = [th_row]
    for row in rows:
        cells: list[Any] = []
        for item in row:
            if isinstance(item, Flowable):
                cells.append(item)
            else:
                cells.append(Paragraph(fmt_cell(item), styles["cell"]))
        body_rows.append(cells)

    tbl = Table(body_rows, colWidths=col_widths, repeatRows=1, splitByRow=1)
    cmds: list[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(brand.primary_hex)),
        ("GRID", (0, 0), (-1, -1), 0.45, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for r_idx in range(1, len(body_rows)):
        if r_idx % 2 == 0:
            cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F8FAFC")))
    tbl.setStyle(TableStyle(cmds))
    return tbl


# ---------------------------------------------------------------------------
# 1A. Board, F&I & CHC Packets with True Vector Redactions
# ---------------------------------------------------------------------------


def render_board_committee_packet_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Board, F&I, or CHC packet PDF with roll-call, dissents & true vector redactions.

    Any item whose ``circle`` exceeds ``viewer_circle`` is omitted before ReportLab layout and
    replaced by a ``VectorRedactionBar`` or ``InlineRedactionCell``.
    """
    _ensure_fonts_registered()
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    styles = build_styles(brand)
    viewer_circle = str(spec.get("viewer_circle", "BOARD_EXEC")).upper()
    packet_kind = str(spec.get("packet_kind", "BOARD")).upper()
    matter_id = str(spec.get("matter_id", "MATTER-WF-2027-01"))
    meeting_date = str(spec.get("meeting_date", "2027-03-15"))
    event_at = str(spec.get("event_at", f"{meeting_date}T18:00:00Z"))
    title = str(
        spec.get(
            "title",
            f"{packet_kind} Packet & Minutes Extract — {matter_id} ({meeting_date})",
        )
    )

    is_redacted_view = CIRCLE_RANK.get(viewer_circle, 0) < CIRCLE_RANK["BOARD_EXEC"]
    badge_label = (
        f"REDACTED EXTRACT ({viewer_circle})"
        if is_redacted_view
        else f"{packet_kind} PORTAL — RESTRICTED BAND-2"
    )
    badge_bg = "#FEF3C7" if is_redacted_view else "#ECFDF5"
    badge_fg = "#92400E" if is_redacted_view else "#065F46"

    # Build sanitized metadata payload (never store withheld secrets in record payload!)
    safe_meta = {
        "packet_kind": packet_kind,
        "matter_id": matter_id,
        "meeting_date": meeting_date,
        "viewer_circle": viewer_circle,
    }
    rec, plan = _make_record_and_plan(
        artifact_id=f"PDF-{packet_kind}-{matter_id}-{viewer_circle}",
        rel_path=Path(output_path).name,
        fmt="pdf",
        template_family="pdf_governance_packet",
        title=title,
        system="govapp.board_decision",
        record_id=f"{matter_id}-{viewer_circle}",
        event_at=event_at,
        brand_slug=brand.slug,
        control_code="SH-GOV-CONST-001",
        watermark_text="REDACTED INSIDER PRODUCTION" if is_redacted_view else None,
        payload=safe_meta,
    )

    story: list[Flowable] = [
        Paragraph(
            fmt_cell(f"{packet_kind} GOVERNANCE RECORD • VIEWER CLEARANCE: {viewer_circle}"),
            styles["doc_kicker"],
        ),
        Paragraph(fmt_cell(title), styles["doc_title"]),
        Paragraph(
            fmt_cell(
                f"Matter Class: {spec.get('matter_class', 'WORKFORCE_RESTRUCTURING')} | "
                f"Band {spec.get('band', 2)} | Sponsor: {spec.get('sponsor', 'DIR-KINCAID')} | "
                f"Latest Closed Period: {spec.get('latest_closed', '2027-02')}"
            ),
            styles["doc_subtitle"],
        ),
    ]

    # Section 1: Information Set & Financial / Workforce Metrics
    story.append(Paragraph("1. Information Set & Continuity Envelope", styles["section"]))
    info_rows_raw: list[dict[str, Any]] = list(spec.get("information_rows") or [])
    info_table_rows: list[list[Any]] = []
    redacted_count = 0
    for row in info_rows_raw:
        req_circle = str(row.get("circle", "LINE_MGMT")).upper()
        ex_code = str(row.get("exemption", "BAND-2 RESTRICTED"))
        metric_label = str(row.get("label", "Metric"))
        scope_note = str(row.get("basis", "Management accrual ledger"))
        if circle_permits(viewer_circle, req_circle):
            val_cell: Any = str(row.get("value", "—"))
            note_cell: Any = scope_note
        else:
            redacted_count += 1
            val_cell = InlineRedactionCell(125.0, exemption_stamp(ex_code))
            note_cell = InlineRedactionCell(195.0, exemption_stamp(ex_code))
        info_table_rows.append([metric_label, val_cell, note_cell])

    if info_table_rows:
        story.append(
            _styled_table(
                ["Information-Set Metric", "Recorded Value", "Accounting / Policy Basis"],
                info_table_rows,
                [174.0, 140.0, 210.0],
                styles,
                brand,
            )
        )
        story.append(Spacer(1, 6))

    # Section 2: Committee Routing & Quid-Pro-Quo Conditions
    committees: list[dict[str, Any]] = list(spec.get("committees") or [])
    if committees:
        story.append(Paragraph("2. Committee Recommendations & Conditions", styles["section"]))
        c_rows: list[list[Any]] = []
        for c_item in committees:
            c_circle = str(c_item.get("circle", "BOARD_EXEC")).upper()
            c_ex = str(c_item.get("exemption", "BAND-2 RESTRICTED"))
            cond_cell: Any
            if circle_permits(viewer_circle, c_circle):
                cond_cell = str(c_item.get("condition_summary", "Standard routing"))
            else:
                redacted_count += 1
                cond_cell = InlineRedactionCell(250.0, exemption_stamp(c_ex))
            c_rows.append(
                [
                    str(c_item.get("committee", "FI")),
                    str(c_item.get("recommendation", "SPLIT")),
                    str(c_item.get("tally", "2-2")),
                    cond_cell,
                ]
            )
        story.append(
            _styled_table(
                ["Committee", "Recommendation", "Tally", "Recorded Condition / Quid-Pro-Quo"],
                c_rows,
                [76.0, 118.0, 62.0, 268.0],
                styles,
                brand,
            )
        )
        story.append(Spacer(1, 6))

    # Section 3: Director Roll-Call Table
    roll_call: list[dict[str, Any]] = list(spec.get("roll_call") or [])
    if roll_call:
        story.append(
            Paragraph(
                fmt_cell(
                    f"3. Board Roll-Call Vote — Result: {spec.get('result', 'PASSED')} "
                    f"({spec.get('tally_text', '5-3-1')} | Cultural Support Target: "
                    f"{spec.get('support_target', '6/9')} — "
                    f"{spec.get('support_result', 'PASSED_BELOW_SUPPORT_TARGET')})"
                ),
                styles["section"],
            )
        )
        rc_rows: list[list[Any]] = []
        for r in roll_call:
            r_circle = str(r.get("rationale_circle", "BOARD_EXEC")).upper()
            r_ex = str(r.get("exemption", "BAND-2 RESTRICTED"))
            if circle_permits(viewer_circle, r_circle):
                rat_cell: Any = str(r.get("rationale", "Declared rule vote"))
            else:
                redacted_count += 1
                rat_cell = InlineRedactionCell(230.0, exemption_stamp(r_ex))
            rc_rows.append(
                [
                    str(r.get("director_name", r.get("director_id", "Director"))),
                    str(r.get("seat_class", "INDEPENDENT")),
                    str(r.get("vote", "YES")),
                    rat_cell,
                ]
            )
        story.append(
            _styled_table(
                ["Director", "Seat Class", "Vote", "Declared Basis"],
                rc_rows,
                [132.0, 96.0, 56.0, 240.0],
                styles,
                brand,
            )
        )
        story.append(Spacer(1, 6))

    # Section 4: Resolutions, Assumption-of-Risk & Privileged Legal Annexes
    sections: list[dict[str, Any]] = list(spec.get("sections") or [])
    if sections:
        story.append(
            Paragraph("4. Resolutions, Assumption of Risk & Counsel Annex", styles["section"])
        )
        for sec in sections:
            heading = str(sec.get("heading", "Recorded Clause"))
            req_circle = str(sec.get("circle", "BOARD_EXEC")).upper()
            ex_code = str(sec.get("exemption", "PRIV-ATTY-CLIENT"))
            story.append(Paragraph(fmt_cell(heading), styles["body_bold"]))
            if circle_permits(viewer_circle, req_circle):
                story.append(Paragraph(fmt_cell(str(sec.get("body", ""))), styles["body"]))
            else:
                redacted_count += 1
                lines_est = int(sec.get("redacted_lines", 3))
                story.append(
                    VectorRedactionBar(
                        CONTENT_WIDTH,
                        marker=exemption_stamp(ex_code),
                        redacted_lines=lines_est,
                        section_hint=heading,
                    )
                )
            story.append(Spacer(1, 5))

    dissents: list[dict[str, Any]] = list(spec.get("dissents") or [])
    if dissents:
        story.append(
            Paragraph("5. Recorded Dissents & SH-PNC-001 Continuity Objections", styles["section"])
        )
        for d_item in dissents:
            d_dir = str(d_item.get("director", "DIR-BELL"))
            d_circle = str(d_item.get("circle", "LINE_MGMT")).upper()
            d_ex = str(d_item.get("exemption", "BAND-2 RESTRICTED"))
            if circle_permits(viewer_circle, d_circle):
                story.append(
                    Paragraph(
                        fmt_cell(
                            f"Dissent / Assumption-of-Risk Filing ({d_dir}): "
                            f"{d_item.get('text', '')}"
                        ),
                        styles["body"],
                    )
                )
            else:
                redacted_count += 1
                story.append(
                    VectorRedactionBar(
                        CONTENT_WIDTH,
                        marker=exemption_stamp(d_ex),
                        redacted_lines=2,
                        section_hint=f"Dissent ({d_dir})",
                    )
                )
            story.append(Spacer(1, 4))

    meta = _build_letterhead_pdf(
        story,
        brand=brand,
        record=rec,
        plan=plan,
        badge_label=badge_label,
        badge_bg=badge_bg,
        badge_fg=badge_fg,
        output_path=output_path,
    )
    meta["redacted_blocks"] = redacted_count
    meta["viewer_circle"] = viewer_circle
    return meta


# ---------------------------------------------------------------------------
# 1B. ESOP Trustee 409A Valuation & Repurchase Notice PDF
# ---------------------------------------------------------------------------


def render_esop_valuation_notice_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render ERISA/409A ESOP Trustee Valuation & Repurchase Installment Notice PDF."""
    _ensure_fonts_registered()
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    styles = build_styles(brand)

    valuation_date = str(spec.get("valuation_date", "2026-12-31"))
    notice_date = str(spec.get("notice_date", "2027-03-26"))
    esop_mode = str(spec.get("esop_mode", "UNLEVERAGED")).upper()
    delay_weeks = int(spec.get("appraisal_delay_weeks", 6))
    installment_years = int(spec.get("put_installment_years", 5))
    distribution_mode = str(spec.get("distribution_mode", "INSTALLMENT_5YR_PROMISSORY_PUT"))
    unit_price = str(spec.get("unit_price_usd", "4.82"))
    prior_unit_price = str(spec.get("prior_unit_price_usd", "5.40"))

    title = str(
        spec.get(
            "title",
            "ESOP Trustee 409A Annual Valuation & §401(a)(28) "
            f"Repurchase Notice ({valuation_date})",
        )
    )
    rec, plan = _make_record_and_plan(
        artifact_id=f"PDF-ESOP-409A-{valuation_date}-{esop_mode}",
        rel_path=Path(output_path).name,
        fmt="pdf",
        template_family="pdf_esop_valuation",
        title=title,
        system="pnc-history.esop_trustee_valuation",
        record_id=f"ESOP-409A-{valuation_date}",
        event_at=f"{notice_date}T16:30:00Z",
        brand_slug=brand.slug,
        control_code="SH-PNC-001",
        payload={
            "valuation_date": valuation_date,
            "esop_mode": esop_mode,
            "unit_price": unit_price,
        },
    )

    story: list[Flowable] = [
        Paragraph(
            fmt_cell(
                f"SABLE HARBOR EMPLOYEE OWNERSHIP TRUST ({esop_mode}) • "
                "ERISA / IRC §409A & §401(a)(28)"
            ),
            styles["doc_kicker"],
        ),
        Paragraph(fmt_cell(title), styles["doc_title"]),
        Paragraph(
            fmt_cell(
                "TO: All Vested & Active Plan Participants  |  FROM: Independent ESOP "
                f"Administrative Trustee & Plan Committee (Sofia Hart, Chair)  |  "
                f"ISSUED: {notice_date}"
            ),
            styles["doc_subtitle"],
        ),
    ]

    if delay_weeks > 0:
        delay_reason = str(
            spec.get(
                "delay_reason",
                f"Annual participant statements were released {delay_weeks} weeks after the "
                "standard mid-February schedule while the Independent "
                "Trustee reconciled management's "
                "revised TTM Adjusted EBITDA bridge, prior-quarter cutoff adjustments, and entity "
                "cash restrictions under the Senior Term Loan.",
            )
        )
        delay_box = Table(
            [
                [
                    Paragraph(
                        fmt_cell(
                            f"NOTICE OF {delay_weeks}-WEEK TRUSTEE APPRAISAL DELAY: {delay_reason}"
                        ),
                        styles["alert_body"],
                    )
                ]
            ],
            colWidths=[CONTENT_WIDTH],
        )
        delay_box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFBEB")),
                    ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#D97706")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(delay_box)
        story.append(Spacer(1, 6))

    # Valuation Bridge Table
    story.append(Paragraph("1. Ledger-Derived Fair Market Value Bridge", styles["section"]))
    bridge_rows: list[list[Any]] = list(
        spec.get("valuation_bridge")
        or [
            ["TTM Consolidated Revenue", "$198,440,000.00", "0.95x peer revenue weight (40%)"],
            ["TTM Adjusted EBITDA", "$18,600,000.00", "8.25x peer EBITDA weight (60%)"],
            ["Implied Enterprise Value", "$167,481,200.00", "Blended operating enterprise value"],
            [
                "Less: Gross External Debt (incl. ESOP Note)"
                if esop_mode == "LEVERAGED"
                else "Less: Gross External Debt",
                "($110,125,000.00)",
                "SHI Term Loan + ARU Facility/Leases (mirror loan eliminated)"
                if esop_mode == "LEVERAGED"
                else "SHI Term Loan + ARU Facility/Leases",
            ],
            [
                "Plus: Fungible Unrestricted Cash",
                "$24,650,000.00",
                "Excludes ring-fenced ARU restricted reserve",
            ],
            ["Implied Aggregate Equity Value", "$82,006,200.00", "Above liquidation cash floor"],
            [
                "Allocated Vested + Suspense Units",
                f"{spec.get('allocated_vested_units', '12,500,000')} / "
                + str(
                    spec.get(
                        "unallocated_suspense_units",
                        "4,500,000" if esop_mode == "LEVERAGED" else "0",
                    )
                ),
                f"Mode: {esop_mode} (100,000,000 total company units)",
            ],
            [
                "Determined Per-Unit FMV",
                f"${unit_price} / unit",
                f"Prior determination: ${prior_unit_price} / unit",
            ],
        ]
    )
    story.append(
        _styled_table(
            ["Valuation Component", "Amount / Metric", "Trustee Methodology & Ledger Anchor"],
            bridge_rows,
            [176.0, 122.0, 226.0],
            styles,
            brand,
        )
    )
    story.append(Spacer(1, 6))

    # Leveraged Suspense Release Schedule (when LEVERAGED)
    if esop_mode == "LEVERAGED":
        story.append(
            Paragraph(
                "2. Leveraged ESOP Acquisition Loan & Suspense-Unit "
                "Release (ERISA §54.4975-7(b)(8))",
                styles["section"],
            )
        )
        susp_rows = list(
            spec.get("suspense_schedule")
            or [
                ["2027", "$2,400,000.00", "$1,080,000.00", "900,000 units", "3,600,000 units"],
                ["2028", "$2,400,000.00", "$912,000.00", "900,000 units", "2,700,000 units"],
                ["2029", "$2,400,000.00", "$744,000.00", "900,000 units", "1,800,000 units"],
            ]
        )
        story.append(
            _styled_table(
                [
                    "Plan Year",
                    "External Principal",
                    "External Interest",
                    "Units Released",
                    "Remaining Suspense",
                ],
                susp_rows,
                [74.0, 114.0, 112.0, 112.0, 112.0],
                styles,
                brand,
            )
        )
        story.append(Spacer(1, 6))

    # Section: ERISA §401(a)(28) Put-Option Modification (Lump-Sum -> 5-Yr Installment)
    sec_num = "3" if esop_mode == "LEVERAGED" else "2"
    story.append(
        Paragraph(
            f"{sec_num}. Repurchase Obligation & IRC §401(a)(28) Put-Option Modification",
            styles["section"],
        )
    )
    put_text = str(
        spec.get(
            "repurchase_policy_notice",
            f"Pursuant to Plan Document §9.4 and IRC §409(h)(5), effective {notice_date}, "
            "the Plan Committee and Board Finance & Investment Committee have modified the "
            "form of repurchase distributions for departing, retiring, and §401(a)(28) "
            f"diversifying participants from single lump-sum cash payouts to "
            f"{installment_years}-year substantially equal annual installment promissory put "
            f"notes ({distribution_mode}), backed by adequate security and bearing stated "
            "AFR+175 bps interest, to preserve consolidated operating liquidity.",
        )
    )
    story.append(Paragraph(fmt_cell(put_text), styles["body"]))
    story.append(Spacer(1, 4))

    put_rows = list(
        spec.get("put_schedule")
        or [
            [
                "2027 Matured & Diversifying Puts",
                "640,000 units",
                "$3,084,800.00",
                "$616,960.00",
                "$2,150,000.00",
            ],
            [
                "2028 Projected Cohort Puts",
                "710,000 units",
                "$3,422,200.00",
                "$1,301,400.00",
                "$1,900,000.00",
            ],
            [
                "2029 Projected Cohort Puts",
                "790,000 units",
                "$3,807,800.00",
                "$2,062,960.00",
                "$1,750,000.00",
            ],
        ]
    )
    story.append(
        _styled_table(
            [
                "Tranche",
                "Vested Units",
                "Gross Liability",
                f"{installment_years}-Yr Annual Cash",
                "ESOP Cash Reserve",
            ],
            put_rows,
            [144.0, 86.0, 98.0, 98.0, 98.0],
            styles,
            brand,
        )
    )

    return _build_letterhead_pdf(
        story,
        brand=brand,
        record=rec,
        plan=plan,
        badge_label=f"ERISA TRUSTEE NOTICE • {esop_mode}",
        badge_bg="#EFF6FF",
        badge_fg="#1E40AF",
        output_path=output_path,
    )


# ---------------------------------------------------------------------------
# 1C. 16:9 Dark-Title All-Hands & F&I Slide-Deck PDFs (BRAND_STANDARDS.md §7)
# ---------------------------------------------------------------------------


def render_slide_deck_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render a 16:9 presentation slide deck PDF per BRAND_STANDARDS.md §7.

    Slide 1 uses Reverse Field ``#101419`` + ``logo_dark_path`` reverse horizontal lockup;
    body slides use Paper ``#F4F1EA`` + unit-specific ``BrandSpec`` lockup, vector burn/headroom
    bar chart, and moderated All-Hands / F&I Q&A queue slide with circle-gated redactions.
    """
    _ensure_fonts_registered()
    master_brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    unit_brand = get_brand(spec.get("unit_brand_slug", master_brand.slug))
    viewer_circle = str(spec.get("viewer_circle", "ALL_STAFF")).upper()
    deck_title = sanitize_text(
        str(spec.get("title", "Q1 2027 All-Hands Operating & Continuity Briefing"))
    )
    subtitle = sanitize_text(
        str(spec.get("subtitle", "Sacramento HQ & Wyoming Field Broadcast • Live Town Hall"))
    )
    deck_date = sanitize_text(str(spec.get("date", "2027-03-18")))
    presenters = sanitize_text(
        str(
            spec.get(
                "presenters",
                "Daniel Mercer (CEO) • Adrian Lowe (CFO) • Sofia Hart (Head of People & Culture)",
            )
        )
    )

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(SLIDE_WIDTH, SLIDE_HEIGHT), invariant=1)
    c.setTitle(deck_title[:120])
    c.setAuthor("Sable Harbor Presentation Studio")
    c.setCreator("tools.evidence_universe.workforce_renderers")

    res_master = _resolved_logo_brand(master_brand)
    res_unit = _resolved_logo_brand(unit_brand)
    dark_logo_bytes, dl_w, dl_h = _get_cached_logo_png(res_master.logo_dark_path, max_px=(480, 120))
    unit_logo_bytes, ul_w, ul_h = _get_cached_logo_png(res_unit.logo_light_path, max_px=(380, 96))

    # --- SLIDE 1: Dark Reverse-Field Title Slide (BRAND_STANDARDS.md §7) ---
    c.saveState()
    c.setFillColor(colors.HexColor("#101419"))
    c.rect(0, 0, SLIDE_WIDTH, SLIDE_HEIGHT, stroke=0, fill=1)
    # Explicit geometric seam strata (no gradients, no clip art)
    c.setFillColor(colors.HexColor(master_brand.accent_hex))
    c.rect(0, 0, 14.0, SLIDE_HEIGHT, stroke=0, fill=1)
    c.rect(56.0, 214.0, 132.0, 4.0, stroke=0, fill=1)
    c.setStrokeColor(colors.HexColor("#27303B"))
    c.setLineWidth(1.0)
    c.line(56.0, 82.0, SLIDE_WIDTH - 56.0, 82.0)

    dw, dh = _fit_box(dl_w, dl_h, 240.0, 56.0)
    c.drawImage(
        ImageReader(io.BytesIO(dark_logo_bytes)),
        56.0,
        SLIDE_HEIGHT - 96.0,
        width=dw,
        height=dh,
        preserveAspectRatio=True,
        mask="auto",
    )

    c.setFont("AdwaitaMono-Bold", 10.5)
    c.setFillColor(colors.HexColor(master_brand.accent_hex))
    c.drawRightString(
        SLIDE_WIDTH - 56.0, SLIDE_HEIGHT - 68.0, f"{deck_date}  |  VIEW: {viewer_circle}"
    )

    c.setFont("NotoSans-Bold", 28.0)
    c.setFillColor(colors.HexColor("#F7F5EF"))
    c.drawString(56.0, 312.0, _truncate_to_width(deck_title, "NotoSans-Bold", 28.0, 840.0))

    c.setFont("NotoSans", 15.0)
    c.setFillColor(colors.HexColor("#CBD5E1"))
    c.drawString(56.0, 276.0, _truncate_to_width(subtitle, "NotoSans", 15.0, 840.0))

    c.setFont("NotoSans-Bold", 12.0)
    c.setFillColor(colors.HexColor("#F7F5EF"))
    c.drawString(56.0, 178.0, _truncate_to_width(presenters, "NotoSans-Bold", 12.0, 840.0))

    c.setFont("AdwaitaMono", 9.5)
    c.setFillColor(colors.HexColor("#747A80"))
    c.drawString(
        56.0,
        52.0,
        "Governing Proposition: Encounter variation, represent it accurately, choose consciously.",
    )
    c.drawRightString(SLIDE_WIDTH - 56.0, 52.0, "Slide 1 of 4")
    c.restoreState()
    c.showPage()

    def _draw_light_slide_chrome(
        slide_no: int,
        kicker: str,
        heading: str,
        brand_for_slide: BrandSpec,
        logo_tup: tuple[bytes, int, int],
    ) -> None:
        c.setFillColor(colors.HexColor("#F4F1EA"))
        c.rect(0, 0, SLIDE_WIDTH, SLIDE_HEIGHT, stroke=0, fill=1)
        c.setFillColor(colors.HexColor(brand_for_slide.primary_hex))
        c.rect(0, SLIDE_HEIGHT - 8.0, SLIDE_WIDTH, 8.0, stroke=0, fill=1)

        lb, lw, lh = logo_tup
        sw, sh = _fit_box(lw, lh, 155.0, 36.0)
        c.drawImage(
            ImageReader(io.BytesIO(lb)),
            SLIDE_WIDTH - 48.0 - sw,
            SLIDE_HEIGHT - 56.0,
            width=sw,
            height=sh,
            preserveAspectRatio=True,
            mask="auto",
        )
        c.setFont("AdwaitaMono-Bold", 9.5)
        c.setFillColor(colors.HexColor(brand_for_slide.accent_hex))
        c.drawString(48.0, SLIDE_HEIGHT - 36.0, sanitize_text(kicker))
        c.setFont("NotoSans-Bold", 20.0)
        c.setFillColor(colors.HexColor("#101214"))
        c.drawString(
            48.0,
            SLIDE_HEIGHT - 62.0,
            _truncate_to_width(sanitize_text(heading), "NotoSans-Bold", 20.0, 680.0),
        )
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.setLineWidth(0.8)
        c.line(48.0, SLIDE_HEIGHT - 74.0, SLIDE_WIDTH - 48.0, SLIDE_HEIGHT - 74.0)
        c.line(48.0, 42.0, SLIDE_WIDTH - 48.0, 42.0)
        c.setFont("NotoSans", 8.5)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(
            48.0, 24.0, f"{brand_for_slide.display_name}  |  {deck_date}  |  {viewer_circle}"
        )
        c.drawRightString(SLIDE_WIDTH - 48.0, 24.0, f"Slide {slide_no} of 4")

    # --- SLIDE 2: Burn, Trapped Cash & Capex Headroom Vector Chart ---
    c.saveState()
    _draw_light_slide_chrome(
        2,
        "CAPITAL DISCIPLINE & LIQUIDITY ENVELOPE",
        str(
            spec.get(
                "chart_heading", "Cash Position, Ring-Fenced Buffers & Phase 2b Capex Pacing ($M)"
            )
        ),
        master_brand,
        (unit_logo_bytes, ul_w, ul_h),
    )

    chart_bars: list[dict[str, Any]] = list(
        spec.get("chart_bars")
        or [
            {
                "label": "Consol. Cash",
                "value_m": 31.4,
                "color": master_brand.primary_hex,
                "note": "$31.4M",
            },
            {"label": "SHI Fungible", "value_m": 19.2, "color": "#2E6F96", "note": "$19.2M"},
            {
                "label": "ARU Ring-Fenced",
                "value_m": 12.2,
                "color": "#315F4D",
                "note": "$12.2M (Restricted)",
            },
            {"label": "Continuity Res.", "value_m": 3.5, "color": "#C38B1F", "note": "$3.5M"},
            {
                "label": "Sac P2b Capex",
                "value_m": 0.0,
                "color": "#C45124",
                "note": "PAUSED / GATED",
            },
        ]
    )
    covenant_line_m = float(spec.get("covenant_threshold_m", 25.0))
    max_m = max([covenant_line_m * 1.35] + [float(b.get("value_m", 0.0)) * 1.2 for b in chart_bars])

    # Chart card
    chart_x, chart_y, chart_w, chart_h = 48.0, 74.0, 540.0, 366.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(chart_x, chart_y, chart_w, chart_h, stroke=1, fill=1)

    plot_x = chart_x + 54.0
    plot_y = chart_y + 56.0
    plot_w = chart_w - 80.0
    plot_h = chart_h - 104.0

    # Grid lines
    for step_i in range(5):
        gy = plot_y + (plot_h * step_i / 4.0)
        gval = max_m * step_i / 4.0
        c.setStrokeColor(colors.HexColor("#E2E8F0"))
        c.setLineWidth(0.6)
        c.line(plot_x, gy, plot_x + plot_w, gy)
        c.setFont("AdwaitaMono", 8.0)
        c.setFillColor(colors.HexColor("#64748B"))
        c.drawRightString(plot_x - 8.0, gy - 3.0, f"${gval:0.0f}M")

    # Bars
    n_bars = max(1, len(chart_bars))
    slot_w = plot_w / n_bars
    bar_w = min(56.0, slot_w * 0.58)
    for idx, bar in enumerate(chart_bars):
        val_m = max(0.0, float(bar.get("value_m", 0.0)))
        bh = (val_m / max_m) * plot_h if max_m > 0 else 0.0
        bx = plot_x + idx * slot_w + (slot_w - bar_w) / 2.0
        c.setFillColor(colors.HexColor(str(bar.get("color", master_brand.primary_hex))))
        c.rect(bx, plot_y, bar_w, max(3.0, bh), stroke=0, fill=1)
        c.setFont("AdwaitaMono-Bold", 8.2)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawCentredString(
            bx + bar_w / 2.0,
            plot_y + max(3.0, bh) + 7.0,
            sanitize_text(str(bar.get("note", f"${val_m:0.1f}M"))),
        )
        c.setFont("NotoSans-Bold", 8.5)
        c.setFillColor(colors.HexColor("#334155"))
        c.drawCentredString(
            bx + bar_w / 2.0, plot_y - 16.0, sanitize_text(str(bar.get("label", "")))
        )

    # Covenant dashed threshold line
    cov_y = plot_y + (covenant_line_m / max_m) * plot_h
    c.saveState()
    c.setStrokeColor(colors.HexColor("#B91C1C"))
    c.setLineWidth(1.3)
    c.setDash(5, 3)
    c.line(plot_x, cov_y, plot_x + plot_w, cov_y)
    c.setFont("AdwaitaMono-Bold", 8.0)
    c.setFillColor(colors.HexColor("#B91C1C"))
    c.drawRightString(plot_x + plot_w, cov_y + 5.0, f"Min Cash Covenant (${covenant_line_m:0.1f}M)")
    c.restoreState()

    # Right commentary card (with optional Band-2 redaction!)
    rx, ry, rw, rh = 608.0, 74.0, 304.0, 366.0
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.rect(rx, ry, rw, rh, stroke=1, fill=1)
    c.setFont("NotoSans-Bold", 12.0)
    c.setFillColor(colors.HexColor(master_brand.primary_hex))
    c.drawString(rx + 16.0, ry + rh - 28.0, "Operating & Capital Takeaways")

    takeaways: list[dict[str, Any]] = list(
        spec.get("chart_takeaways")
        or [
            {
                "text": "Sacramento Phase 2b courtyard & lab buildout "
                "re-sequenced behind Q3 delivery milestones.",
                "circle": "ALL_STAFF",
            },
            {
                "text": "Discretionary cloud sandboxes, non-billable travel, and "
                "open backfills routed through central finance review.",
                "circle": "ALL_STAFF",
            },
            {
                "text": "Restricted Note: ARU upstream dividend blocked without "
                "lender consent; Q3 payroll takeout required if attrition "
                "stays <7%.",
                "circle": "BOARD_EXEC",
                "exemption": "BAND-2 RESTRICTED",
            },
        ]
    )
    ty = ry + rh - 54.0
    for item in takeaways:
        req_c = str(item.get("circle", "ALL_STAFF")).upper()
        if circle_permits(viewer_circle, req_c):
            c.setFillColor(colors.HexColor(master_brand.accent_hex))
            c.rect(rx + 16.0, ty - 2.0, 5.0, 5.0, stroke=0, fill=1)
            c.setFont("NotoSans", 9.5)
            c.setFillColor(colors.HexColor("#1E293B"))
            words = sanitize_text(str(item.get("text", ""))).split()
            line_acc = ""
            for w in words:
                cand = w if not line_acc else f"{line_acc} {w}"
                if pdfmetrics.stringWidth(cand, "NotoSans", 9.5) <= rw - 42.0:
                    line_acc = cand
                else:
                    c.drawString(rx + 27.0, ty, line_acc)
                    ty -= 13.5
                    line_acc = w
            if line_acc:
                c.drawString(rx + 27.0, ty, line_acc)
                ty -= 20.0
        else:
            stamp = exemption_stamp(item.get("exemption", "BAND-2 RESTRICTED"))
            c.setFillColor(colors.HexColor("#090D16"))
            c.rect(rx + 16.0, ty - 14.0, rw - 32.0, 24.0, stroke=0, fill=1)
            c.setFont("AdwaitaMono-Bold", 7.2)
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.drawString(
                rx + 22.0, ty - 5.0, _truncate_to_width(stamp, "AdwaitaMono-Bold", 7.2, rw - 44.0)
            )
            ty -= 34.0
    c.restoreState()
    c.showPage()

    # --- SLIDE 3: Unit Utilization & SH-PNC-001 Doctrinal Posture ---
    c.saveState()
    _draw_light_slide_chrome(
        3,
        f"UNIT SPOTLIGHT • {unit_brand.display_name.upper()}",
        str(spec.get("unit_heading", "Delivery Utilization, Reviewer Load & Continuity Doctrine")),
        unit_brand,
        (unit_logo_bytes, ul_w, ul_h),
    )
    doctrine_quote = sanitize_text(
        str(
            spec.get(
                "doctrine_statement",
                "SH-PNC-001 Clarification: Our continuity commitment "
                "protects core delivery capabilities "
                "and active client-facing functions—earning the right to "
                "invest rather than preserving "
                "static legacy role boundaries.",
            )
        )
    )
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor(unit_brand.accent_hex))
    c.setLineWidth(1.2)
    c.rect(48.0, 352.0, SLIDE_WIDTH - 96.0, 78.0, stroke=1, fill=1)
    c.setFont("NotoSans-Bold", 10.5)
    c.setFillColor(colors.HexColor(unit_brand.primary_hex))
    c.drawString(64.0, 408.0, "OPERATING DOCTRINE & RESOURCE ALLOCATION")
    c.setFont("NotoSans-Italic", 10.5)
    c.setFillColor(colors.HexColor("#1E293B"))
    c.drawString(
        64.0,
        384.0,
        _truncate_to_width(doctrine_quote, "NotoSans-Italic", 10.5, SLIDE_WIDTH - 128.0),
    )
    if len(doctrine_quote) > 105:
        c.drawString(
            64.0,
            368.0,
            _truncate_to_width(
                doctrine_quote[105:].lstrip(), "NotoSans-Italic", 10.5, SLIDE_WIDTH - 128.0
            ),
        )

    unit_rows: list[tuple[str, str, str, str]] = list(
        spec.get("unit_metrics")
        or [
            (
                "Atlas Meridian",
                "91.0% Util",
                "82.4% Realization",
                "Reviewer queue 1.34x (Elevated)",
            ),
            ("Foundry Field", "87.5% Util", "89.0% Realization", "Backfills gated on Q3 renewals"),
            ("Willow", "64.0% Util", "71.0% Realization", "2 leads transferred to Atlas platform"),
            (
                "ARU / BS&T Rail",
                "93.0% Util",
                "94.5% Realization",
                "CBA seniority billets unchanged",
            ),
        ]
    )
    uy = 312.0
    c.setFillColor(colors.HexColor(unit_brand.primary_hex))
    c.rect(48.0, uy, SLIDE_WIDTH - 96.0, 26.0, stroke=0, fill=1)
    c.setFont("NotoSans-Bold", 9.5)
    c.setFillColor(colors.white)
    cols_x = [60.0, 260.0, 420.0, 600.0]
    for cx, hdr in zip(
        cols_x,
        ("Business Unit", "Chargeable Util.", "Fee Realization", "Staffing & Coverage Note"),
        strict=True,
    ):
        c.drawString(cx, uy + 8.0, hdr)
    for r_i, (u_name, u_util, u_real, u_note) in enumerate(unit_rows[:6]):
        ry_row = uy - (r_i + 1) * 36.0
        c.setFillColor(colors.white if r_i % 2 == 0 else colors.HexColor("#F8FAFC"))
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(48.0, ry_row, SLIDE_WIDTH - 96.0, 36.0, stroke=1, fill=1)
        c.setFont("NotoSans-Bold", 10.0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(cols_x[0], ry_row + 13.0, sanitize_text(str(u_name)))
        c.setFont("AdwaitaMono", 9.5)
        c.drawString(cols_x[1], ry_row + 13.0, sanitize_text(str(u_util)))
        c.drawString(cols_x[2], ry_row + 13.0, sanitize_text(str(u_real)))
        c.setFont("NotoSans", 9.5)
        c.drawString(
            cols_x[3],
            ry_row + 13.0,
            _truncate_to_width(sanitize_text(str(u_note)), "NotoSans", 9.5, 295.0),
        )
    c.restoreState()
    c.showPage()

    # --- SLIDE 4: Curated / Moderated Q&A Queue Slide ---
    c.saveState()
    _draw_light_slide_chrome(
        4,
        "MODERATED PARTICIPANT Q&A",
        str(spec.get("qa_heading", "Submitted Town-Hall Questions (Bundled by People & Culture)")),
        master_brand,
        (unit_logo_bytes, ul_w, ul_h),
    )
    qa_items: list[dict[str, str]] = list(
        spec.get("curated_qa")
        or [
            {
                "q": "Q1 (Bundled — Facilities & Growth): Why did contractors "
                "pack up the Phase 2 courtyard boards?",
                "a": "A (Adrian Lowe): We are pacing Phase 2b capex behind "
                "commercial milestones so working capital stays focused "
                "on client delivery.",
            },
            {
                "q": "Q2 (Bundled — Merit & ESOP): Why is the merit cycle "
                "shifting 60 days and ESOP statements arriving late?",
                "a": "A (Sofia Hart): Aligning merit reviews to the mid-year "
                "fiscal calendar gives cleaner visibility; the Trustee is "
                "finalizing the EBITDA bridge.",
            },
            {
                "q": "Q3 (Bundled — Hiring): Are open engineering and delivery "
                "requisitions frozen?",
                "a": "A (Daniel Mercer): Critical client-backed roles remain "
                "eligible; we are reviewing backfill timing case-by-case.",
            },
        ]
    )
    qy = 382.0
    for item in qa_items[:3]:
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#CBD5E1"))
        c.rect(48.0, qy - 68.0, SLIDE_WIDTH - 96.0, 82.0, stroke=1, fill=1)
        c.setFillColor(colors.HexColor(master_brand.accent_hex))
        c.rect(48.0, qy - 68.0, 6.0, 82.0, stroke=0, fill=1)
        c.setFont("NotoSans-Bold", 10.0)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.drawString(
            66.0,
            qy - 8.0,
            _truncate_to_width(
                sanitize_text(item.get("q", "")), "NotoSans-Bold", 10.0, SLIDE_WIDTH - 130.0
            ),
        )
        c.setFont("NotoSans", 9.5)
        c.setFillColor(colors.HexColor("#334155"))
        ans = sanitize_text(item.get("a", ""))
        c.drawString(66.0, qy - 30.0, _truncate_to_width(ans, "NotoSans", 9.5, SLIDE_WIDTH - 130.0))
        if len(ans) > 112:
            c.drawString(
                66.0,
                qy - 46.0,
                _truncate_to_width(ans[112:].lstrip(), "NotoSans", 9.5, SLIDE_WIDTH - 130.0),
            )
        qy -= 96.0

    unanswered_count = int(spec.get("unanswered_queue_count", 11))
    c.setFillColor(colors.HexColor("#FEF3C7"))
    c.setStrokeColor(colors.HexColor("#D97706"))
    c.rect(48.0, 56.0, SLIDE_WIDTH - 96.0, 32.0, stroke=1, fill=1)
    c.setFont("AdwaitaMono-Bold", 9.0)
    c.setFillColor(colors.HexColor("#92400E"))
    c.drawString(
        62.0,
        68.0,
        "MODERATOR TELEMETRY: Broadcast concluded at scheduled hard stop with "
        f"{unanswered_count} upvoted queue items open.",
    )
    c.restoreState()
    c.showPage()

    c.save()
    pdf_bytes = buf.getvalue()
    atomic_write_bytes(Path(output_path), pdf_bytes)
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(pdf_bytes),
        "bytes": len(pdf_bytes),
        "media_type": "application/pdf",
        "page_size_pt": [SLIDE_WIDTH, SLIDE_HEIGHT],
        "slides": 4,
    }


# ---------------------------------------------------------------------------
# 1D. 200-DPI Scan-Textured, 0.4°-Deskewed Signed Waivers, Charters & Filings
# ---------------------------------------------------------------------------


def _draw_wet_signature(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    signer_name: str,
    ink_rgb: tuple[int, int, int] = (18, 44, 112),
) -> None:
    """Draw a deterministic fountain-pen cursive signature curve seeded by signer name."""
    rng = random.Random(f"wet-sig:{signer_name}")
    pts: list[tuple[int, int]] = []
    cx = x
    for idx, ch in enumerate(signer_name):
        amp = 22 if idx == 0 or ch.isupper() else 9
        freq = 0.55 + (ord(ch) % 7) * 0.08
        for step in range(5):
            px = cx + step * 4
            py = y - int(math.sin(step * freq + idx) * amp + rng.uniform(-2.2, 2.2))
            pts.append((px, py))
        cx += 17 if ch != " " else 12
        if cx > x + 390:
            break
    if len(pts) >= 2:
        draw.line(pts, fill=ink_rgb, width=3)
        # Flourish underline
        draw.line([(x - 4, y + 10), (min(cx + 18, x + 400), y + 4)], fill=ink_rgb, width=2)


def _draw_received_stamp(
    img: Image.Image,
    stamp_title: str,
    stamp_sub: str,
    x: int,
    y: int,
) -> None:
    """Composite an angled rubber-ink RECEIVED / BOARD PORTAL stamp onto ``img``."""
    f_paths = resolve_font_paths()
    f_big = ImageFont.truetype(str(f_paths["mono_bold"]), size=24)
    f_sm = ImageFont.truetype(str(f_paths["mono_bold"]), size=15)

    stamp = Image.new("RGBA", (470, 146), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(stamp)
    crimson = (158, 28, 32, 205)
    sdraw.rounded_rectangle([6, 6, 464, 140], radius=10, outline=crimson, width=5)
    sdraw.rounded_rectangle([14, 14, 456, 132], radius=6, outline=crimson, width=2)
    sdraw.text((28, 28), sanitize_text(stamp_title)[:32], font=f_big, fill=crimson)
    sdraw.text((28, 66), sanitize_text(stamp_sub)[:44], font=f_sm, fill=crimson)
    sdraw.text((28, 94), "DOCKETED • SABLE HARBOR CORP. SEC.", font=f_sm, fill=crimson)

    rotated = stamp.rotate(5.5, expand=True, resample=Image.Resampling.BICUBIC)
    img.paste(rotated, (x, y), rotated)


def render_scanned_document_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render a 200-DPI scan-textured, 0.4°-deskewed signed waiver/charter/WARN/BDC PDF.

    Supports ``doc_kind`` in:
    - ``LENDER_WAIVER`` (signed lender waiver / covenant cure amendment)
    - ``CONTINUITY_CHARTER`` (``SH-PNC-001`` Continuity Review Charter / Assumption of Risk)
    - ``BDC_SCHEDULE_OF_INVESTMENTS`` (public BDC SOI fair-value mark filing extract)
    - ``CAL_WARN_NOTICE`` / ``WARN_NOTICE`` / ``WY_GRANT_NOTICE`` (jurisdictional labor notices)

    Withheld sections exceeding ``viewer_circle`` are discarded BEFORE drawing and replaced with
    opaque black vector/raster redaction bars; an aligned non-redacted text layer is written so
    ``pymupdf`` text extraction sees every permitted clause and zero withheld secrets.
    """
    _ensure_fonts_registered()
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    viewer_circle = str(spec.get("viewer_circle", "BOARD_EXEC")).upper()
    doc_kind = str(spec.get("doc_kind", "LENDER_WAIVER")).upper()
    doc_id = sanitize_text(str(spec.get("doc_id", f"{doc_kind}-2027-01")))
    doc_date = sanitize_text(str(spec.get("date", "2027-03-22")))
    deskew_deg = float(spec.get("deskew_deg", DEFAULT_DESKEW_DEG))
    stamp_title = str(spec.get("stamp_title", "RECEIVED / BOARD PORTAL"))
    stamp_sub = str(spec.get("stamp_subtitle", f"UTC {doc_date} • {doc_id}"))
    title = sanitize_text(
        str(spec.get("title", f"Executed {doc_kind.replace('_', ' ').title()} — {doc_id}"))
    )

    f_paths = resolve_font_paths()
    f_h1 = ImageFont.truetype(str(f_paths["sans_bold"]), size=34)
    f_kicker = ImageFont.truetype(str(f_paths["mono_bold"]), size=20)
    f_sec = ImageFont.truetype(str(f_paths["sans_bold"]), size=24)
    f_body = ImageFont.truetype(str(f_paths["sans"]), size=21)
    f_mono = ImageFont.truetype(str(f_paths["mono"]), size=19)
    f_mono_b = ImageFont.truetype(str(f_paths["mono_bold"]), size=19)

    scan_img = Image.new("RGB", (SCAN_WIDTH_PX, SCAN_HEIGHT_PX), (249, 247, 241))
    draw = ImageDraw.Draw(scan_img)

    # Branded letterhead on 200-DPI canvas
    res_brand = _resolved_logo_brand(brand)
    with Image.open(res_brand.logo_light_path) as raw_logo:
        logo_rgba = raw_logo.convert("RGBA")
        lw, lh = _fit_box(logo_rgba.width, logo_rgba.height, 420.0, 96.0)
        logo_resized = logo_rgba.resize((int(lw), int(lh)), Image.Resampling.LANCZOS)
    scan_img.paste(logo_resized, (120, 104), logo_resized)

    _draw_received_stamp(scan_img, stamp_title, stamp_sub, SCAN_WIDTH_PX - 590, 88)

    draw.line([120, 236, SCAN_WIDTH_PX - 120, 236], fill=(30, 58, 95), width=4)

    searchable_lines: list[tuple[float, str]] = []

    def _record_searchable(px_y: int, line_text: str) -> None:
        # Convert 200-DPI pixel y (top-down) to 72-pt PDF coordinate (bottom-up)
        pdf_y = PAGE_HEIGHT - (px_y / SCAN_DPI) * 72.0
        searchable_lines.append(
            (max(24.0, min(PAGE_HEIGHT - 24.0, pdf_y)), sanitize_text(line_text))
        )

    cy = 268
    kicker_txt = sanitize_text(
        str(spec.get("kicker", f"{brand.display_name.upper()} • {doc_kind} • {doc_id}"))
    )
    draw_clipped_text(draw, (120, cy), kicker_txt, f_kicker, (180, 72, 32), SCAN_WIDTH_PX - 240)
    _record_searchable(cy, kicker_txt)
    cy += 38

    for tline in wrap_text_lines(title, f_h1, SCAN_WIDTH_PX - 240, max_lines=2):
        draw.text((120, cy), tline, font=f_h1, fill=(16, 24, 38))
        _record_searchable(cy, tline)
        cy += 44

    meta_line = sanitize_text(
        f"Effective Date: {doc_date}  |  Instrument / Charter Ref: "
        f"{spec.get('reference', 'SH-PNC-001 / SHI_TERM_LOAN')}  |  "
        f"Jurisdiction: {spec.get('jurisdiction', 'CA / WY')}"
    )
    draw_clipped_text(draw, (120, cy), meta_line, f_mono, (71, 85, 105), SCAN_WIDTH_PX - 240)
    _record_searchable(cy, meta_line)
    cy += 46

    clauses: list[dict[str, Any]] = list(
        spec.get("clauses")
        or [
            {
                "heading": "1. Covenant Waiver & Minimum Liquidity Condition",
                "body": "Lender High Plains Infrastructure Credit, LLC hereby "
                "grants a limited 90-day waiver of the $25,000,000 "
                "Minimum Consolidated Cash covenant subject to execution "
                "of the Q2 Operating Cost Takeout Schedule.",
                "circle": "LINE_MGMT",
            },
            {
                "heading": "2. SH-PNC-001 Continuity Review & Assumption of Risk",
                "body": "Chartered Continuity Review invoked prior to involuntary "
                "cohort reductions; ARU upstream cash transfers remain "
                "ring-fenced pending quarterly DSCR certification.",
                "circle": "LINE_MGMT",
            },
        ]
    )

    redacted_blocks = 0
    for clause in clauses:
        if cy > SCAN_HEIGHT_PX - 430:
            break
        heading = sanitize_text(str(clause.get("heading", "Clause")))
        req_circle = str(clause.get("circle", "PUBLIC")).upper()
        ex_code = str(clause.get("exemption", "PRIV-ATTY-CLIENT"))

        draw_clipped_text(draw, (120, cy), heading, f_sec, (24, 44, 72), SCAN_WIDTH_PX - 240)
        _record_searchable(cy, heading)
        cy += 34

        if circle_permits(viewer_circle, req_circle):
            body = sanitize_text(str(clause.get("body", "")))
            for bline in wrap_text_lines(body, f_body, SCAN_WIDTH_PX - 240, max_lines=6):
                draw.text((120, cy), bline, font=f_body, fill=(28, 35, 45))
                _record_searchable(cy, bline)
                cy += 29
            cy += 18
        else:
            # True redaction: secret text is NEVER drawn onto scan_img OR searchable_lines!
            redacted_blocks += 1
            stamp = exemption_stamp(ex_code)
            draw.rectangle([120, cy, SCAN_WIDTH_PX - 120, cy + 38], fill=(12, 16, 23))
            draw_clipped_text(
                draw,
                (136, cy + 8),
                f"{stamp}  //  {heading}",
                f_mono_b,
                (248, 250, 252),
                SCAN_WIDTH_PX - 272,
            )
            draw.rectangle([120, cy + 46, SCAN_WIDTH_PX - 310, cy + 74], fill=(12, 16, 23))
            _record_searchable(cy + 14, stamp)
            cy += 94

    # Signatures block at bottom of scanned sheet
    sig_y = max(cy + 36, SCAN_HEIGHT_PX - 360)
    draw.line([120, sig_y - 18, SCAN_WIDTH_PX - 120, sig_y - 18], fill=(148, 163, 184), width=2)
    signers: list[dict[str, str]] = list(
        spec.get("signers")
        or [
            {
                "name": "Adrian Lowe",
                "title": "Chief Financial Officer, Sable Harbor, LLC",
                "date": doc_date,
            },
            {
                "name": "Nora Ashcombe",
                "title": "President & COO, American Resource Utility",
                "date": doc_date,
            },
        ]
    )
    for idx, signer in enumerate(signers[:2]):
        sx = 120 + idx * 740
        sname = sanitize_text(str(signer.get("name", "Authorized Signatory")))
        stitle = sanitize_text(str(signer.get("title", "Officer")))
        sdate = sanitize_text(str(signer.get("date", doc_date)))
        _draw_wet_signature(draw, sx + 12, sig_y + 46, sname)
        draw.line([sx, sig_y + 72, sx + 640, sig_y + 72], fill=(51, 65, 85), width=2)
        draw_clipped_text(draw, (sx, sig_y + 82), f"{sname} — {stitle}", f_body, (15, 23, 42), 640)
        draw_clipped_text(draw, (sx, sig_y + 112), f"Executed: {sdate}", f_mono, (71, 85, 105), 640)
        _record_searchable(sig_y + 82, f"Signed: {sname} ({stitle}) on {sdate}")

    footer_scan = sanitize_text(
        f"SCAN ARCHIVE 200-DPI • DESKEW +{deskew_deg:.1f} DEG • {stamp_title} • {doc_id}"
    )
    draw_clipped_text(
        draw, (120, SCAN_HEIGHT_PX - 86), footer_scan, f_mono, (100, 116, 139), SCAN_WIDTH_PX - 240
    )
    _record_searchable(SCAN_HEIGHT_PX - 86, footer_scan)

    scanned_final = _apply_deterministic_scan_grain_and_deskew(
        scan_img, seed_key=f"{doc_id}:{viewer_circle}", deskew_deg=deskew_deg
    )
    png_buf = io.BytesIO()
    scanned_final.save(png_buf, format="PNG", compress_level=6, optimize=False)
    png_bytes = png_buf.getvalue()

    pdf_buf = io.BytesIO()
    c = canvas.Canvas(pdf_buf, pagesize=letter, invariant=1)
    c.setTitle(title[:120])
    c.setAuthor("Sable Harbor Board Portal Scanner")
    c.setCreator("tools.evidence_universe.workforce_renderers")

    # Write invisible OCR-equivalent text layer BEFORE the full-page 200-DPI scan image
    # (strictly containing only non-redacted lines!).
    c.saveState()
    txt_obj = c.beginText()
    txt_obj.setTextRenderMode(3)  # PDF invisible text mode (OCR layer)
    txt_obj.setFont("NotoSans", 8.0)
    for py, sline in searchable_lines:
        txt_obj.setTextOrigin(LEFT_MARGIN, py)
        txt_obj.textLine(sline)
    c.drawText(txt_obj)
    c.restoreState()

    c.drawImage(
        ImageReader(io.BytesIO(png_bytes)),
        0.0,
        0.0,
        width=PAGE_WIDTH,
        height=PAGE_HEIGHT,
        preserveAspectRatio=False,
    )
    c.showPage()
    c.save()

    pdf_bytes = pdf_buf.getvalue()
    atomic_write_bytes(Path(output_path), pdf_bytes)
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(pdf_bytes),
        "bytes": len(pdf_bytes),
        "media_type": "application/pdf",
        "scan_dpi": SCAN_DPI,
        "scan_px": [SCAN_WIDTH_PX, SCAN_HEIGHT_PX],
        "deskew_deg": deskew_deg,
        "redacted_blocks": redacted_blocks,
    }


def _apply_deterministic_scan_grain_and_deskew(
    img: Image.Image,
    *,
    seed_key: str,
    deskew_deg: float = DEFAULT_DESKEW_DEG,
) -> Image.Image:
    """Apply deterministic 200-DPI scanner paper-tooth texture, edge shadow & 0.4° deskew."""
    rng = random.Random(f"scan-200dpi:{seed_key}")
    draw = ImageDraw.Draw(img)
    for _ in range(950):
        px = rng.randrange(12, SCAN_WIDTH_PX - 12)
        py = rng.randrange(12, SCAN_HEIGHT_PX - 12)
        tone = rng.randrange(214, 236)
        draw.point((px, py), fill=(tone, tone - 2, tone - 6))

    draw.rectangle([0, 0, SCAN_WIDTH_PX - 1, SCAN_HEIGHT_PX - 1], outline=(196, 193, 186), width=4)
    draw.line([4, 4, SCAN_WIDTH_PX - 4, 4], fill=(172, 170, 164), width=3)
    draw.line([4, 4, 4, SCAN_HEIGHT_PX - 4], fill=(178, 176, 170), width=3)

    return img.rotate(
        deskew_deg,
        expand=False,
        resample=Image.Resampling.BICUBIC,
        fillcolor=(236, 234, 228),
    )


def verify_pdf_true_redaction(
    pdf_path: Path,
    withheld_substrings: Sequence[str],
) -> dict[str, Any]:
    """Forensically verify via PyMuPDF that withheld strings do not exist anywhere in the PDF."""
    try:
        import pymupdf as fitz_mod  # type: ignore[import-not-found]
    except ImportError:
        import fitz as fitz_mod  # type: ignore[import-not-found,no-redef]

    doc = fitz_mod.open(str(pdf_path))
    leaked: list[str] = []
    extracted_pages: list[str] = []
    try:
        for page in doc:
            txt = page.get_text("text")
            txt_norm = " ".join(txt.replace("\u200b", "").split())
            txt_compact = "".join(txt.replace("\u200b", "").split())
            raw_json = page.get_text("json").replace("\\u200b", "").replace("\u200b", "")
            extracted_pages.append(txt.replace("\u200b", ""))
            for secret in withheld_substrings:
                if not secret:
                    continue
                sec_norm = " ".join(secret.replace("\u200b", "").split())
                sec_compact = "".join(secret.replace("\u200b", "").split())
                if (
                    secret in txt
                    or sec_norm in txt_norm
                    or (len(sec_compact) >= 6 and sec_compact in txt_compact)
                    or secret in raw_json
                    or sec_norm in raw_json
                ):
                    leaked.append(f"text_layer:{secret}")
        # Also inspect every uncompressed xref stream in the PDF container
        for xref in range(1, doc.xref_length()):
            if doc.xref_is_stream(xref):
                stream_bytes = doc.xref_stream(xref) or b""
                for secret in withheld_substrings:
                    if secret and secret.encode("utf-8") in stream_bytes:
                        leaked.append(f"xref_{xref}:{secret}")
            obj_str = doc.xref_object(xref) or ""
            for secret in withheld_substrings:
                if secret and secret in obj_str:
                    leaked.append(f"xref_obj_{xref}:{secret}")
    finally:
        doc.close()

    full_text = "\n".join(extracted_pages)
    return {
        "ok": len(leaked) == 0,
        "leaked": leaked,
        "extracted_text": full_text,
    }


# ---------------------------------------------------------------------------
# 2. OpenPyXL Live-Formula .xlsx Workbooks WITH Human Spreadsheet Pathology
# ---------------------------------------------------------------------------


def _attach_comment(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    row: int,
    col: int,
    text: str,
    author: str,
) -> None:
    comment = Comment(sanitize_text(text), sanitize_text(author))
    comment.width = 280
    comment.height = 96
    ws.cell(row=row, column=col).comment = comment


def render_liquidity_trapped_cash_xlsx(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render 13-Wk / 18-Mo Consolidated & Trapped Entity Cash Workbook with v1->v3 drift.

    Supports ``version_tag`` in ``{"v1", "v2_review", "v3_FINAL_AL_edits"}``:
    - Live ``=SUM``, variance, covenant-cushion, and bonus-markdown ratio formulas.
    - Ring-fenced ``ARU`` trapped cash vs. fungible ``SHI`` cash.
    - ``GL 2030`` accrued-bonus markdowns & days 24-31 AP covenant window-dressing holds.
    - Yellow CFO hardcoded override cells (``FFF2CC``), collapsed/hidden columns, review
      ``Comment`` notes, values-only paste variance, and carried ``OPEN`` reconciliation items.
    """
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    version_tag = str(spec.get("version_tag", "v3_FINAL_AL_edits"))
    as_of = str(spec.get("as_of", "2027-03-31"))
    version_num = 1 if version_tag == "v1" else (2 if "v2" in version_tag else 3)
    covenant_floor = float(spec.get("covenant_floor_usd", 25_000_000.0))

    rec, plan = _make_record_and_plan(
        artifact_id=f"XLSX-LIQ-CASH-{as_of}-{version_tag}",
        rel_path=Path(output_path).name,
        fmt="xlsx",
        template_family="xlsx_treasury_liquidity",
        title=f"13-Wk & 18-Mo Entity Cash, Covenant & GL 2030 Workbook ({version_tag})",
        system="treasury-history.liquidity_covenant_workpaper",
        record_id=f"LIQ-PACK-{as_of}-{version_tag}",
        event_at=f"{as_of}T21:15:00Z",
        brand_slug=brand.slug,
        control_code="SH-FIN-LIQ-002",
        canon_state="PROVISIONAL_LOCAL" if version_num >= 2 else "OPERATING_RECORDED",
        version=version_num,
        system_owner="P031",
        payload={
            "as_of": as_of,
            "version_tag": version_tag,
            "scope": "CONSOLIDATED_AND_ENTITY_CASH",
        },
    )

    wb = openpyxl.Workbook()
    theme = WorkbookTheme(brand)
    yellow_fill = PatternFill("solid", fgColor=CFO_OVERRIDE_YELLOW)
    red_fill = PatternFill("solid", fgColor=EXCEPTION_RED)
    amber_fill = PatternFill("solid", fgColor=EXCEPTION_AMBER)

    # --- Tab 1: Entity_Cash_Traps ---
    ws1 = wb.active
    ws1.title = "Entity_Cash_Traps"
    r = apply_sheet_chrome(
        ws1,
        f"ENTITY LIQUIDITY & TRAPPED CASH SCHEDULE ({version_tag})",
        f"As of {as_of} | Minimum Consolidated Cash Covenant: ${covenant_floor:,.0f}",
        plan,
        theme,
        max_col=8,
    )
    r = write_section_header(
        ws1, r, "1. Legal-Entity Cash Ring-Fencing & Upstream Restrictions", theme, max_col=8
    )

    entities_rows: list[list[Any]] = list(
        spec.get("entity_rows")
        or [
            [
                "SHI",
                "Sable Harbor, LLC (Parent)",
                14_850_000.0,
                0.0,
                "=C{r}-D{r}",
                12_500_000.0,
                "=E{r}-F{r}",
                "FUNGIBLE_PARENT_POOL",
            ],
            [
                "SHIH",
                "Sable Harbor Intermediate Holdings",
                1_420_000.0,
                0.0,
                "=C{r}-D{r}",
                500_000.0,
                "=E{r}-F{r}",
                "FUNGIBLE",
            ],
            [
                "PS",
                "Pale Sun Operating",
                2_180_000.0,
                350_000.0,
                "=C{r}-D{r}",
                1_200_000.0,
                "=E{r}-F{r}",
                "WORKING_CAP_BUFFER",
            ],
            [
                "RWH",
                "Red Wash Mine LLC",
                1_640_000.0,
                1_100_000.0,
                "=C{r}-D{r}",
                900_000.0,
                "=E{r}-F{r}",
                "ARO_SURETY_COLLATERAL",
            ],
            [
                "ARU",
                "American Resource Utility",
                9_850_000.0,
                8_400_000.0,
                "=C{r}-D{r}",
                2_100_000.0,
                "=E{r}-F{r}",
                "TRAPPED_LENDER_CONSENT_REQ",
            ],
            [
                "BST",
                "Blood, Sweat & Tears Railway",
                1_510_000.0,
                950_000.0,
                "=C{r}-D{r}",
                850_000.0,
                "=E{r}-F{r}",
                "TRAPPED_ARU_RINGFENCE",
            ],
        ]
    )
    first_ent = r + 1
    formatted_ent_rows: list[list[Any]] = []
    hl_ent: dict[int, PatternFill] = {}
    for idx, erow in enumerate(entities_rows):
        excel_r = first_ent + idx
        formatted_ent_rows.append(
            [
                cell.format(r=excel_r) if isinstance(cell, str) and "{r}" in cell else cell
                for cell in erow
            ]
        )
        if str(erow[0]) in {"ARU", "BST", "RWH"}:
            hl_ent[idx] = amber_fill
    last_ent = first_ent + len(formatted_ent_rows) - 1
    totals_ent = [
        "TOTAL",
        "Consolidated vs. Fungible Pool",
        f"=SUM(C{first_ent}:C{last_ent})",
        f"=SUM(D{first_ent}:D{last_ent})",
        f"=SUM(E{first_ent}:E{last_ent})",
        f"=SUM(F{first_ent}:F{last_ent})",
        f"=SUM(G{first_ent}:G{last_ent})",
        "CHECK_RINGFENCE",
    ]
    _, _, r = write_table(
        ws1,
        r,
        [
            "Entity",
            "Legal Name",
            "Book Cash ($)",
            "Ring-Fenced / Restricted ($)",
            "Fungible Cash ($)",
            "30d Payroll & Debt ($)",
            "Entity Net Cushion ($)",
            "Upstream Status",
        ],
        formatted_ent_rows,
        theme,
        numeric_cols={2, 3, 4, 5, 6},
        col_formats={i: ACCOUNTING_FMT for i in (2, 3, 4, 5, 6)},
        highlight_rows=hl_ent,
        totals_row=totals_ent,
        freeze_header=True,
    )
    tot_row_idx = r - 1

    r += 1
    r = write_section_header(
        ws1, r, "2. Covenant Headroom & Days 24-31 AP Window-Dressing Bridge", theme, max_col=8
    )
    ap_hold_val = float(
        spec.get("ap_window_dressing_hold_usd", 2_350_000.0 if version_num >= 2 else 0.0)
    )
    cov_kv_start = r
    write_kv_block(
        ws1,
        r,
        [
            ("Consolidated Book Cash (incl. ARU Trapped)", f"=C{tot_row_idx}", True),
            ("Minimum Consolidated Cash Covenant", covenant_floor, True),
            ("Reported Month-End Covenant Headroom", f"=B{cov_kv_start}-B{cov_kv_start + 1}", True),
            ("Days 24-31 Treasury AP / Field PO Hold (Window-Dressing)", ap_hold_val, True),
            (
                "Economic Headroom Ex-AP Hold (True Underlying)",
                f"=B{cov_kv_start + 2}-B{cov_kv_start + 3}",
                True,
            ),
            (
                "Fungible Parent Cash Cushion Ex-Trapped Entities",
                f"=E{tot_row_idx}-B{cov_kv_start + 1}",
                True,
            ),
        ],
        theme,
    )
    if version_num >= 2:
        ws1.cell(row=cov_kv_start + 3, column=2).fill = yellow_fill
        _attach_comment(
            ws1,
            cov_kv_start + 3,
            2,
            "Held Ostrander, Demotte & non-critical rail vendor "
            "checks days 24-31 to clear month-end $25M test. Reverses "
            "workday 2! -TR",
            "Tessa Rourke",
        )
    if version_num >= 3:
        # Hide internal column D (Ring-Fenced breakdown) in v3 CFO cut & add CFO comment
        ws1.column_dimensions["D"].hidden = True
        _attach_comment(
            ws1,
            first_ent + 4,
            5,
            "High Plains refused upstream dividend waiver without SHI "
            "shared-service OPEX takeout. Keep col D collapsed in "
            "board deck backup. -AL",
            "Adrian Lowe",
        )
    autofit_sheet_columns(ws1)

    # --- Tab 2: GL2030_Bonus_Accrual (with v3 yellow CFO hardcoded override & OPEN variance) ---
    ws2 = wb.create_sheet(title="GL2030_Bonus_Accrual")
    r2 = apply_sheet_chrome(
        ws2,
        f"GL 6100 / GL 2030 BONUS ACCRUAL & CONTINUITY RESERVE ({version_tag})",
        f"Period Ending {as_of} | Pre-Announcement Accrual Markdown Schedule",
        plan,
        theme,
        max_col=7,
    )
    r2 = write_section_header(
        ws2, r2, "1. Segment Accrued Bonus Pool Roll-Forward (GL 2030)", theme, max_col=7
    )

    bonus_base = [
        [
            "SHI_CORP",
            "Corporate & Shared Services",
            920_000.0,
            "=C{r}*1.00",
            "=D{r}-C{r}",
            "=D{r}/C{r}",
            "RECORDED",
        ],
        [
            "ATLAS",
            "Atlas Meridian",
            1_480_000.0,
            "=C{r}*0.85",
            "=D{r}-C{r}",
            "=D{r}/C{r}",
            "RECORDED",
        ],
        [
            "FOUNDRY",
            "Foundry Field",
            1_120_000.0,
            "=C{r}*0.80",
            "=D{r}-C{r}",
            "=D{r}/C{r}",
            "RECORDED",
        ],
        [
            "WILLOW",
            "Willow",
            640_000.0,
            "=C{r}*0.35",
            "=D{r}-C{r}",
            "=D{r}/C{r}",
            "MARKDOWN_PRE_RIF",
        ],
        [
            "CRADLE",
            "Project Cradle",
            510_000.0,
            "=C{r}*0.50",
            "=D{r}-C{r}",
            "=D{r}/C{r}",
            "MARKDOWN_GATED",
        ],
        [
            "ARU_BST",
            "ARU & BS&T Railway",
            1_250_000.0,
            "=C{r}*0.95",
            "=D{r}-C{r}",
            "=D{r}/C{r}",
            "CBA_PROTECTED",
        ],
    ]
    b_first = r2 + 1
    b_rows: list[list[Any]] = []
    b_hl: dict[int, PatternFill] = {}
    for idx, brow in enumerate(bonus_base):
        er = b_first + idx
        row_copy = [c.format(r=er) if isinstance(c, str) and "{r}" in c else c for c in brow]
        # In v3_FINAL_AL_edits, CFO overwrites SHI_CORP & WILLOW cells with yellow hardcodes!
        if version_num >= 3 and brow[0] == "SHI_CORP":
            row_copy[3] = 450_000.0  # hardcoded override over =C*1.00!
            row_copy[6] = "CFO_HARDCODE_OVERRIDE"
            b_hl[idx] = yellow_fill
        elif version_num >= 3 and brow[0] == "WILLOW":
            row_copy[3] = 0.0  # zeroed pool ahead of restructuring!
            row_copy[6] = "CFO_ZEROED_POOL"
            b_hl[idx] = yellow_fill
        elif "MARKDOWN" in str(brow[6]):
            b_hl[idx] = red_fill
        b_rows.append(row_copy)

    b_last = b_first + len(b_rows) - 1
    _, _, r2 = write_table(
        ws2,
        r2,
        [
            "Segment",
            "Business Unit",
            "Formula Plan Pool ($)",
            "Booked GL 2030 Pool ($)",
            "Markdown Variance ($)",
            "Funded Ratio (%)",
            "Close Status",
        ],
        b_rows,
        theme,
        numeric_cols={2, 3, 4, 5},
        col_formats={2: ACCOUNTING_FMT, 3: ACCOUNTING_FMT, 4: ACCOUNTING_FMT, 5: PERCENT_FMT},
        highlight_rows=b_hl,
        totals_row=[
            "TOTAL",
            "Consolidated GL 2030 Pool",
            f"=SUM(C{b_first}:C{b_last})",
            f"=SUM(D{b_first}:D{b_last})",
            f"=SUM(E{b_first}:E{b_last})",
            f"=D{b_last + 1}/C{b_last + 1}",
            "TIE_TO_TB",
        ],
        freeze_header=True,
    )
    b_tot_row = r2 - 1
    if version_num >= 3:
        ws2.cell(row=b_first, column=4).fill = yellow_fill
        ws2.cell(row=b_first + 3, column=4).fill = yellow_fill
        _attach_comment(
            ws2,
            b_first + 3,
            4,
            "Hardcoded to $0 per Monday F&I pre-read (Willow cohort "
            "restructuring). Do NOT communicate to line managers "
            "before CHC sign-off. -AL",
            "Adrian Lowe",
        )

    # Values-only paste / OPEN subledger timing reconciliation block
    r2 += 1
    r2 = write_section_header(
        ws2, r2, "2. Subledger-to-GL 2030 Reconciliation (OPEN Timing Variance)", theme, max_col=7
    )
    pasted_tb_val = 4_412_500.0 if version_num < 3 else 3_768_420.0
    rec_start = r2
    write_kv_block(
        ws2,
        r2,
        [
            ("Schedule Booked GL 2030 Total (Formula)", f"=D{b_tot_row}", True),
            ("Tavistock Payroll Subledger Paste (Values-Only)", pasted_tb_val, True),
            ("Unreconciled Close Variance (OPEN)", f"=B{rec_start}-B{rec_start + 1}", True),
            ("Reconciliation Epistemic State", "OPEN — TIMING DIFFERENCE CARRIED TO Q2", False),
        ],
        theme,
    )
    ws2.cell(row=rec_start + 2, column=2).fill = red_fill
    _attach_comment(
        ws2,
        rec_start + 2,
        2,
        "OPEN variance: Tavistock payroll feed still carries 100% "
        "accrual rate because HRIS table cannot be updated "
        "without alerting payroll analysts. Carry manual top-side "
        "JE in SHI. -CB",
        "Clara Bennett",
    )
    autofit_sheet_columns(ws2)

    build_ipe_query_sheet(wb, rec, plan, brand, theme)
    save_deterministic_xlsx(wb, Path(output_path))
    raw = Path(output_path).read_bytes()
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(raw),
        "bytes": len(raw),
        "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "version_tag": version_tag,
    }


def render_cohort_utilization_tracker_xlsx(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Cohort Utilization, Realization & Bench Tracker with unit-scoped N/A tabs."""
    brand = get_brand(spec.get("brand_slug", "atlas-meridian"))
    as_of = str(spec.get("as_of", "2027-03-31"))
    observer_unit = str(spec.get("observer_unit", "ALL")).upper()

    rec, plan = _make_record_and_plan(
        artifact_id=f"XLSX-COHORT-UTIL-{as_of}-{observer_unit}",
        rel_path=Path(output_path).name,
        fmt="xlsx",
        template_family="xlsx_workforce_utilization",
        title=f"Cohort Utilization, Realization & Reviewer Bottleneck Tracker ({observer_unit})",
        system="ops-history.cohort_utilization_tracker",
        record_id=f"UTIL-TRACKER-{as_of}-{observer_unit}",
        event_at=f"{as_of}T19:00:00Z",
        brand_slug=brand.slug,
        control_code="SH-OPS-CAP-004",
        payload={"as_of": as_of, "observer_unit": observer_unit},
    )

    wb = openpyxl.Workbook()
    theme = WorkbookTheme(brand)
    red_fill = PatternFill("solid", fgColor=EXCEPTION_RED)
    amber_fill = PatternFill("solid", fgColor=EXCEPTION_AMBER)

    ws = wb.active
    ws.title = "Cohort_Utilization"
    r = apply_sheet_chrome(
        ws,
        "MULTI-TIER COHORT UTILIZATION, REALIZATION & BENCH TRACKER",
        f"As of {as_of} | Observer Unit Scope: {observer_unit}",
        plan,
        theme,
        max_col=9,
    )
    r = write_section_header(
        ws, r, "1. Active Delivery Cohorts (Entity x Line x Tier)", theme, max_col=9
    )

    default_cohorts = [
        ["SHI", "ATLAS", "PREPARER", 28, 4480.0, 4080.0, "=F{r}/E{r}", 0.815, "=(E{r}-F{r})/E{r}"],
        ["SHI", "ATLAS", "REVIEWER", 7, 1120.0, 1092.0, "=F{r}/E{r}", 0.840, "=(E{r}-F{r})/E{r}"],
        [
            "SHI",
            "FOUNDRY",
            "PREPARER",
            22,
            3520.0,
            3040.0,
            "=F{r}/E{r}",
            0.885,
            "=(E{r}-F{r})/E{r}",
        ],
        ["SHI", "FOUNDRY", "REVIEWER", 6, 960.0, 890.0, "=F{r}/E{r}", 0.905, "=(E{r}-F{r})/E{r}"],
        ["SHI", "WILLOW", "PREPARER", 14, 2240.0, 1340.0, "=F{r}/E{r}", 0.690, "=(E{r}-F{r})/E{r}"],
        [
            "SHI",
            "ADVISORY",
            "PREPARER",
            12,
            1920.0,
            1390.0,
            "=F{r}/E{r}",
            0.760,
            "=(E{r}-F{r})/E{r}",
        ],
    ]
    raw_cohorts = list(spec.get("cohorts") or default_cohorts)
    filtered: list[list[Any]] = []
    for row in raw_cohorts:
        if (
            observer_unit not in {"ALL", "BOARD_EXEC", "FINANCE"}
            and str(row[1]).upper() != observer_unit
        ):
            continue
        filtered.append(row)
    if not filtered:
        filtered = default_cohorts[:2]

    c_first = r + 1
    c_rows: list[list[Any]] = []
    c_hl: dict[int, PatternFill] = {}
    for idx, crow in enumerate(filtered):
        er = c_first + idx
        c_rows.append([x.format(r=er) if isinstance(x, str) and "{r}" in x else x for x in crow])
        if str(crow[2]) == "REVIEWER":
            c_hl[idx] = amber_fill
        elif str(crow[1]) == "WILLOW":
            c_hl[idx] = red_fill
    c_last = c_first + len(c_rows) - 1

    _, _, r = write_table(
        ws,
        r,
        [
            "Entity",
            "Line",
            "Tier",
            "Headcount",
            "Available Hrs",
            "Chargeable Hrs",
            "Utilization (%)",
            "Realization (%)",
            "Unassigned Bench (%)",
        ],
        c_rows,
        theme,
        numeric_cols={3, 4, 5, 6, 7, 8},
        col_formats={
            3: INTEGER_FMT,
            4: ACCOUNTING_FMT,
            5: ACCOUNTING_FMT,
            6: PERCENT_FMT,
            7: PERCENT_FMT,
            8: PERCENT_FMT,
        },
        highlight_rows=c_hl,
        totals_row=[
            "TOTAL",
            observer_unit,
            "ALL_TIERS",
            f"=SUM(D{c_first}:D{c_last})",
            f"=SUM(E{c_first}:E{c_last})",
            f"=SUM(F{c_first}:F{c_last})",
            f"=F{c_last + 1}/E{c_last + 1}",
            f"=AVERAGE(H{c_first}:H{c_last})",
            f"=(E{c_last + 1}-F{c_last + 1})/E{c_last + 1}",
        ],
        freeze_header=True,
    )
    _attach_comment(
        ws,
        c_first + min(1, len(c_rows) - 1),
        7,
        "Reviewer queue saturated (>97% chargeable); cutting "
        "senior reviewers without reducing fixed-fee deliverables "
        "triggers SUB_01 quality backlog.",
        "Elena Torres",
    )
    if observer_unit not in {"ALL", "BOARD_EXEC", "FINANCE"}:
        ws.column_dimensions[
            "H"
        ].hidden = True  # Hide fee-realization write-down rate from line staff

    autofit_sheet_columns(ws)

    # Out-of-scope / intentionally N/A sister-unit stub tab for compartmentalized observers
    ws_na = wb.create_sheet(title="Out_Of_Scope_Units")
    rna = apply_sheet_chrome(
        ws_na,
        "SISTER SEGMENT UTILIZATION (RESTRICTED / OUT OF SCOPE)",
        f"Observer Scope: {observer_unit}",
        plan,
        theme,
        max_col=5,
    )
    write_table(
        ws_na,
        rna,
        ["Segment", "Tab Extract Status", "Headcount", "Utilization", "Custodian Note"],
        [
            [
                "ARU_BST",
                "N/A — OUTSIDE UNIT SCOPE",
                "N/A",
                "N/A",
                "Maintained in Wyoming industrial ledger (Tessa Rourke)",
            ],
            [
                "WILLOW",
                "N/A — RESTRICTED TO CHC",
                "N/A",
                "N/A",
                "Withheld pending Q2 program portfolio review",
            ],
            [
                "RED_WASH",
                "N/A — OUTSIDE UNIT SCOPE",
                "N/A",
                "N/A",
                "Physical mine shift roster tracked separately",
            ],
        ],
        theme,
    )
    autofit_sheet_columns(ws_na)

    build_ipe_query_sheet(wb, rec, plan, brand, theme)
    save_deterministic_xlsx(wb, Path(output_path))
    raw = Path(output_path).read_bytes()
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(raw),
        "bytes": len(raw),
        "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }


def render_bus_factor_matrix_xlsx(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Out-of-Cycle 48-Hour Capability & Bus-Factor Coverage Matrix (.xlsx)."""
    brand = get_brand(spec.get("brand_slug", "american-resource-utility"))
    as_of = str(spec.get("as_of", "2027-03-19"))

    rec, plan = _make_record_and_plan(
        artifact_id=f"XLSX-BUS-FACTOR-{as_of}",
        rel_path=Path(output_path).name,
        fmt="xlsx",
        template_family="xlsx_bus_factor_matrix",
        title=f"Q2 Continuity & Capability Bus-Factor Coverage Matrix ({as_of})",
        system="pnc-history.capability_coverage_matrix",
        record_id=f"BUS-FACTOR-{as_of}",
        event_at=f"{as_of}T22:40:00Z",
        brand_slug=brand.slug,
        control_code="SH-PNC-001",
        canon_state="PROVISIONAL_LOCAL",
        payload={"as_of": as_of, "deadline": "48H_OUT_OF_CYCLE_REQUEST"},
    )

    wb = openpyxl.Workbook()
    theme = WorkbookTheme(brand)
    red_fill = PatternFill("solid", fgColor=EXCEPTION_RED)
    amber_fill = PatternFill("solid", fgColor=EXCEPTION_AMBER)

    ws = wb.active
    ws.title = "Capability_Coverage"
    r = apply_sheet_chrome(
        ws,
        "OUT-OF-CYCLE CAPABILITY, CREDENTIAL & BUS-FACTOR MATRIX",
        f"Requested 48h Turnaround ({as_of}) | Includes Incomplete Manager Submissions",
        plan,
        theme,
        max_col=7,
    )
    r = write_section_header(
        ws, r, "1. Critical Role Single-Point-of-Failure & CBA Bumping Map", theme, max_col=7
    )

    rows = list(
        spec.get("coverage_rows")
        or [
            [
                "P035",
                "Seth Kettering",
                "ARU/BST",
                "FRA Qualified Railway Operating Release",
                "Anika Soren (Partial)",
                0,
                "AT_WILL_KEY_OFFICER",
            ],
            [
                "P037",
                "Calvin Mott",
                "BST",
                "Track Maintenance Foreman (BMWED)",
                "Union Seniority Roster",
                2,
                "BMWED_CBA_BUMPING",
            ],
            [
                "P038",
                "Paulina Dace",
                "BST",
                "Mechanical Foreman (SMART-TD / Shop)",
                "Shop Roster",
                1,
                "SMART_TD_CBA_BUMPING",
            ],
            [
                "P005",
                "Marcus Reed",
                "SHI/ATLAS",
                "Core Platform Architecture Sign-off",
                "Simone Vale",
                1,
                "PROTECTED_ANCHOR",
            ],
            [
                "P019",
                "Layla Haddad",
                "WILLOW",
                "Willow Sensor Pipeline",
                "Transferred -> Atlas",
                1,
                "LIFEBOAT_TRANSFER",
            ],
            [
                "P018",
                "Owen Kessler",
                "WILLOW",
                "Prototype Bench Harness",
                "[PENDING MANAGER INPUT]",
                0,
                "AT_WILL_UNASSIGNED",
            ],
        ]
    )
    f_row = r + 1
    hl: dict[int, PatternFill] = {}
    for idx, item in enumerate(rows):
        if int(item[5]) == 0:
            hl[idx] = red_fill
        elif "CBA" in str(item[6]) or "PENDING" in str(item[4]):
            hl[idx] = amber_fill
    l_row = f_row + len(rows) - 1

    _, _, r = write_table(
        ws,
        r,
        [
            "Person ID",
            "Employee Name",
            "Unit",
            "Critical Deliverable / Statutory License",
            "Named Backup",
            "Qualified Backups",
            "Tenure / CBA Rule",
        ],
        rows,
        theme,
        numeric_cols={5},
        col_formats={5: INTEGER_FMT},
        highlight_rows=hl,
        totals_row=[
            "SUMMARY",
            "Zero-Backup Single Threads",
            f"=COUNTIF(F{f_row}:F{l_row},0)",
            "Total Qualified Backups",
            "",
            f"=SUM(F{f_row}:F{l_row})",
            "REVIEW_REQ",
        ],
        freeze_header=True,
    )
    _attach_comment(
        ws,
        f_row + 1,
        7,
        "BMWED & SMART-TD craft billets carry seniority bumping + "
        "RUIA furlough rules; eliminating a senior billet bumps "
        "junior yard staff and triggers 60d shop grievance. Do "
        "not include in non-union takeout target. -LD",
        "Leah Denning",
    )
    autofit_sheet_columns(ws)
    build_ipe_query_sheet(wb, rec, plan, brand, theme)
    save_deterministic_xlsx(wb, Path(output_path))
    raw = Path(output_path).read_bytes()
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(raw),
        "bytes": len(raw),
        "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }


def render_owbpa_severance_workpaper_xlsx(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render DEAL_PREP_NDA OWBPA 45-Day Decisional-Unit & ASC 420 Severance Workpaper (.xlsx)."""
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    as_of = str(spec.get("as_of", "2027-03-25"))

    rec, plan = _make_record_and_plan(
        artifact_id=f"XLSX-OWBPA-ASC420-{as_of}",
        rel_path=Path(output_path).name,
        fmt="xlsx",
        template_family="xlsx_owbpa_severance",
        title=f"PRIVILEGED: OWBPA 45-Day Age Matrix & ASC 420 Severance Reserve ({as_of})",
        system="legal-hr-history.owbpa_severance_workpaper",
        record_id=f"OWBPA-ASC420-{as_of}",
        event_at=f"{as_of}T23:10:00Z",
        brand_slug=brand.slug,
        control_code="SH-LEG-EMP-003",
        canon_state="PROVISIONAL_LOCAL",
        system_owner="AS-P003",
        payload={"as_of": as_of, "classification": "DEAL_PREP_NDA_PRIVILEGED"},
    )

    wb = openpyxl.Workbook()
    theme = WorkbookTheme(brand)
    yellow_fill = PatternFill("solid", fgColor=CFO_OVERRIDE_YELLOW)
    red_fill = PatternFill("solid", fgColor=EXCEPTION_RED)
    amber_fill = PatternFill("solid", fgColor=EXCEPTION_AMBER)

    # --- Tab 1: ASC420_Severance_Reserve ---
    ws1 = wb.active
    ws1.title = "ASC420_Severance_Reserve"
    r1 = apply_sheet_chrome(
        ws1,
        "PRIVILEGED & CONFIDENTIAL — ASC 420 SEVERANCE & STATUTORY PAYOUT MODEL",
        f"Prepared at Direction of General Counsel (Helena Ward) | {as_of}",
        plan,
        theme,
        max_col=8,
    )
    r1 = write_section_header(
        ws1, r1, "1. Jurisdictional Severance, Cal-WARN & Wyoming Grant Clawback", theme, max_col=8
    )

    sev_base = list(
        spec.get("severance_rows")
        or [
            ["SHI", "WILLOW", "CA (Sacramento HQ)", 11, 34_500.0, 0.50, "=D{r}*E{r}*F{r}", 0.0],
            [
                "SHI",
                "ADVISORY_SHARED",
                "CA (Sacramento HQ)",
                9,
                31_000.0,
                0.50,
                "=D{r}*E{r}*F{r}",
                0.0,
            ],
            [
                "SHI",
                "CRADLE_ADMIN",
                "WY (Wamsutter/Rawlins)",
                6,
                27_500.0,
                0.45,
                "=D{r}*E{r}*F{r}",
                85_000.0,
            ],
            [
                "ARU",
                "ARU_NON_UNION_ADMIN",
                "WY (Taylor Yard)",
                5,
                26_000.0,
                0.45,
                "=D{r}*E{r}*F{r}",
                65_000.0,
            ],
        ]
    )
    s_first = r1 + 1
    s_rows: list[list[Any]] = []
    s_hl: dict[int, PatternFill] = {}
    for idx, srow in enumerate(sev_base):
        er = s_first + idx
        rcopy = [x.format(r=er) if isinstance(x, str) and "{r}" in x else x for x in srow]
        if idx == 0 and bool(spec.get("cfo_cap_override", True)):
            # Yellow CFO cap override on Willow severance pool
            rcopy[6] = 165_000.0
            s_hl[idx] = yellow_fill
        elif float(srow[7]) > 0:
            s_hl[idx] = amber_fill
        s_rows.append(rcopy)
    s_last = s_first + len(s_rows) - 1

    _, _, r1 = write_table(
        ws1,
        r1,
        [
            "Entity",
            "Decisional Cohort",
            "Jurisdiction",
            "Affected Staff",
            "Qtr Base Wage ($)",
            "Severance Factor",
            "ASC 420 Severance ($)",
            "WY Grant Clawback / Statutory ($)",
        ],
        s_rows,
        theme,
        numeric_cols={3, 4, 5, 6, 7},
        col_formats={
            3: INTEGER_FMT,
            4: ACCOUNTING_FMT,
            5: PERCENT_FMT,
            6: ACCOUNTING_FMT,
            7: ACCOUNTING_FMT,
        },
        highlight_rows=s_hl,
        totals_row=[
            "TOTAL",
            "DR OPEX:SEVERANCE / CR ACCRUED_SEVERANCE",
            "CA <75 Cal-WARN Check",
            f"=SUM(D{s_first}:D{s_last})",
            f"=AVERAGE(E{s_first}:E{s_last})",
            "",
            f"=SUM(G{s_first}:G{s_last})",
            f"=SUM(H{s_first}:H{s_last})",
        ],
        freeze_header=True,
    )
    ws1.cell(row=s_first, column=7).fill = yellow_fill
    _attach_comment(
        ws1,
        s_first,
        7,
        "Capped Willow base severance package at $165k (6 wks "
        "flat, no tenure escalator) to stay under $650k Q1 "
        "restructuring cash envelope. -AL",
        "Adrian Lowe",
    )
    _attach_comment(
        ws1,
        s_first + 2,
        8,
        "W.S. 27-4-104 requires final wages within 5 business "
        "days in WY (vs immediate final check at termination in "
        "CA). Also triggers pro-rata clawback under WY Workforce "
        "Development Training Fund grant if WY headcount drops "
        "below baseline! -HW",
        "Helena Ward",
    )
    autofit_sheet_columns(ws1)

    # --- Tab 2: OWBPA_45D_Decisional_Unit ---
    ws2 = wb.create_sheet(title="OWBPA_45D_Decisional_Unit")
    r2 = apply_sheet_chrome(
        ws2,
        "OWBPA 45-DAY GROUP TERMINATION DISCLOSURE MATRIX (29 U.S.C. §626(f)(1)(H))",
        "45-Day Consideration + 7-Day Revocation Clock Applies to Group Exit Program",
        plan,
        theme,
        max_col=7,
    )
    r2 = write_section_header(
        ws2, r2, "1. Age/Title Decisional-Unit Selection Rates (<40 vs 40+)", theme, max_col=7
    )

    owbpa_base = [
        [
            "Research & Prototype Engineer (Willow)",
            5,
            6,
            "=B{r}/(B{r}+C{r})",
            6,
            3,
            "=E{r}/(E{r}+F{r})",
        ],
        ["Shared Services Analyst (SHI)", 4, 11, "=B{r}/(B{r}+C{r})", 5, 9, "=E{r}/(E{r}+F{r})"],
        [
            "Field Support Coordinator (Cradle/ARU)",
            5,
            14,
            "=B{r}/(B{r}+C{r})",
            6,
            12,
            "=E{r}/(E{r}+F{r})",
        ],
    ]
    o_first = r2 + 1
    o_rows = [
        [x.format(r=o_first + idx) if isinstance(x, str) and "{r}" in x else x for x in row]
        for idx, row in enumerate(owbpa_base)
    ]
    o_last = o_first + len(o_rows) - 1
    _, _, r2 = write_table(
        ws2,
        r2,
        [
            "Job Title within Decisional Unit",
            "Under 40 Selected",
            "Under 40 Retained",
            "Under 40 Rate (%)",
            "Age 40+ Selected",
            "Age 40+ Retained",
            "Age 40+ Rate (%)",
        ],
        o_rows,
        theme,
        numeric_cols={1, 2, 3, 4, 5, 6},
        col_formats={
            1: INTEGER_FMT,
            2: INTEGER_FMT,
            3: PERCENT_FMT,
            4: INTEGER_FMT,
            5: INTEGER_FMT,
            6: PERCENT_FMT,
        },
        highlight_rows={0: red_fill},
        totals_row=[
            "DECISIONAL UNIT TOTAL",
            f"=SUM(B{o_first}:B{o_last})",
            f"=SUM(C{o_first}:C{o_last})",
            f"=B{o_last + 1}/(B{o_last + 1}+C{o_last + 1})",
            f"=SUM(E{o_first}:E{o_last})",
            f"=SUM(F{o_first}:F{o_last})",
            f"=E{o_last + 1}/(E{o_last + 1}+F{o_last + 1})",
        ],
        freeze_header=True,
    )
    _attach_comment(
        ws2,
        o_first,
        7,
        "PRIVILEGED LEGAL REVIEW: 40+ selection rate in Willow "
        "exceeds <40 rate (66.7% vs 45.5%). Outside employment "
        "counsel (MDM-CHG-0412) reviewing objective "
        "skill-elimination documentation before release packets "
        "print. -HW",
        "Helena Ward",
    )
    autofit_sheet_columns(ws2)

    build_ipe_query_sheet(wb, rec, plan, brand, theme)
    save_deterministic_xlsx(wb, Path(output_path))
    raw = Path(output_path).read_bytes()
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(raw),
        "bytes": len(raw),
        "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }


# ---------------------------------------------------------------------------
# 3. 2400x1500 5-Platform Console Captures & Brightquill Chat Client UI
# ---------------------------------------------------------------------------

PLATFORM_DEFAULTS: dict[str, dict[str, Any]] = {
    "tavistock_hr": {
        "system": "hr-history.requisition_and_audit_console",
        "record_id": "TAV-REQ-GATE-2027Q1",
        "control_code": "SH-PNC-HR-002",
        "title": "Tavistock HR Portal — Requisition Freeze & OWBPA Audit Log",
        "payload": {
            "actor": "AS-P006 (Sofia Hart)",
            "status": "ON_HOLD (FIN-GATE)",
            "epistemic_state": "RECORDED_WITH_OPEN_ITEMS",
            "detail": {
                "summary": "14 Open Requisitions Flipped to ON_HOLD (FIN-GATE) • "
                "2027 Merit Cycle Deferred +60 Days",
                "platform": "Tavistock HR & Payroll",
                "policy_status": "MERIT_CYCLE_DEFERRED_60D",
                "action": "BULK_EXPORT: RPT-OWBPA-45D-DECISIONAL-UNIT",
                "assigned_to": "AS-P006",
                "exceptions": [
                    "REQ-ATL-019 (Sr Platform Eng — Marcus Reed) held pending CFO Q4 roll-up gate",
                    "Audit Log 22:41Z: RPT-OWBPA-45D-DECISIONAL-UNIT "
                    "age/tenure pull executed for SHI/WILLOW/ARU",
                ],
                "lines": [
                    "REQ-ATL-019 | Atlas Meridian | Sr. Engineer | ON_HOLD (FIN-GATE)",
                    "REQ-FND-011 | Foundry Field | Field Reviewer | ON_HOLD (FIN-GATE)",
                    "REQ-WIL-004 | Willow | Research Eng | WITHDRAWN_UNFILLED",
                    "COMP-2027-ANNUAL | Enterprise Merit & Promo Cycle | SLIPPED +60 DAYS",
                ],
            },
        },
    },
    "ledgerline_erp": {
        "system": "finance-history.close_and_spend_gate",
        "record_id": "LED-GL2030-MDM-202703",
        "control_code": "SH-FIN-CLOSE-003",
        "title": "Ledgerline Cloud ERP — GL 2030 Markdown, Counsel Onboarding & T&E Gate",
        "payload": {
            "actor": "AS-P013 (Erin Cross)",
            "status": "EXCEPTION_FLAGGED",
            "epistemic_state": "RECORDED_WITH_OPEN_ITEMS",
            "detail": {
                "summary": "Close JE GL 6100/2030 Bonus Markdown • Counsel "
                "MDM-CHG-0412 • Days 24-31 AP Hold",
                "platform": "Ledgerline ERP",
                "company_code": "SHI",
                "change_id": "MDM-CHG-0412 (Outside Employment Counsel — CC-SHI-EXEC)",
                "exceptions": [
                    "EXP-TE-8812 ($42.00 Team Lunch — Benji Rao) KICKED BACK: "
                    "Requires CFO Exec Gate",
                    "EXP-TE-8819 ($185.00 Safety/Cloud Cert Renewal — Rachel "
                    "Sloane) KICKED BACK: Exec Sign-off",
                    "AP-BATCH-MAR24..31 ($2,350,000 Ostrander & Demotte POs) "
                    "HELD_FOR_MONTH_END_CASH_GATE",
                ],
                "lines": [
                    "JE-SHI-2030-03 | DR Accrued Bonus (GL 2030) / CR Bonus "
                    "Expense | $1,140,000 Markdown",
                    "MDM-CHG-0412 | Outside Employment & ERISA Counsel | Coded CC-SHI-EXEC (NDA)",
                    "PO-SANDBOX-1400 | $1,400 Test Cluster Renewal (Caleb "
                    "Hargrove) | ROUTED_TO_CFO_GATE",
                ],
            },
        },
    },
    "keystave_identity": {
        "system": "iam-history.security_group_and_offboard_queue",
        "record_id": "KS-IAM-CONT-HOLD-202703",
        "control_code": "SH-SEC-IAM-004",
        "title": "Keystave Identity Console — NDA Group & Staged Batch Offboard Queue",
        "payload": {
            "actor": "AS-P008 (Dana West)",
            "status": "PLANNED_REVIEW",
            "detail": {
                "summary": "Restricted Security Group grp-continuity-review & Staged "
                "BATCH-OFFBOARD-HOLD Queue",
                "platform": "Keystave IAM",
                "service_id": "grp-continuity-review@sableharbor.invalid",
                "policy_status": "BATCH-OFFBOARD-HOLD (T-72H STAGED)",
                "lines": [
                    "GROUP CREATED: grp-continuity-review@sableharbor.invalid "
                    "(Members: P001, AS-P002, AS-P003, AS-P006, P029)",
                    "SEAT-RECLAIM-SWEEP: 38 unused Brightquill & CAD licenses "
                    "reclaimed 45d ahead of true-up",
                    "BATCH-OFFBOARD-HOLD-2027Q1: 26 conditional "
                    "token-revocation scripts staged (execution locked)",
                ],
            },
        },
    },
    "keystave_endpoint": {
        "system": "endpoint-history.device_compliance_export",
        "record_id": "KS-UEM-HOLD-202703",
        "control_code": "SH-SEC-UEM-002",
        "title": "Keystave Endpoint Management — Staged Return & Wipe Hold Profile",
        "payload": {
            "actor": "AS-P007 (Elliot Tran)",
            "status": "ACTIVE",
            "detail": {
                "summary": "Fleet Posture & Staged BATCH-OFFBOARD-HOLD Asset Return Locks",
                "enrolled_total": 186,
                "noncompliant_os_patch": 4,
                "export_id": "KS-UEM-HOLD-202703",
                "lines": [
                    "PROFILE: BATCH-OFFBOARD-HOLD staged for 26 endpoints (awaiting HR/GC trigger)",
                    "SANDBOX-FREEZE: Non-prod cloud test agents paused across Willow & Atlas",
                ],
            },
        },
    },
    "facility_acs": {
        "system": "access-review-history.cross_site_exec_arrival",
        "record_id": "ACS-SH-SITE-0001-202703",
        "control_code": "SH-FAC-ACS-001",
        "title": "Facility ACS — Sacramento HQ Executive Room Block & Cross-Site Badge Arrivals",
        "payload": {
            "actor": "AS-P008 (Dana West)",
            "status": "ACTIVE",
            "detail": {
                "summary": "SH-SITE-0001 (Sacramento HQ) 3-Day Conf Room Block + "
                "Unannounced Wyoming Exec Arrivals",
                "site_id": "SH-SITE-0001 (Sacramento headquarters campus)",
                "zone": "EXEC-CONF-3B (Restricted Badge Override)",
                "entry_rule": "NDA_ROSTER_ONLY",
                "lines": [
                    "07:48 PT | P029 Nora Ashcombe (ARU Pres/COO, home site "
                    "SH-IND-FAC-TAY-YARD) badged into SH-SITE-0001",
                    "07:54 PT | AS-P003 Helena Ward (GC) + AS-P006 Sofia Hart "
                    "(Head of P&C) badged into EXEC-CONF-3B",
                    "08:05 PT | VIS-8841 Outside Employment Counsel escorted "
                    "to EXEC-CONF-3B (3-day block)",
                    "FAC-MOVE-019 | Phase 2b Courtyard Material Sample Boards "
                    "removed by contractor crew",
                ],
            },
        },
    },
    "brightquill_admin": {
        "system": "collab-history.chat_retention_and_hold_console",
        "record_id": "BQ-ADM-RET90D-202703",
        "control_code": "SH-GVC-RET-002",
        "title": "Brightquill Workspace Admin — 90-Day Chat Disposition & Legal Hold Console",
        "payload": {
            "actor": "AS-P007 (Elliot Tran)",
            "status": "ACTIVE",
            "detail": {
                "summary": "Brightquill Chat 90-Day Ephemeral Retention Policy vs. "
                "24-Month Mail Journal & Legal Holds",
                "platform": "Brightquill Workspace Business Tier",
                "mailbox_id": "tenant:sableharbor.invalid",
                "policy_status": "CHAT_90D_TOMBSTONE / MAIL_24M_JOURNAL",
                "lines": [
                    "RETENTION: Brightquill Chat channels/DMs purge to "
                    "subtype='tombstone' at 90 days unless held",
                    "LEGAL HOLD LHP-GVC-0001: Custodians P031, P034, P035, "
                    "P036, P038 chat+mail tombstone suppressed",
                    "DEACTIVATION QUEUE: Departed staff handles render as "
                    "'[Deactivated]' while preserving thread_ts",
                ],
            },
        },
    },
}


def render_platform_console_png(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render a deterministic 2400x1500 Retina PNG across the 5 enterprise platforms."""
    ui_vendor = str(spec.get("ui_vendor", "tavistock_hr")).strip().lower()
    if ui_vendor not in PNG_THEMES:
        raise ValueError(
            f"Unsupported ui_vendor {ui_vendor!r}; expected one of {sorted(PNG_THEMES)}"
        )
    defaults = PLATFORM_DEFAULTS.get(ui_vendor, PLATFORM_DEFAULTS["tavistock_hr"])
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    event_at = str(spec.get("event_at", "2027-03-24T17:45:00Z"))
    record_id = str(spec.get("record_id", defaults["record_id"]))
    system = str(spec.get("system", defaults["system"]))
    title = str(spec.get("title", defaults["title"]))
    payload = dict(spec.get("payload") or defaults["payload"])

    rec, plan = _make_record_and_plan(
        artifact_id=f"PNG-{ui_vendor.upper()}-{record_id}",
        rel_path=Path(output_path).name,
        fmt="png",
        template_family=PNG_THEMES[ui_vendor].template_family,
        ui_vendor=ui_vendor,
        title=title,
        system=system,
        record_id=record_id,
        event_at=event_at,
        brand_slug=brand.slug,
        control_code=str(spec.get("control_code", defaults["control_code"])),
        payload=payload,
    )
    render_png(rec, plan, brand, Path(output_path))
    raw = Path(output_path).read_bytes()
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(raw),
        "bytes": len(raw),
        "media_type": "image/png",
        "ui_vendor": ui_vendor,
        "dimensions": [CANVAS_WIDTH, CANVAS_HEIGHT],
    }


def render_brightquill_chat_client_png(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render a deterministic 2400x1500 Brightquill Chat live channel / backchannel DM UI PNG."""
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    f_paths = resolve_font_paths()
    f_title = ImageFont.truetype(str(f_paths["sans_bold"]), size=22)
    f_ch = ImageFont.truetype(str(f_paths["sans_bold"]), size=18)
    f_ch_reg = ImageFont.truetype(str(f_paths["sans"]), size=17)
    f_user = ImageFont.truetype(str(f_paths["sans_bold"]), size=19)
    f_ts = ImageFont.truetype(str(f_paths["mono"]), size=15)
    f_msg = ImageFont.truetype(str(f_paths["sans"]), size=19)
    f_pill = ImageFont.truetype(str(f_paths["mono_bold"]), size=14)

    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), (246, 248, 252))
    draw = ImageDraw.Draw(img)

    # Top browser/app bar
    draw.rectangle([0, 0, CANVAS_WIDTH, 76], fill=(20, 33, 58))
    draw_clipped_text(
        draw,
        (28, 24),
        "Brightquill Chat — sableharbor.invalid Workspace",
        f_title,
        (240, 245, 252),
        760,
    )
    active_channel = sanitize_text(
        str(spec.get("active_channel", "#town-hall-backchannel (Group DM)"))
    )
    url_str = sanitize_text(
        "https://chat.brightquill.sableharbor.invalid/client/T01SH/"
        f"{spec.get('channel_id', 'MPIM-ENG-3')}"
    )
    draw.rounded_rectangle([820, 18, 2360, 58], radius=8, fill=(33, 52, 88))
    draw_clipped_text(draw, (842, 28), url_str, f_ts, (214, 226, 246), 1490)

    # Left channel rail
    rail_w = 340
    draw.rectangle([0, 76, rail_w, CANVAS_HEIGHT - 46], fill=(26, 42, 74))
    res_brand = _resolved_logo_brand(brand)
    with Image.open(res_brand.logo_dark_path) as raw_logo:
        l_rgba = raw_logo.convert("RGBA")
        lw, lh = _fit_box(l_rgba.width, l_rgba.height, 250.0, 62.0)
        l_res = l_rgba.resize((int(lw), int(lh)), Image.Resampling.LANCZOS)
    img.paste(l_res, (32, 98), l_res)

    channels = list(
        spec.get("sidebar_channels")
        or [
            "#general",
            "#sac-office",
            "#town-hall-live",
            "#atlas-delivery",
            "#foundry-ops",
            "#aru-dispatch",
            "#advisory-bench",
            "DM: Caleb, Rachel S., Benji",
            "DM: Tessa Rourke, Leah Denning",
            "DM: Martin Ives",
        ]
    )
    cy = 188
    draw_clipped_text(draw, (24, cy), "CHANNELS & DIRECT MESSAGES", f_pill, (150, 172, 208), 292)
    cy += 34
    for ch in channels[:12]:
        is_act = ch == active_channel or (
            ch.startswith("DM:") and "DM" in active_channel and ch in active_channel
        )
        if is_act:
            draw.rounded_rectangle([14, cy - 6, rail_w - 14, cy + 32], radius=6, fill=(48, 86, 152))
            draw_clipped_text(draw, (28, cy), ch, f_ch, (255, 255, 255), rail_w - 52)
        else:
            draw_clipped_text(draw, (28, cy), ch, f_ch_reg, (192, 206, 230), rail_w - 52)
        cy += 44

    # Main conversation header
    draw.rectangle([rail_w, 76, CANVAS_WIDTH, 148], fill=(255, 255, 255))
    draw.line([rail_w, 148, CANVAS_WIDTH, 148], fill=(214, 223, 239), width=2)
    draw_clipped_text(draw, (rail_w + 32, 92), active_channel, f_title, (18, 31, 56), 1200)
    retention_banner = sanitize_text(
        str(
            spec.get(
                "retention_note",
                "90-Day Ephemeral Chat Policy Active • Messages >90d "
                "tombstone unless under Legal Hold",
            )
        )
    )
    draw_clipped_text(draw, (rail_w + 32, 122), retention_banner, f_ts, (100, 116, 139), 1500)

    messages: list[dict[str, Any]] = list(
        spec.get("messages")
        or [
            {
                "sender": "Caleb Hargrove",
                "ts": "2027-03-18 10:14:22 PT",
                "text": "wait did slide 2 just show Sac Phase 2b capex at zero?? "
                "Rowan said contractors packed up the courtyard sample "
                "boards yesterday.",
                "reactions": ["👀 3", "😬 2"],
            },
            {
                "sender": "Benji Rao",
                "ts": "2027-03-18 10:15:04 PT",
                "text": "yep and my $42 team lunch + that $1,400 test cluster PO "
                "both bounced to Erin Cross for 'CFO gate' this morning.",
                "edited": True,
            },
            {
                "sender": "Owen Kessler [Deactivated]",
                "deactivated": True,
                "ts": "2027-03-18 10:16:19 PT",
                "text": "[Message retained in thread — account deactivated 2027-04-02]",
            },
            {
                "sender": "System Tombstone",
                "tombstone": True,
                "ts": "2026-12-10 09:02:11 PT",
                "text": "This message was removed by Brightquill 90-day workspace "
                "retention policy (RSR-GVC-2027).",
            },
        ]
    )

    my = 176
    card_left = rail_w + 32
    card_right = CANVAS_WIDTH - 36
    card_w = card_right - card_left
    for msg in messages[:9]:
        if my > CANVAS_HEIGHT - 165:
            break
        is_tomb = bool(msg.get("tombstone"))
        is_deact = bool(msg.get("deactivated"))
        bg = (241, 245, 249) if is_tomb else (255, 255, 255)
        border = (203, 213, 225) if not is_deact else (245, 158, 11)
        wrapped = wrap_text_lines(str(msg.get("text", "")), f_msg, card_w - 56, max_lines=3)
        reactions = list(msg.get("reactions") or [])
        box_h = 56 + len(wrapped) * 26 + (34 if reactions else 8)

        draw.rounded_rectangle(
            [card_left, my, card_right, my + box_h], radius=8, fill=bg, outline=border, width=2
        )
        sender_lbl = sanitize_text(str(msg.get("sender", "Employee")))
        draw_clipped_text(
            draw,
            (card_left + 20, my + 14),
            sender_lbl,
            f_user,
            (100, 116, 139) if (is_tomb or is_deact) else (18, 31, 56),
            560,
        )
        sx_end = card_left + 32 + measure_text(f_user, sender_lbl)[0]
        if is_deact:
            draw.rounded_rectangle(
                [sx_end, my + 13, sx_end + 138, my + 37],
                radius=5,
                fill=(254, 243, 199),
                outline=(217, 119, 6),
            )
            draw_clipped_text(
                draw, (sx_end + 10, my + 17), "DEACTIVATED", f_pill, (146, 64, 14), 120
            )
            sx_end += 150
        if msg.get("edited"):
            draw_clipped_text(draw, (sx_end, my + 17), "[edited]", f_ts, (100, 116, 139), 100)
            sx_end += 90
        draw_clipped_text(
            draw,
            (card_right - 290, my + 16),
            str(msg.get("ts", "")),
            f_ts,
            (100, 116, 139),
            270,
            align="right",
        )

        ty = my + 46
        for line in wrapped:
            draw.text(
                (card_left + 20, ty),
                line,
                font=f_msg,
                fill=(71, 85, 105) if is_tomb else (30, 41, 59),
            )
            ty += 26

        if reactions:
            rx = card_left + 20
            for react in reactions[:5]:
                r_txt = sanitize_text(str(react))
                rw_pill = max(64, measure_text(f_pill, r_txt)[0] + 24)
                draw.rounded_rectangle(
                    [rx, ty + 2, rx + rw_pill, ty + 26],
                    radius=10,
                    fill=(235, 241, 250),
                    outline=(191, 207, 235),
                )
                draw_clipped_text(
                    draw, (rx + 12, ty + 6), r_txt, f_pill, (37, 99, 205), rw_pill - 16
                )
                rx += rw_pill + 10

        my += box_h + 14

    # Footer audit strip
    draw.rectangle([0, CANVAS_HEIGHT - 46, CANVAS_WIDTH, CANVAS_HEIGHT], fill=(20, 33, 58))
    draw_clipped_text(
        draw,
        (24, CANVAS_HEIGHT - 32),
        "Brightquill Chat Compliance Capture • 2400x1500 • "
        f"Workspace: sableharbor.invalid • {active_channel}",
        f_ts,
        (226, 232, 240),
        CANVAS_WIDTH - 48,
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=6, optimize=False)
    png_bytes = buf.getvalue()
    atomic_write_bytes(Path(output_path), png_bytes)
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(png_bytes),
        "bytes": len(png_bytes),
        "media_type": "image/png",
        "ui_vendor": "brightquill_chat_client",
        "dimensions": [CANVAS_WIDTH, CANVAS_HEIGHT],
    }


# ---------------------------------------------------------------------------
# 4. Time-Coded WebVTT (.vtt) Split-Screen All-Hands Stage Transcript
# ---------------------------------------------------------------------------


def render_all_hands_vtt(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render a deterministic W3C WebVTT (.vtt) time-coded All-Hands stage transcript."""
    broadcast_date = sanitize_text(str(spec.get("date", "2027-03-18")))
    session_id = sanitize_text(str(spec.get("session_id", "TH-2027Q1-ALL-HANDS")))
    unanswered = int(spec.get("unanswered_queue_count", 11))
    cues: list[dict[str, str]] = list(
        spec.get("cues")
        or [
            {
                "id": "cue-001",
                "start": "00:12:05.000",
                "end": "00:12:48.000",
                "speaker": "Daniel Mercer",
                "text": "Welcome everyone in Sacramento and across Wyoming. "
                "Variation is normal, and this year is about earning the "
                "right to invest in our highest-conviction capabilities.",
            },
            {
                "id": "cue-002",
                "start": "00:14:10.000",
                "end": "00:14:55.000",
                "speaker": "Adrian Lowe",
                "text": "On Slide 2, you will see we have paced Sacramento Phase "
                "2b capex to zero for H1 and centralized backfill and "
                "discretionary cloud approvals so our cash cushion stays "
                "resilient.",
            },
            {
                "id": "cue-003",
                "start": "00:18:20.000",
                "end": "00:19:08.000",
                "speaker": "Sofia Hart",
                "text": "Under SH-PNC-001, continuity protects core capabilities "
                "rather than static legacy role structures. We are also "
                "shifting annual merit reviews 60 days to align with the "
                "mid-year calendar.",
            },
            {
                "id": "cue-004",
                "start": "00:28:40.000",
                "end": "00:29:58.000",
                "speaker": "Sofia Hart",
                "text": "We have bundled the top facility and hiring questions on Slide 4. "
                "We are right at the half-hour mark, so we will follow up asynchronously "
                f"on the remaining {unanswered} questions in the queue.",
            },
        ]
    )

    lines = [
        "WEBVTT",
        "",
        f"NOTE Brightquill Broadcast Transcript | Session: {session_id} | "
        f"Date: {broadcast_date} | Open Live Q&A Queue At Cutoff: {unanswered}",
        "",
    ]
    for idx, cue in enumerate(cues, start=1):
        cid = sanitize_text(str(cue.get("id", f"cue-{idx:03d}")))
        start = sanitize_text(str(cue.get("start", "00:00:00.000")))
        end = sanitize_text(str(cue.get("end", "00:00:15.000")))
        speaker = sanitize_text(str(cue.get("speaker", "Presenter")))
        text = sanitize_text(str(cue.get("text", ""))).replace("\n", " ")
        lines.append(cid)
        lines.append(f"{start} --> {end}")
        lines.append(f"<v {speaker}>{text}</v>")
        lines.append("")

    vtt_bytes = "\n".join(lines).encode("utf-8")
    atomic_write_bytes(Path(output_path), vtt_bytes)
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(vtt_bytes),
        "bytes": len(vtt_bytes),
        "media_type": "text/vtt; charset=utf-8",
        "cue_count": len(cues),
    }


# ---------------------------------------------------------------------------
# 5. Unified Batch Dispatcher (In-Process & Subprocess Bridge)
# ---------------------------------------------------------------------------

DISPATCH_MAP = {
    "board_packet_pdf": render_board_committee_packet_pdf,
    "esop_valuation_pdf": render_esop_valuation_notice_pdf,
    "slide_deck_pdf": render_slide_deck_pdf,
    "scanned_document_pdf": render_scanned_document_pdf,
    "liquidity_trapped_cash_xlsx": render_liquidity_trapped_cash_xlsx,
    "cohort_utilization_xlsx": render_cohort_utilization_tracker_xlsx,
    "bus_factor_matrix_xlsx": render_bus_factor_matrix_xlsx,
    "owbpa_severance_xlsx": render_owbpa_severance_workpaper_xlsx,
    "platform_console_png": render_platform_console_png,
    "brightquill_chat_png": render_brightquill_chat_client_png,
    "all_hands_vtt": render_all_hands_vtt,
}


def render_workforce_artifact_batch(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Render a batch of workforce mosaic binary artifacts deterministically."""
    results: list[dict[str, Any]] = []
    for item in items:
        kind = str(item["kind"])
        if kind not in DISPATCH_MAP:
            raise ValueError(f"Unknown workforce renderer kind: {kind!r}")
        out_path = Path(item["output_path"])
        spec = dict(item.get("spec") or {})
        meta = DISPATCH_MAP[kind](spec, out_path)
        meta["kind"] = kind
        if "artifact_id" in item:
            meta["artifact_id"] = str(item["artifact_id"])
        results.append(meta)
    return results


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Batch deterministic workforce artifact compiler.")
    parser.add_argument("--spec-json", type=Path, required=True)
    parser.add_argument("--manifest-out", type=Path, required=True)
    args = parser.parse_args()

    payload = json.loads(args.spec_json.read_text(encoding="utf-8"))
    items = payload["items"] if isinstance(payload, dict) else payload
    manifest = {"artifacts": render_workforce_artifact_batch(items)}
    atomic_write_bytes(
        args.manifest_out,
        (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )


def test_workforce_renderers_forensic_suite(tmp_path: Path) -> None:
    """Self-contained forensic acceptance test for PDF redactions, XLSX formulas, PNGs & VTT."""
    try:
        import pymupdf as fitz_mod  # type: ignore[import-not-found]
    except ImportError:
        import fitz as fitz_mod  # type: ignore[import-not-found,no-redef]

    secret_a = "SECRET_WILLOW_28_HEADCOUNT_ELIMINATION_TARGET"
    secret_b = "PRIVILEGED_OUTSIDE_COUNSEL_ADVERSE_IMPACT_MEMO_9941"
    board_spec: dict[str, Any] = {
        "packet_kind": "BOARD",
        "matter_id": "A13-WILLOW-RESTRUCT-2027Q1",
        "meeting_date": "2027-03-29",
        "viewer_circle": "LINE_MGMT",
        "information_rows": [
            {
                "label": "Consolidated Book Cash",
                "value": "$31,450,000.00",
                "basis": "Closed 2027-02",
                "circle": "LINE_MGMT",
            },
            {
                "label": "Band-2 Payroll Takeout Target",
                "value": secret_a,
                "basis": "Waiver Condition",
                "circle": "BOARD_EXEC",
                "exemption": "BAND-2 RESTRICTED",
            },
        ],
        "sections": [
            {
                "heading": "1. Operating Resolution",
                "body": "Approve Q2 budget pacing.",
                "circle": "LINE_MGMT",
            },
            {
                "heading": "2. Privileged OWBPA Counsel Advice",
                "body": secret_b,
                "circle": "DEAL_PREP_NDA",
                "exemption": "PRIV-ATTY-CLIENT",
            },
        ],
        "dissents": [
            {
                "director": "DIR-BELL",
                "text": "Assumption of Risk dissent recorded under SH-GOV-CONST-001.",
                "circle": "LINE_MGMT",
            },
            {
                "director": "DIR-VOSS",
                "text": secret_b,
                "circle": "BOARD_EXEC",
                "exemption": "BAND-2 RESTRICTED",
            },
        ],
    }

    r1 = tmp_path / "r1"
    r2 = tmp_path / "r2"
    r1.mkdir()
    r2.mkdir()

    def _batch(root: Path) -> list[dict[str, Any]]:
        return [
            {
                "artifact_id": "brd_red",
                "kind": "board_packet_pdf",
                "output_path": str(root / "brd_red.pdf"),
                "spec": board_spec,
            },
            {
                "artifact_id": "brd_exec",
                "kind": "board_packet_pdf",
                "output_path": str(root / "brd_exec.pdf"),
                "spec": {**board_spec, "viewer_circle": "BOARD_EXEC"},
            },
            {
                "artifact_id": "esop",
                "kind": "esop_valuation_pdf",
                "output_path": str(root / "esop.pdf"),
                "spec": {"esop_mode": "LEVERAGED"},
            },
            {
                "artifact_id": "deck",
                "kind": "slide_deck_pdf",
                "output_path": str(root / "deck.pdf"),
                "spec": {"viewer_circle": "ALL_STAFF", "unit_brand_slug": "atlas-meridian"},
            },
            {
                "artifact_id": "scan",
                "kind": "scanned_document_pdf",
                "output_path": str(root / "scan.pdf"),
                "spec": {
                    "doc_kind": "LENDER_WAIVER",
                    "viewer_circle": "LINE_MGMT",
                    "clauses": [
                        {
                            "heading": "1. Waiver Grant",
                            "body": "90-day waiver granted by High Plains Infrastructure Credit.",
                            "circle": "LINE_MGMT",
                        },
                        {
                            "heading": "2. Counsel Rider",
                            "body": secret_b,
                            "circle": "BOARD_EXEC",
                            "exemption": "PRIV-ATTY-CLIENT",
                        },
                    ],
                },
            },
            {
                "artifact_id": "liq_v1",
                "kind": "liquidity_trapped_cash_xlsx",
                "output_path": str(root / "liq_v1.xlsx"),
                "spec": {"version_tag": "v1"},
            },
            {
                "artifact_id": "liq_v3",
                "kind": "liquidity_trapped_cash_xlsx",
                "output_path": str(root / "liq_v3.xlsx"),
                "spec": {"version_tag": "v3_FINAL_AL_edits"},
            },
            {
                "artifact_id": "util",
                "kind": "cohort_utilization_xlsx",
                "output_path": str(root / "util.xlsx"),
                "spec": {"observer_unit": "ATLAS"},
            },
            {
                "artifact_id": "bus",
                "kind": "bus_factor_matrix_xlsx",
                "output_path": str(root / "bus.xlsx"),
                "spec": {},
            },
            {
                "artifact_id": "owbpa",
                "kind": "owbpa_severance_xlsx",
                "output_path": str(root / "owbpa.xlsx"),
                "spec": {},
            },
            {
                "artifact_id": "png_tav",
                "kind": "platform_console_png",
                "output_path": str(root / "tav.png"),
                "spec": {"ui_vendor": "tavistock_hr"},
            },
            {
                "artifact_id": "png_led",
                "kind": "platform_console_png",
                "output_path": str(root / "led.png"),
                "spec": {"ui_vendor": "ledgerline_erp"},
            },
            {
                "artifact_id": "png_ks",
                "kind": "platform_console_png",
                "output_path": str(root / "ks.png"),
                "spec": {"ui_vendor": "keystave_identity"},
            },
            {
                "artifact_id": "png_acs",
                "kind": "platform_console_png",
                "output_path": str(root / "acs.png"),
                "spec": {"ui_vendor": "facility_acs"},
            },
            {
                "artifact_id": "png_bqa",
                "kind": "platform_console_png",
                "output_path": str(root / "bqa.png"),
                "spec": {"ui_vendor": "brightquill_admin"},
            },
            {
                "artifact_id": "png_bqc",
                "kind": "brightquill_chat_png",
                "output_path": str(root / "bqc.png"),
                "spec": {},
            },
            {
                "artifact_id": "vtt",
                "kind": "all_hands_vtt",
                "output_path": str(root / "th.vtt"),
                "spec": {},
            },
        ]

    m1 = {x["artifact_id"]: x for x in render_workforce_artifact_batch(_batch(r1))}
    m2 = {x["artifact_id"]: x for x in render_workforce_artifact_batch(_batch(r2))}
    for key in m1:
        assert m1[key]["sha256"] == m2[key]["sha256"]
    assert m1["liq_v1"]["sha256"] != m1["liq_v3"]["sha256"]

    red_check = verify_pdf_true_redaction(r1 / "brd_red.pdf", [secret_a, secret_b])
    assert red_check["ok"], red_check
    assert "WITHHELD" in red_check["extracted_text"]
    exec_check = verify_pdf_true_redaction(r1 / "brd_exec.pdf", [secret_a])
    assert not exec_check["ok"]
    scan_check = verify_pdf_true_redaction(r1 / "scan.pdf", [secret_b])
    assert scan_check["ok"], scan_check

    deck_doc = fitz_mod.open(str(r1 / "deck.pdf"))
    try:
        assert len(deck_doc) == 4
        assert abs(deck_doc[0].rect.width - SLIDE_WIDTH) < 0.5
        assert abs(deck_doc[0].rect.height - SLIDE_HEIGHT) < 0.5
    finally:
        deck_doc.close()

    wb = openpyxl.load_workbook(r1 / "liq_v3.xlsx", data_only=False)
    assert "IPE_Query" in wb.sheetnames
    ws_b = wb["GL2030_Bonus_Accrual"]
    formulas = [
        c.value
        for row in ws_b.iter_rows()
        for c in row
        if isinstance(c.value, str) and c.value.startswith("=")
    ]
    assert any("=SUM(" in f for f in formulas)
    yellows = [
        c
        for row in ws_b.iter_rows()
        for c in row
        if c.fill and c.fill.fgColor and str(c.fill.fgColor.rgb).endswith(CFO_OVERRIDE_YELLOW)
    ]
    comments = [c.comment.text for row in ws_b.iter_rows() for c in row if c.comment is not None]
    assert len(yellows) >= 2 and len(comments) >= 2

    for pkey in ("png_tav", "png_led", "png_ks", "png_acs", "png_bqa", "png_bqc"):
        with Image.open(m1[pkey]["path"]) as im:
            assert im.size == (2400, 1500)


if __name__ == "__main__":
    _cli()
