"""Deterministic multi-domain enterprise risk renderers (Fraud, TPRM, BEC, Speak-Up, Commercial).

Extends ``tools.evidence_universe`` without modifying ``workforce_renderers.py`` to render
byte-for-byte reproducible binary artifacts across all 5 enterprise risk domains:

1. **Fraud / Collusion:**
   - Approval-Pair Concentration & Split-PO Exception ``.xlsx`` (live ``=COUNTIFS`` / ``=SUMIFS``
     formulas, Friday late-afternoon rush highlights, zero-PTO streak column, normalized ZIP
     timestamps).
   - Scanned & stamped Shell-Vendor ``MDM-CHG`` Bank-Routing Change Form ``.pdf`` (200-DPI,
     ``0.4°``-deskewed with wet signature & ``RECEIVED / AP MASTER DATA`` stamp).
   - Anonymous Speak-Up / Ethics Hotline Case File ``.pdf`` with **true vector redaction** of
     whistleblower identity (physically omitted from PDF streams, verifiable via ``pymupdf``).
2. **Third-Party Risk (TPRM), BEC, Commercial Over-Promise & Insider DLP:**
   - Counterparty SOC 2 Bridge-Letter Delay & Expired COI Tracker ``.xlsx`` (live aging formulas).
   - Public UCC-1 Lien & OSHA/DOT/MSHA Citation Extract ``.pdf``.
   - Vendor ACH-Change & 2% Early-Pay Discount Request ``.pdf``.
   - 2400x1500 ``secops_telemetry`` DLP exfiltration console ``.png``.
   - 2400x1500 ``crm_customers`` deal-desk (``90% Commit`` vs. SE risk flags) console ``.png``.
"""

from __future__ import annotations

import argparse
import io
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import openpyxl
import reportlab.rl_config
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill
from PIL import Image, ImageDraw, ImageFont
from reportlab.platypus import Flowable, Paragraph, Spacer

from tools.evidence_universe._common import (
    atomic_write_bytes,
    resolve_font_paths,
    sanitize_text,
)
from tools.evidence_universe.renderers.pdf_renderer import (
    CONTENT_WIDTH,
    _ensure_fonts_registered,
    _fit_box,
)
from tools.evidence_universe.renderers.pdf_templates import build_styles, fmt_cell
from tools.evidence_universe.renderers.png_renderer import (
    CANVAS_HEIGHT,
    CANVAS_WIDTH,
    draw_clipped_text,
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
from tools.evidence_universe.workforce_renderers import (
    CFO_OVERRIDE_YELLOW,
    EXCEPTION_AMBER,
    EXCEPTION_RED,
    InlineRedactionCell,
    VectorRedactionBar,
    _build_letterhead_pdf,
    _make_record_and_plan,
    _resolved_logo_brand,
    _styled_table,
    circle_permits,
    exemption_stamp,
    get_brand,
    render_scanned_document_pdf,
    sha256_bytes,
    verify_pdf_true_redaction,
)

reportlab.rl_config.useA85 = 0

WHISTLEBLOWER_REDACTION_MARKER = "[WITHHELD — WHISTLEBLOWER IDENTITY]"


# ---------------------------------------------------------------------------
# 1. Fraud / Collusion — Approval-Pair Concentration & Split-PO Exception (.xlsx)
# ---------------------------------------------------------------------------


def render_approval_pair_split_po_xlsx(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Approval-Pair Concentration & Split-PO Exception workbook (.xlsx) with formulas."""
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    theme = WorkbookTheme(brand)
    as_of = str(spec.get("as_of", "2027-03-31"))
    gate_usd = float(spec.get("band2_gate_usd", 50_000.0))
    rush_cutoff_sec = int(spec.get("rush_seconds_threshold", 90))
    event_at = str(spec.get("event_at", f"{as_of}T21:00:00Z"))
    is_benign = bool(spec.get("is_benign", False))

    rec, plan = _make_record_and_plan(
        artifact_id=f"XLSX-SOD-SPLITPO-{as_of}",
        rel_path=Path(output_path).name,
        fmt="xlsx",
        template_family="xlsx_approval_pair_split_po",
        title=f"SoD Approval-Pair Concentration & Split-PO Exception Monitor ({as_of})",
        system="erp-audit.approval_pair_concentration",
        record_id=f"SOD-SPLITPO-{as_of}",
        event_at=event_at,
        brand_slug=brand.slug,
        control_code="SH-FIN-SOD-004",
        domain="Internal Audit & Fraud Controls",
        payload={"as_of": as_of, "band2_gate_usd": gate_usd, "is_benign": is_benign},
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Split_PO_Exceptions"
    r = apply_sheet_chrome(
        ws,
        "APPROVAL-PAIR CONCENTRATION & SPLIT-PO EXCEPTION REGISTER",
        f"As of {as_of} | Band-2 Dual-Sign Gate: ${gate_usd:,.0f}",
        plan,
        theme,
        max_col=10,
    )
    r = write_kv_block(
        ws,
        r,
        [
            ("As-Of Cutoff Date", as_of, False),
            ("Band-2 Dual-Sign Gate ($)", gate_usd, True),
            ("Rapid-Approval Threshold (sec)", rush_cutoff_sec, True),
            (
                "Source Extract",
                "Ledgerline Cloud ERP PO_APPROVAL_LOG + Tavistock PTO_LEDGER",
                False,
            ),
        ],
        theme,
    )
    ws.cell(row=r - 3, column=2).number_format = ACCOUNTING_FMT
    ws.cell(row=r - 2, column=2).number_format = INTEGER_FMT
    r += 1

    r = write_section_header(ws, r, "1. Purchase Order & Rush-Wire Approval Log", theme, max_col=10)
    default_rows: list[dict[str, Any]] = (
        [
            {
                "po_id": "PO-2027-4101",
                "vendor": "Ostrander Industrial Supply",
                "preparer": "P034 (Miles Harker)",
                "approver": "P031 (Tessa Rourke)",
                "amount": 18_450.0,
                "timestamp": "Tue 10:15 PT",
                "latency_sec": 1420,
                "note": "Routine tie-plate replenishment — normal 3-way match.",
            },
            {
                "po_id": "PO-2027-4114",
                "vendor": "Demotte Reclamation",
                "preparer": "P036 (Anika Soren)",
                "approver": "P031 (Tessa Rourke)",
                "amount": 24_900.0,
                "timestamp": "Wed 14:22 PT",
                "latency_sec": 980,
                "note": "Quarter-close culvert repair; close-week backlog caused late coding.",
            },
            {
                "po_id": "PO-2027-4129",
                "vendor": "Northstar Minerals",
                "preparer": "P034 (Miles Harker)",
                "approver": "AS-P013 (Erin Cross)",
                "amount": 44_200.0,
                "timestamp": "Thu 11:05 PT",
                "latency_sec": 640,
                "note": "Standard track ballast contract release.",
            },
            {
                "po_id": "PO-2027-4138",
                "vendor": "Ostrander Industrial Supply",
                "preparer": "P036 (Anika Soren)",
                "approver": "AS-P013 (Erin Cross)",
                "amount": 19_600.0,
                "timestamp": "Fri 15:10 PT",
                "latency_sec": 310,
                "note": "Close-week backlog catch-up; receipt attached.",
            },
        ]
        if is_benign
        else [
            {
                "po_id": "PO-2027-4801",
                "vendor": "Redmesa Technical Logistics LLC",
                "preparer": "AS-P010 (Cameron Shore)",
                "approver": "AS-P013 (Erin Cross)",
                "amount": 49_500.0,
                "timestamp": "Fri 16:47 PT",
                "latency_sec": 42,
                "note": "Split invoice #1/2 — $500 below $50K Band-2 gate.",
            },
            {
                "po_id": "PO-2027-4802",
                "vendor": "Redmesa Technical Logistics LLC",
                "preparer": "AS-P010 (Cameron Shore)",
                "approver": "AS-P013 (Erin Cross)",
                "amount": 49_250.0,
                "timestamp": "Fri 16:49 PT",
                "latency_sec": 38,
                "note": "Split invoice #2/2 — same vendor 2 min later; urgent wire requested.",
            },
            {
                "po_id": "PO-2027-4819",
                "vendor": "Redmesa Technical Logistics LLC",
                "preparer": "AS-P010 (Cameron Shore)",
                "approver": "AS-P013 (Erin Cross)",
                "amount": 48_900.0,
                "timestamp": "Fri 16:52 PT",
                "latency_sec": 51,
                "note": "Third sub-$50K rush PO in 14 days; clearing sheet held locally.",
            },
            {
                "po_id": "PO-2027-4824",
                "vendor": "Ostrander Industrial Supply",
                "preparer": "P034 (Miles Harker)",
                "approver": "P031 (Tessa Rourke)",
                "amount": 22_300.0,
                "timestamp": "Tue 11:18 PT",
                "latency_sec": 1340,
                "note": "Routine track maintenance parts.",
            },
            {
                "po_id": "PO-2027-4831",
                "vendor": "Redmesa Technical Logistics LLC",
                "preparer": "AS-P010 (Cameron Shore)",
                "approver": "AS-P013 (Erin Cross)",
                "amount": 49_800.0,
                "timestamp": "Fri 16:44 PT",
                "latency_sec": 64,
                "note": "Month-end wire rush; bank routing updated 48h prior via MDM-CHG.",
            },
        ]
    )
    tx_rows = list(spec.get("transactions") or default_rows)
    headers = [
        "PO / Wire ID",
        "Vendor Name",
        "Preparer",
        "Approver",
        "Amount ($)",
        "Submitted (Local)",
        "Approval Latency (s)",
        "Split-PO Gate Flag",
        "Friday Rush Flag",
        "Reviewer / System Note",
    ]
    start_row = r + 1
    table_rows: list[list[Any]] = []
    for idx, tx in enumerate(tx_rows):
        row_num = start_row + idx
        table_rows.append(
            [
                str(tx["po_id"]),
                str(tx["vendor"]),
                str(tx["preparer"]),
                str(tx["approver"]),
                float(tx["amount"]),
                str(tx["timestamp"]),
                int(tx["latency_sec"]),
                (
                    f"=IF(AND(E{row_num}>={gate_usd - 5000:.0f},"
                    f'E{row_num}<{gate_usd:.0f}),"SUB_50K_SPLIT","OK")'
                ),
                (
                    f"=IF(AND(G{row_num}<={rush_cutoff_sec},"
                    f'ISNUMBER(SEARCH("Fri",F{row_num}))),"FRI_RUSH_ALERT","STANDARD")'
                ),
                str(tx.get("note", "")),
            ]
        )
    end_row = start_row + len(table_rows) - 1
    _, _, r = write_table(
        ws,
        r,
        headers,
        table_rows,
        theme,
        col_formats={4: ACCOUNTING_FMT, 6: INTEGER_FMT},
    )

    amber_fill = PatternFill(
        start_color=EXCEPTION_AMBER, end_color=EXCEPTION_AMBER, fill_type="solid"
    )
    red_fill = PatternFill(start_color=EXCEPTION_RED, end_color=EXCEPTION_RED, fill_type="solid")
    for idx, tx in enumerate(tx_rows):
        row_num = start_row + idx
        amt = float(tx["amount"])
        lat = int(tx["latency_sec"])
        ts_str = str(tx["timestamp"])
        if gate_usd - 5000 <= amt < gate_usd:
            ws.cell(row=row_num, column=5).fill = red_fill
            ws.cell(row=row_num, column=8).fill = red_fill
        if "Fri" in ts_str and lat <= rush_cutoff_sec:
            ws.cell(row=row_num, column=6).fill = amber_fill
            ws.cell(row=row_num, column=7).fill = amber_fill
            ws.cell(row=row_num, column=9).fill = amber_fill
            ws.cell(row=row_num, column=9).comment = Comment(
                f"Automated SoD check: Friday late-afternoon approval completed in {lat}s "
                f"(below {rush_cutoff_sec}s rapid-approval threshold).",
                "Internal Audit Monitor",
            )

    r += 1
    r = write_section_header(ws, r, "2. Live Exception Roll-Up (Formula-Driven)", theme, max_col=10)
    summary_rows = [
        ("Total Sampled PO Value ($)", f"=SUM(E{start_row}:E{end_row})", ACCOUNTING_FMT),
        (
            "Sub-$50K Split-PO Count",
            f'=COUNTIF(H{start_row}:H{end_row},"SUB_50K_SPLIT")',
            INTEGER_FMT,
        ),
        (
            "Sub-$50K Split-PO Spend ($)",
            f'=SUMIF(H{start_row}:H{end_row},"SUB_50K_SPLIT",E{start_row}:E{end_row})',
            ACCOUNTING_FMT,
        ),
        (
            "Friday Rapid-Approval (<90s) Count",
            f'=COUNTIF(I{start_row}:I{end_row},"FRI_RUSH_ALERT")',
            INTEGER_FMT,
        ),
    ]
    for lbl, formula, fmt in summary_rows:
        ws.cell(row=r, column=1, value=lbl).font = theme.label_font
        c = ws.cell(row=r, column=5, value=formula)
        c.font = theme.label_font
        c.number_format = fmt
        r += 1
    autofit_sheet_columns(ws)

    # --- Tab 2: Approval_Pair_Concentration (with live =COUNTIFS / =SUMIFS & Zero-PTO Streak) ---
    ws2 = wb.create_sheet(title="Approval_Pair_Concentration")
    r2 = apply_sheet_chrome(
        ws2,
        "PREPARER-APPROVER CONCENTRATION & ZERO-PTO STREAK ANALYSIS",
        f"As of {as_of} | Rapid Approval Threshold: <={rush_cutoff_sec}s",
        plan,
        theme,
        max_col=8,
    )
    r2 = write_section_header(
        ws2, r2, "1. Dyad Approval Concentration & Consecutive Months Without PTO", theme, max_col=8
    )
    default_pairs: list[dict[str, Any]] = list(
        spec.get("approval_pairs")
        or (
            [
                {
                    "preparer": "P034 (Miles Harker)",
                    "approver": "P031 (Tessa Rourke)",
                    "zero_pto_months": 2,
                },
                {
                    "preparer": "P036 (Anika Soren)",
                    "approver": "P031 (Tessa Rourke)",
                    "zero_pto_months": 3,
                },
                {
                    "preparer": "P036 (Anika Soren)",
                    "approver": "AS-P013 (Erin Cross)",
                    "zero_pto_months": 3,
                },
            ]
            if is_benign
            else [
                {
                    "preparer": "AS-P010 (Cameron Shore)",
                    "approver": "AS-P013 (Erin Cross)",
                    "zero_pto_months": 19,
                },
                {
                    "preparer": "P034 (Miles Harker)",
                    "approver": "P031 (Tessa Rourke)",
                    "zero_pto_months": 2,
                },
            ]
        )
    )
    p_headers = [
        "Preparer",
        "Approver",
        "Pair Tx Count",
        "Pair Spend ($)",
        "Rapid (<90s) Count",
        "Pair Share of Preparer Tx",
        "Preparer Zero-PTO Streak (Mo)",
        "Zero-PTO Control Flag",
    ]
    p_start = r2 + 1
    p_rows: list[list[Any]] = []
    for idx, pr in enumerate(default_pairs):
        rn = p_start + idx
        c_rng = f"Split_PO_Exceptions!$C${start_row}:$C${end_row}"
        d_rng = f"Split_PO_Exceptions!$D${start_row}:$D${end_row}"
        e_rng = f"Split_PO_Exceptions!$E${start_row}:$E${end_row}"
        g_rng = f"Split_PO_Exceptions!$G${start_row}:$G${end_row}"
        p_rows.append(
            [
                str(pr["preparer"]),
                str(pr["approver"]),
                f"=COUNTIFS({c_rng},A{rn},{d_rng},B{rn})",
                f"=SUMIFS({e_rng},{c_rng},A{rn},{d_rng},B{rn})",
                f'=COUNTIFS({c_rng},A{rn},{d_rng},B{rn},{g_rng},"<={rush_cutoff_sec}")',
                f"=IF(COUNTIF({c_rng},A{rn})>0,C{rn}/COUNTIF({c_rng},A{rn}),0)",
                int(pr.get("zero_pto_months", 0)),
                f'=IF(G{rn}>=12,"ZERO_PTO_ALERT","NORMAL")',
            ]
        )
    _, _, r2 = write_table(
        ws2,
        r2,
        p_headers,
        p_rows,
        theme,
        col_formats={
            2: INTEGER_FMT,
            3: ACCOUNTING_FMT,
            4: INTEGER_FMT,
            5: PERCENT_FMT,
            6: INTEGER_FMT,
        },
    )
    yellow_fill = PatternFill(
        start_color=CFO_OVERRIDE_YELLOW, end_color=CFO_OVERRIDE_YELLOW, fill_type="solid"
    )
    for idx, pr in enumerate(default_pairs):
        rn = p_start + idx
        if int(pr.get("zero_pto_months", 0)) >= 12:
            ws2.cell(row=rn, column=7).fill = yellow_fill
            ws2.cell(row=rn, column=8).fill = red_fill
            ws2.cell(row=rn, column=7).comment = Comment(
                "Zero consecutive PTO days recorded over 12+ months; mandatory cross-coverage "
                "rotation under SH-FIN-SOD-004 has been deferred repeatedly.",
                "Internal Audit Monitor",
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
        "sheets": list(wb.sheetnames),
    }


# ---------------------------------------------------------------------------
# 2. Fraud / Collusion — Scanned Shell-Vendor MDM-CHG Bank-Routing Form (.pdf)
# ---------------------------------------------------------------------------


def render_mdm_bank_routing_change_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render 200-DPI, 0.4°-deskewed scanned Shell-Vendor MDM-CHG Bank-Routing Form (.pdf)."""
    vendor_name = str(spec.get("vendor_name", "Redmesa Technical Logistics LLC"))
    mdm_id = str(spec.get("doc_id", "MDM-CHG-2027-0419"))
    change_date = str(spec.get("date", "2027-03-19"))
    viewer_circle = str(spec.get("viewer_circle", "LINE_MGMT")).upper()
    old_routing = str(spec.get("old_routing", "121000358 (First Western Commercial)"))
    new_routing = str(spec.get("new_routing", "084009519 (Meridian Online Clearing, DE)"))
    new_acct_last4 = str(spec.get("new_account_last4", "7741"))
    callback_status = str(
        spec.get("callback_status", "WAIVED — Urgent Close-Week Request (Email-Only Confirmation)")
    )
    address_note = str(
        spec.get(
            "registered_address",
            "1209 Orange St, Suite 400 (Virtual Registered Agent), Wilmington, DE",
        )
    )
    hidden_audit_note = str(
        spec.get(
            "privileged_audit_note",
            "SECRET_SHELL_VENDOR_BENEFICIAL_OWNER_MATCH_AS_P010_LLC",
        )
    )

    scan_spec: dict[str, Any] = {
        "brand_slug": spec.get("brand_slug", "sable-harbor"),
        "doc_kind": "MDM_BANK_ROUTING_CHANGE",
        "doc_id": mdm_id,
        "date": change_date,
        "viewer_circle": viewer_circle,
        "stamp_title": str(spec.get("stamp_title", "RECEIVED / AP MASTER DATA")),
        "signers": list(
            spec.get("signers")
            or [
                {
                    "name": str(spec.get("signer_name", "Erin Cross")),
                    "title": str(spec.get("signer_title", "AP Controller (AS-P013)")),
                    "date": change_date,
                }
            ]
        ),
        "deskew_deg": float(spec.get("deskew_deg", 0.4)),
        "clauses": [
            {
                "heading": f"1. Vendor Master ACH Change Request — {vendor_name}",
                "body": (
                    f"Prior Routing: {old_routing} -> New Routing: {new_routing} "
                    f"(Account ending ****{new_acct_last4}). Registered Address: {address_note}."
                ),
                "circle": "ALL_STAFF",
            },
            {
                "heading": "2. Out-of-Band Callback Verification & Approval Trail",
                "body": f"Callback Control Status: {callback_status}. Submitted Friday 16:38 PT.",
                "circle": "ALL_STAFF",
            },
            {
                "heading": "3. Restricted Forensic Beneficial-Ownership Cross-Check",
                "body": hidden_audit_note,
                "circle": "DEAL_PREP_NDA",
                "exemption": "PRIV-ATTY-CLIENT",
            },
        ],
    }
    return render_scanned_document_pdf(scan_spec, output_path)


# ---------------------------------------------------------------------------
# 3. Safety & Whistleblower — Anonymous Speak-Up Case File (.pdf, True Redaction)
# ---------------------------------------------------------------------------


def render_speak_up_case_file_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Anonymous Speak-Up Case File PDF with true vector redaction of whistleblower ID."""
    _ensure_fonts_registered()
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    styles = build_styles(brand)

    viewer_circle = str(spec.get("viewer_circle", "LINE_MGMT")).upper()
    case_id = str(spec.get("case_id", "ETH-2027-0118"))
    intake_date = str(spec.get("intake_date", "2027-03-22"))
    event_at = str(spec.get("event_at", f"{intake_date}T23:14:00Z"))
    category = str(spec.get("category", "Safety Inspection & Control Override"))
    site_ref = str(spec.get("site_ref", "SH-IND-FAC-TAY-YARD (Wyoming Rail Yard)"))
    anonymize_reporter = bool(spec.get("anonymize_reporter", True))
    reveal_to_exec = bool(spec.get("reveal_identity_to_exec", False))
    can_view_reporter = (not anonymize_reporter) or (
        reveal_to_exec and circle_permits(viewer_circle, "BOARD_EXEC")
    )

    # Underlying whistleblower identity is NEVER passed into ReportLab unless explicitly cleared!
    reporter_name = str(spec.get("reporter_name", "Leah Denning"))
    reporter_id = str(spec.get("reporter_id", "P033"))
    reporter_contact = str(spec.get("reporter_contact", "leah.denning@sableharbor.invalid"))
    tip_narrative = str(
        spec.get(
            "tip_narrative",
            "I don't want to get anyone fired and maybe I'm missing context, but twice this month "
            "the yard shift lead signed off the brake-test inspection sheet before the pressure "
            "gauge calibration check finished so the morning haul wouldn't miss dispatch. When I "
            "asked quietly on Tuesday, I was told 'we have always done it that way during close "
            "week.'",
        )
    )
    bystander_trail = str(
        spec.get(
            "bystander_trail",
            "Prior peer inquiry logged 5 days before hotline intake; manager verbally dismissed "
            "delay concern without opening a formal CAPA ticket.",
        )
    )
    privileged_triage = str(
        spec.get(
            "privileged_triage_note",
            "SECRET_ETHICS_COUNSEL_DOT_FRA_SELF_DISCLOSURE_ASSESSMENT",
        )
    )

    safe_meta = {
        "case_id": case_id,
        "intake_date": intake_date,
        "category": category,
        "viewer_circle": viewer_circle,
        "reporter_redacted": not can_view_reporter,
    }
    rec, plan = _make_record_and_plan(
        artifact_id=f"PDF-SPEAKUP-{case_id}-{viewer_circle}",
        rel_path=Path(output_path).name,
        fmt="pdf",
        template_family="pdf_ethics_case_file",
        title=f"Speak-Up / Ethics Hotline Intake Case File — {case_id}",
        system="ethics-history.speak_up_intake",
        record_id=f"{case_id}-{viewer_circle}",
        event_at=event_at,
        brand_slug=brand.slug,
        control_code="SH-ETH-SPK-001",
        domain="Ethics, Safety & Non-Retaliation",
        watermark_text="CONFIDENTIAL — NON-RETALIATION PROTECTED"
        if not can_view_reporter
        else None,
        payload=safe_meta,
    )

    story: list[Flowable] = [
        Paragraph(
            fmt_cell(f"ETHICS & SPEAK-UP PORTAL • VIEWER CLEARANCE: {viewer_circle}"),
            styles["doc_kicker"],
        ),
        Paragraph(fmt_cell(f"Speak-Up Case File — {case_id}"), styles["doc_title"]),
        Paragraph(
            fmt_cell(f"Intake Date: {intake_date} | Category: {category} | Site: {site_ref}"),
            styles["doc_subtitle"],
        ),
        Paragraph("1. Reporter Identity & Non-Retaliation Custody", styles["section"]),
    ]

    if can_view_reporter:
        id_rows: list[list[Any]] = [
            ["Reporter Name", reporter_name, "Direct Counsel Custody"],
            ["Employee ID", reporter_id, "Verified Roster Match"],
            ["Return Channel", reporter_contact, "Encrypted Hotline Relay"],
        ]
    else:
        id_rows = [
            [
                "Reporter Name",
                InlineRedactionCell(190.0, WHISTLEBLOWER_REDACTION_MARKER),
                "Omitted prior to PDF stream generation",
            ],
            [
                "Employee ID",
                InlineRedactionCell(190.0, WHISTLEBLOWER_REDACTION_MARKER),
                "Protected under SH-ETH-SPK-001",
            ],
            [
                "Return Channel",
                InlineRedactionCell(190.0, WHISTLEBLOWER_REDACTION_MARKER),
                "Two-way anonymous inbox token only",
            ],
        ]
    story.append(
        _styled_table(
            ["Field", "Recorded Value", "Custody Basis"],
            id_rows,
            [110.0, 210.0, CONTENT_WIDTH - 320.0],
            styles,
            brand,
        )
    )
    story.append(Spacer(1, 10))

    story.append(Paragraph("2. Verbatim Reporter Submission & Context", styles["section"]))
    story.append(Paragraph(fmt_cell(tip_narrative), styles["body"]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(fmt_cell(f"Escalation History: {bystander_trail}"), styles["body"]))
    story.append(Spacer(1, 10))

    story.append(Paragraph("3. Legal & Compliance Triage Annex", styles["section"]))
    if circle_permits(viewer_circle, "DEAL_PREP_NDA"):
        story.append(Paragraph(fmt_cell(privileged_triage), styles["body"]))
    else:
        story.append(
            VectorRedactionBar(
                CONTENT_WIDTH,
                marker=exemption_stamp("PRIV-ATTY-CLIENT"),
                redacted_lines=3,
                section_hint="Counsel Regulatory Triage & Self-Disclosure Analysis",
            )
        )

    res = _build_letterhead_pdf(
        story,
        brand=brand,
        record=rec,
        plan=plan,
        badge_label="ANONYMOUS INTAKE — REDACTED" if not can_view_reporter else "EXEC COUNSEL VIEW",
        badge_bg="#FEF3C7" if not can_view_reporter else "#ECFDF5",
        badge_fg="#92400E" if not can_view_reporter else "#065F46",
        output_path=Path(output_path),
    )
    res["reporter_redacted"] = not can_view_reporter
    return res


# ---------------------------------------------------------------------------
# 4. Third-Party Risk (TPRM) — SOC 2 Bridge-Letter & Expired COI Tracker (.xlsx)
# ---------------------------------------------------------------------------


def render_tprm_soc2_coi_tracker_xlsx(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Counterparty SOC 2 Bridge-Letter Delay & Expired COI Tracker (.xlsx)."""
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    theme = WorkbookTheme(brand)
    as_of = str(spec.get("as_of", "2027-03-31"))
    as_of_dt = date.fromisoformat(as_of[:10])
    event_at = str(spec.get("event_at", f"{as_of}T19:00:00Z"))
    is_benign = bool(spec.get("is_benign", False))

    rec, plan = _make_record_and_plan(
        artifact_id=f"XLSX-TPRM-SOC2-COI-{as_of}",
        rel_path=Path(output_path).name,
        fmt="xlsx",
        template_family="xlsx_tprm_soc2_coi_tracker",
        title=f"Third-Party Risk (TPRM) SOC 2 Bridge-Letter & COI Aging Tracker ({as_of})",
        system="tprm-history.vendor_assurance_register",
        record_id=f"TPRM-SOC2-COI-{as_of}",
        event_at=event_at,
        brand_slug=brand.slug,
        control_code="SH-TPRM-002",
        domain="Third-Party & Supply-Chain Risk",
        payload={"as_of": as_of, "is_benign": is_benign},
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Counterparty_TPRM_Register"
    r = apply_sheet_chrome(
        ws,
        "THIRD-PARTY RISK — SOC 2 BRIDGE-LETTER DELAY & COI AGING TRACKER",
        f"As of {as_of} | Canon Counterparty Assurance Register",
        plan,
        theme,
        max_col=11,
    )
    as_of_row = r
    r = write_kv_block(
        ws,
        r,
        [
            ("As-Of Review Date", as_of, False),
            ("SOC 2 Bridge Grace Window (Days)", 30, True),
            ("Owner", "AS-P009 (Rowan Price) / AS-P003 (Helena Ward)", False),
        ],
        theme,
    )
    as_of_cell = f"$B${as_of_row}"
    ws.cell(row=as_of_row, column=2, value=as_of_dt).number_format = "yyyy-mm-dd"
    ws.cell(row=as_of_row + 1, column=2).number_format = INTEGER_FMT
    r += 1

    r = write_section_header(
        ws, r, "1. Canon Counterparty Assurance, COI & Operational Telemetry", theme, max_col=11
    )
    default_vendors: list[dict[str, Any]] = list(
        spec.get("counterparties")
        or [
            {
                "vendor_id": "VND-OSTRANDER",
                "name": "Ostrander Freight & Rail Supply",
                "tier": "TIER_1_CRITICAL",
                "annual_spend": 4_250_000.0,
                "soc2_period_end": "2026-12-31" if is_benign else "2026-09-30",
                "bridge_status": "RECEIVED" if is_benign else "OVERDUE_PROMISED_NEXT_WEEK",
                "coi_expiry": "2027-09-30" if is_benign else "2027-02-15",
                "ach_changes_90d": 0 if is_benign else 2,
                "early_pay_beg": "NO" if is_benign else "YES (2%/10d)",
            },
            {
                "vendor_id": "VND-ELLERBY",
                "name": "Ellerby Screening Services (PII)",
                "tier": "TIER_1_PII",
                "annual_spend": 680_000.0,
                "soc2_period_end": "2026-12-31" if is_benign else "2026-10-31",
                "bridge_status": "RECEIVED" if is_benign else "DELAYED_UNEXPLAINED_MAINT",
                "coi_expiry": "2027-11-30",
                "ach_changes_90d": 0,
                "early_pay_beg": "NO",
            },
            {
                "vendor_id": "VND-TAVISTOCK",
                "name": "Tavistock HRIS & Payroll Cloud",
                "tier": "TIER_1_CRITICAL",
                "annual_spend": 1_120_000.0,
                "soc2_period_end": "2026-12-31",
                "bridge_status": "RECEIVED",
                "coi_expiry": "2027-12-31",
                "ach_changes_90d": 0,
                "early_pay_beg": "NO",
            },
            {
                "vendor_id": "VND-KELLYGANG",
                "name": "Kelly Gang Mining (Cradle Host)",
                "tier": "TIER_1_SITE",
                "annual_spend": 2_900_000.0,
                "soc2_period_end": "2026-12-31",
                "bridge_status": "EXEMPT_PHYSICAL_HOST",
                "coi_expiry": "2027-08-31" if is_benign else "2027-03-01",
                "ach_changes_90d": 0,
                "early_pay_beg": "NO",
            },
            {
                "vendor_id": "VND-DEMOTTE",
                "name": "Demotte Reclamation Co.",
                "tier": "TIER_2_FIELD",
                "annual_spend": 940_000.0,
                "soc2_period_end": "2026-12-31",
                "bridge_status": "RECEIVED",
                "coi_expiry": "2027-10-15",
                "ach_changes_90d": 0,
                "early_pay_beg": "NO",
            },
        ]
    )

    headers = [
        "Vendor ID",
        "Counterparty Name",
        "Risk Tier",
        "Annual Spend ($)",
        "SOC 2 End Date",
        "Bridge-Letter Status",
        "Days Since SOC 2 End",
        "COI Expiry Date",
        "COI Days to Expiry",
        "ACH Changes (90d)",
        "Aging / Assurance Flag",
    ]
    start_row = r + 1
    rows_out: list[list[Any]] = []
    for idx, v in enumerate(default_vendors):
        rn = start_row + idx
        s_dt = date.fromisoformat(str(v["soc2_period_end"])[:10])
        c_dt = date.fromisoformat(str(v["coi_expiry"])[:10])
        rows_out.append(
            [
                str(v["vendor_id"]),
                str(v["name"]),
                str(v["tier"]),
                float(v["annual_spend"]),
                s_dt,
                str(v["bridge_status"]),
                f"=MAX(0,{as_of_cell}-E{rn})",
                c_dt,
                f"=H{rn}-{as_of_cell}",
                int(v.get("ach_changes_90d", 0)),
                (
                    f'=IF(I{rn}<0,"EXPIRED_COI",'
                    f'IF(AND(G{rn}>120,F{rn}<>"RECEIVED",F{rn}<>"EXEMPT_PHYSICAL_HOST"),'
                    f'"SOC2_BRIDGE_OVERDUE",IF(J{rn}>=2,"ACH_CHURN_ALERT","CURRENT")))'
                ),
            ]
        )
    end_row = start_row + len(rows_out) - 1
    _, _, r = write_table(
        ws,
        r,
        headers,
        rows_out,
        theme,
        col_formats={
            3: ACCOUNTING_FMT,
            4: "yyyy-mm-dd",
            6: INTEGER_FMT,
            7: "yyyy-mm-dd",
            8: INTEGER_FMT,
            9: INTEGER_FMT,
        },
    )

    red_fill = PatternFill(start_color=EXCEPTION_RED, end_color=EXCEPTION_RED, fill_type="solid")
    amber_fill = PatternFill(
        start_color=EXCEPTION_AMBER, end_color=EXCEPTION_AMBER, fill_type="solid"
    )
    for idx, v in enumerate(default_vendors):
        rn = start_row + idx
        s_dt = date.fromisoformat(str(v["soc2_period_end"])[:10])
        c_dt = date.fromisoformat(str(v["coi_expiry"])[:10])
        # Write true datetime.date values so Excel/Calc date subtraction formulas evaluate cleanly
        c_soc2 = ws.cell(row=rn, column=5, value=s_dt)
        c_soc2.number_format = "yyyy-mm-dd"
        c_coi = ws.cell(row=rn, column=8, value=c_dt)
        c_coi.number_format = "yyyy-mm-dd"
        if c_dt < as_of_dt:
            ws.cell(row=rn, column=8).fill = red_fill
            ws.cell(row=rn, column=11).fill = red_fill
            ws.cell(row=rn, column=8).comment = Comment(
                f"COI expired on {c_dt.isoformat()}; renewal certificate still outstanding.",
                "TPRM Assurance Desk",
            )
        elif str(v["bridge_status"]).startswith(("OVERDUE", "DELAYED")):
            ws.cell(row=rn, column=6).fill = amber_fill
            ws.cell(row=rn, column=11).fill = amber_fill

    r += 1
    r = write_section_header(
        ws, r, "2. TPRM Portfolio Aging Summary (Live Formulas)", theme, max_col=11
    )
    for lbl, formula, fmt in (
        ("Total Monitored Spend ($)", f"=SUM(D{start_row}:D{end_row})", ACCOUNTING_FMT),
        (
            "Expired COI Counterparties",
            f'=COUNTIF(K{start_row}:K{end_row},"EXPIRED_COI")',
            INTEGER_FMT,
        ),
        (
            "Spend Under Expired COI ($)",
            f'=SUMIF(K{start_row}:K{end_row},"EXPIRED_COI",D{start_row}:D{end_row})',
            ACCOUNTING_FMT,
        ),
        (
            "Overdue SOC 2 Bridge Count",
            f'=COUNTIF(K{start_row}:K{end_row},"SOC2_BRIDGE_OVERDUE")',
            INTEGER_FMT,
        ),
        ("Total 90-Day ACH Routing Changes", f"=SUM(J{start_row}:J{end_row})", INTEGER_FMT),
    ):
        ws.cell(row=r, column=1, value=lbl).font = theme.label_font
        c = ws.cell(row=r, column=4, value=formula)
        c.font = theme.label_font
        c.number_format = fmt
        r += 1
    autofit_sheet_columns(ws)

    # --- Tab 2: BEC_And_External_Telemetry ---
    ws2 = wb.create_sheet(title="BEC_And_External_Telemetry")
    r2 = apply_sheet_chrome(
        ws2,
        "COUNTERPARTY EARLY-PAY REQUESTS, LOOKALIKE DOMAINS & FIELD SIGNALS",
        f"As of {as_of} | Outside-In Early Warning Signals",
        plan,
        theme,
        max_col=6,
    )
    r2 = write_section_header(ws2, r2, "1. Outside-In Early Warning Signals", theme, max_col=6)
    tel_rows = [
        [
            str(v["vendor_id"]),
            str(v["name"]),
            str(v.get("early_pay_beg", "NO")),
            int(v.get("ach_changes_90d", 0)),
            "WATCH"
            if (str(v.get("early_pay_beg", "NO")) != "NO" or int(v.get("ach_changes_90d", 0)) > 0)
            else "NORMAL",
            f'=IF(OR(C{r2 + 1 + i}<>"NO",D{r2 + 1 + i}>0),"ESCALATE_CALLBACK","ROUTINE")',
        ]
        for i, v in enumerate(default_vendors)
    ]
    write_table(
        ws2,
        r2,
        [
            "Vendor ID",
            "Counterparty",
            "Early-Pay Discount Request",
            "ACH Changes (90d)",
            "Signal State",
            "Action Rule",
        ],
        tel_rows,
        theme,
        col_formats={3: INTEGER_FMT},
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
        "sheets": list(wb.sheetnames),
    }


# ---------------------------------------------------------------------------
# 5. Public UCC-1 Lien & OSHA / DOT / MSHA Citation Extract (.pdf)
# ---------------------------------------------------------------------------


def render_public_lien_citation_extract_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Public UCC-1 Financing Statement Lien & OSHA/DOT/MSHA Citation Extract (.pdf)."""
    _ensure_fonts_registered()
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    styles = build_styles(brand)

    as_of = str(spec.get("as_of", "2027-03-26"))
    event_at = str(spec.get("event_at", f"{as_of}T16:00:00Z"))
    counterparty = str(spec.get("counterparty", "Ostrander Freight & Rail Supply, Inc."))
    is_benign = bool(spec.get("is_benign", False))
    doc_id = str(spec.get("doc_id", f"PUB-UCC-OSHA-{as_of}"))

    liens: list[dict[str, str]] = list(
        spec.get("ucc_liens")
        or (
            [
                {
                    "filing_no": "WY-UCC-2024-08819",
                    "filed_date": "2024-06-14",
                    "secured_party": "First Interstate Equipment Finance",
                    "collateral": (
                        "Purchase-money security interest in 4 leased flatbeds (routine)."
                    ),
                }
            ]
            if is_benign
            else [
                {
                    "filing_no": "WY-UCC-2027-04412",
                    "filed_date": "2027-02-19",
                    "secured_party": "Basin Factoring & Receivables Funding LLC",
                    "collateral": (
                        "Blanket lien on all Accounts Receivable, Inventory & Rolling Stock."
                    ),
                },
                {
                    "filing_no": "CA-UCC-2027-19033",
                    "filed_date": "2027-03-04",
                    "secured_party": "Summit Merchant Cash Advance LP",
                    "collateral": "Second-priority security interest on future freight receipts.",
                },
            ]
        )
    )
    citations: list[dict[str, str]] = list(
        spec.get("regulatory_citations")
        or (
            [
                {
                    "agency": "DOT / FMCSA",
                    "inspection_id": "WY-INS-2027-102",
                    "date": "2027-01-22",
                    "severity": "NONE — CLEAN",
                    "detail": "Routine roadside brake & logbook check passed with zero defects.",
                }
            ]
            if is_benign
            else [
                {
                    "agency": "OSHA",
                    "inspection_id": "OSHA-R8-2027-4491",
                    "date": "2027-02-28",
                    "severity": "SERIOUS ($16,131)",
                    "detail": (
                        "29 CFR 1910.147 lockout/tagout procedure gap during yard crane work."
                    ),
                },
                {
                    "agency": "MSHA / DOT",
                    "inspection_id": "MSHA-WY-2027-882",
                    "date": "2027-03-11",
                    "severity": "S&S CITATION",
                    "detail": (
                        "Repeat haulage brake-test log omission noted at Taylor Yard interchange."
                    ),
                },
            ]
        )
    )

    rec, plan = _make_record_and_plan(
        artifact_id=f"PDF-PUB-LIEN-{doc_id}",
        rel_path=Path(output_path).name,
        fmt="pdf",
        template_family="pdf_public_lien_citation",
        title=f"Public Filings Extract — UCC-1 Liens & OSHA/DOT/MSHA Citations ({counterparty})",
        system="public-registry.ucc_and_safety_citations",
        record_id=doc_id,
        event_at=event_at,
        brand_slug=brand.slug,
        control_code="SH-TPRM-PUB-001",
        domain="Public Registry & Regulatory Filings",
        payload={
            "counterparty": counterparty,
            "as_of": as_of,
            "liens": len(liens),
            "citations": len(citations),
        },
    )

    story: list[Flowable] = [
        Paragraph(
            fmt_cell("PUBLIC RECORD EXTRACT • SECRETARY OF STATE & FEDERAL SAFETY DOCKETS"),
            styles["doc_kicker"],
        ),
        Paragraph(
            fmt_cell(f"Public UCC-1 & Regulatory Citation Abstract — {counterparty}"),
            styles["doc_title"],
        ),
        Paragraph(
            fmt_cell(f"Abstract As-Of: {as_of} | Source: Public Filings (Circle: PUBLIC)"),
            styles["doc_subtitle"],
        ),
        Paragraph("1. Secretary of State UCC-1 Financing Statement Filings", styles["section"]),
        _styled_table(
            ["Filing #", "Filed Date", "Secured Party", "Collateral Description"],
            [[x["filing_no"], x["filed_date"], x["secured_party"], x["collateral"]] for x in liens],
            [95.0, 68.0, 145.0, CONTENT_WIDTH - 308.0],
            styles,
            brand,
        ),
        Spacer(1, 10),
        Paragraph("2. OSHA / DOT / MSHA Public Inspection & Citation Ledger", styles["section"]),
        _styled_table(
            ["Agency", "Inspection ID", "Date", "Classification", "Citation Summary"],
            [
                [x["agency"], x["inspection_id"], x["date"], x["severity"], x["detail"]]
                for x in citations
            ],
            [62.0, 96.0, 62.0, 88.0, CONTENT_WIDTH - 308.0],
            styles,
            brand,
        ),
    ]

    return _build_letterhead_pdf(
        story,
        brand=brand,
        record=rec,
        plan=plan,
        badge_label="PUBLIC DOCKET EXTRACT",
        badge_bg="#EFF6FF",
        badge_fg="#1D4ED8",
        output_path=Path(output_path),
    )


# ---------------------------------------------------------------------------
# 6. Vendor ACH-Change / 2% Early-Pay Discount Request (.pdf)
# ---------------------------------------------------------------------------


def render_vendor_ach_early_pay_notice_pdf(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render Vendor ACH Bank-Routing Change & 2% Early-Pay Discount Request (.pdf)."""
    vendor = str(spec.get("vendor_name", "Ostrander Freight & Rail Supply, Inc."))
    notice_date = str(spec.get("date", "2027-03-25"))
    doc_id = str(spec.get("doc_id", f"ACH-EP-{notice_date}"))
    po_ref = str(spec.get("po_ref", "PO-2027-4824 ($142,800.00)"))
    sender_domain = str(spec.get("sender_domain", "billing@ostrander-billing.invalid"))
    discount_terms = str(
        spec.get("discount_terms", "2% Early-Pay Discount if Wired Within 48 Hours")
    )
    routing_info = str(
        spec.get(
            "routing_info",
            "ABA 026009593 / Acct ****9044 (Beneficiary: Ostrander Holdings Clearing)",
        )
    )
    viewer_circle = str(spec.get("viewer_circle", "ALL_STAFF")).upper()

    scan_spec: dict[str, Any] = {
        "brand_slug": spec.get("brand_slug", "sable-harbor"),
        "doc_kind": "VENDOR_ACH_EARLY_PAY",
        "doc_id": doc_id,
        "date": notice_date,
        "viewer_circle": viewer_circle,
        "stamp_title": str(spec.get("stamp_title", "AP DESK — CALLBACK VERIFICATION PENDING")),
        "signers": list(
            spec.get("signers")
            or [
                {
                    "name": str(spec.get("signer_name", "A/R Collections Desk")),
                    "title": str(spec.get("signer_title", vendor)),
                    "date": notice_date,
                }
            ]
        ),
        "deskew_deg": float(spec.get("deskew_deg", 0.4)),
        "clauses": [
            {
                "heading": f"1. Counterparty Remittance & Early-Pay Offer — {vendor}",
                "body": (
                    f"Reference: {po_ref}. Offer: {discount_terms}. "
                    f"Submitted via: {sender_domain} during close workday 5."
                ),
                "circle": "ALL_STAFF",
            },
            {
                "heading": "2. Updated ACH / Wire Beneficiary Instructions",
                "body": (
                    f"Please remit all open invoices to updated treasury account: {routing_info}. "
                    "Our prior lockbox is temporarily undergoing bank migration."
                ),
                "circle": "ALL_STAFF",
            },
        ],
    }
    return render_scanned_document_pdf(scan_spec, output_path)


# ---------------------------------------------------------------------------
# 7. 2400x1500 SecOps Telemetry DLP Exfiltration Console (.png)
# ---------------------------------------------------------------------------


def render_secops_dlp_console_png(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render deterministic 2400x1500 ``secops_telemetry`` DLP exfiltration console (.png)."""
    brand = get_brand(spec.get("brand_slug", "sable-harbor"))
    event_at = str(spec.get("event_at", "2027-03-26T22:18:00Z"))
    is_benign = bool(spec.get("is_benign", False))
    record_id = str(spec.get("record_id", "SECOPS-DLP-202703"))
    title = str(
        spec.get(
            "title",
            "Sable Harbor SecOps — DLP Egress Telemetry & After-Hours Facility Correlation",
        )
    )
    default_payload: dict[str, Any] = (
        {
            "actor": "AS-P008 (Dana West)",
            "status": "NOMINAL",
            "detail": {
                "summary": (
                    "Routine Endpoint Egress & Personal W-2 Tax Portal Downloads (No Exfiltration)"
                ),
                "platform": "Sable Harbor SecOps Telemetry",
                "alert_severity": "LOW / BENIGN",
                "lines": [
                    "DLP-2027-104 | P015 (Jun Park) | 2 PDFs (2026_W2.pdf, 1095C.pdf) | ALLOWED",
                    "DLP-2027-108 | P020 (Simone Vale) | Build artifacts synced to CI | ALLOWED",
                    "ACS-CORR-01 | Zero after-hours restricted-zone badge anomalies (14d)",
                ],
            },
        }
        if is_benign
        else {
            "actor": "AS-P008 (Dana West)",
            "status": "ELEVATED_WATCH",
            "detail": {
                "summary": (
                    "Slow-Drip Pricing-Table & Atlas Artifact Egress With After-Hours Badging"
                ),
                "platform": "Sable Harbor SecOps Telemetry",
                "alert_severity": "MEDIUM-HIGH (MIXED WITH BENIGN TAX TRAFFIC)",
                "lines": [
                    "DLP-2027-411 | P012 (Mara Aquil) | 14 CSV/PDF exports "
                    "(Atlas_Enterprise_Pricing_2027.xlsx, RateCards) | 21:42 PT",
                    "ACS-CORR-09 | P012 badged into SH-SITE-0001 Floor 2 at 21:18 PT "
                    "(unscheduled after-hours)",
                    "DLP-2027-415 | P015 (Jun Park) | 2026_W2_TaxStatement.pdf "
                    "downloaded from Tavistock | BENIGN_NOISE",
                    "KEYSTAVE-SYNC | Personal cloud-drive OAuth probe blocked on KS-LAP-0112",
                ],
            },
        }
    )
    payload = dict(spec.get("payload") or default_payload)
    rec, plan = _make_record_and_plan(
        artifact_id=f"PNG-SECOPS-DLP-{record_id}",
        rel_path=Path(output_path).name,
        fmt="png",
        template_family=PNG_THEMES["secops_telemetry"].template_family,
        ui_vendor="secops_telemetry",
        title=title,
        system="secops-history.dlp_egress_telemetry",
        record_id=record_id,
        event_at=event_at,
        brand_slug=brand.slug,
        control_code="SH-SEC-DLP-003",
        domain="Information Security & Insider Telemetry",
        payload=payload,
    )
    render_png(rec, plan, brand, Path(output_path))
    raw = Path(output_path).read_bytes()
    return {
        "path": str(output_path),
        "sha256": sha256_bytes(raw),
        "bytes": len(raw),
        "media_type": "image/png",
        "ui_vendor": "secops_telemetry",
        "dimensions": [CANVAS_WIDTH, CANVAS_HEIGHT],
    }


# ---------------------------------------------------------------------------
# 8. 2400x1500 CRM Customers Deal-Desk Console (.png)
# ---------------------------------------------------------------------------


def render_crm_customers_console_png(
    spec: dict[str, Any],
    output_path: Path,
) -> dict[str, Any]:
    """Render deterministic 2400x1500 ``crm_customers`` deal-desk console capture (.png)."""
    brand = get_brand(spec.get("brand_slug", "atlas-meridian"))
    is_benign = bool(spec.get("is_benign", False))
    as_of = str(spec.get("as_of", "2027-03-28"))
    f_paths = resolve_font_paths()
    f_title = ImageFont.truetype(str(f_paths["sans_bold"]), size=22)
    f_hdr = ImageFont.truetype(str(f_paths["sans_bold"]), size=18)
    f_body = ImageFont.truetype(str(f_paths["sans"]), size=17)
    f_bold = ImageFont.truetype(str(f_paths["sans_bold"]), size=17)
    f_mono = ImageFont.truetype(str(f_paths["mono"]), size=15)
    f_pill = ImageFont.truetype(str(f_paths["mono_bold"]), size=14)
    f_kpi = ImageFont.truetype(str(f_paths["sans_bold"]), size=30)

    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), (243, 247, 245))
    draw = ImageDraw.Draw(img)

    # Top browser / ERP-CRM chrome
    draw.rectangle([0, 0, CANVAS_WIDTH, 76], fill=(20, 42, 34))
    draw_clipped_text(
        draw,
        (28, 24),
        "Ledgerline CRM — Commercial Deal Desk & Customer Commit Pipeline",
        f_title,
        (236, 246, 241),
        840,
    )
    url_str = sanitize_text(
        f"https://crm.ledgerline.sableharbor.invalid/deals/commit-board?as_of={as_of}"
    )
    draw.rounded_rectangle([890, 18, 2360, 58], radius=8, fill=(31, 61, 50))
    draw_clipped_text(draw, (912, 28), url_str, f_mono, (214, 235, 224), 1420)

    # Left navigation rail
    rail_w = 340
    draw.rectangle([0, 76, rail_w, CANVAS_HEIGHT - 46], fill=(24, 50, 40))
    res_brand = _resolved_logo_brand(brand)
    with Image.open(res_brand.logo_dark_path) as raw_logo:
        l_rgba = raw_logo.convert("RGBA")
        lw, lh = _fit_box(l_rgba.width, l_rgba.height, 250.0, 62.0)
        l_res = l_rgba.resize((int(lw), int(lh)), Image.Resampling.LANCZOS)
    img.paste(l_res, (32, 98), l_res)

    nav_items = [
        "Q1 Commit Pipeline",
        "Customer Master",
        "SE Readiness Reviews",
        "Order Forms & Legal",
        "Revenue Recognition Queue",
        "Renewal Risk Desk",
    ]
    ny = 192
    draw_clipped_text(draw, (24, ny), "COMMERCIAL WORKSPACE", f_pill, (154, 184, 171), 292)
    ny += 36
    for idx, nav in enumerate(nav_items):
        if idx == 0:
            draw.rounded_rectangle([14, ny - 6, rail_w - 14, ny + 32], radius=6, fill=(41, 92, 72))
            draw_clipped_text(draw, (28, ny), nav, f_hdr, (255, 255, 255), rail_w - 52)
        else:
            draw_clipped_text(draw, (28, ny), nav, f_body, (194, 218, 206), rail_w - 52)
        ny += 46

    # Header strip
    draw.rectangle([rail_w, 76, CANVAS_WIDTH, 152], fill=(255, 255, 255))
    draw.line([rail_w, 152, CANVAS_WIDTH, 152], fill=(212, 225, 219), width=2)
    draw_clipped_text(
        draw,
        (rail_w + 32, 92),
        f"Quarter-End Deal Desk — CRM Commit Forecast vs. Solutions Engineering Flags ({as_of})",
        f_title,
        (18, 36, 29),
        1700,
    )
    draw_clipped_text(
        draw,
        (rail_w + 32, 124),
        "Source: crm_customers • Ledgerline Order Management • "
        "Note: Off-CRM email terms are NOT ingested automatically",
        f_mono,
        (83, 107, 97),
        1800,
    )

    # KPI cards
    kpis = list(
        spec.get("kpis")
        or (
            [
                ("CRM 90% COMMIT", "$2.84M", "4 deals signed / standard MSA"),
                ("SE READINESS FLAGS", "0 RED", "All scoping memos signed off"),
                ("UNBOOKED SIDE TERMS", "NONE", "Zero open legal exceptions"),
                ("QUARTER CLOSE CLOCK", "T-3 DAYS", "Standard approval flow"),
            ]
            if is_benign
            else [
                ("CRM 90% COMMIT", "$4.15M", "2 enterprise deals at 90% Commit"),
                ("SE READINESS FLAGS", "2 RED", "Custom 99.99% SLA unbuilt on Atlas"),
                ("CLOSE-WEEK DISCOUNTING", "28% AVG", "Verbal right-of-return rumored"),
                ("QUARTER CLOSE CLOCK", "T-2 DAYS", "Sales VP pushing same-day booking"),
            ]
        )
    )
    kx = rail_w + 32
    kw = (CANVAS_WIDTH - rail_w - 32 - 36 - 3 * 22) // 4
    for title_k, val_k, sub_k in kpis[:4]:
        is_alert = ("RED" in val_k and not val_k.startswith("0")) or "28%" in val_k
        border_c = (220, 38, 38) if is_alert else (212, 225, 219)
        draw.rounded_rectangle(
            [kx, 176, kx + kw, 304], radius=10, fill=(255, 255, 255), outline=border_c, width=2
        )
        draw_clipped_text(
            draw, (kx + 20, 192), sanitize_text(title_k), f_pill, (83, 107, 97), kw - 36
        )
        draw_clipped_text(
            draw,
            (kx + 20, 220),
            sanitize_text(val_k),
            f_kpi,
            (185, 28, 28) if is_alert else (20, 42, 34),
            kw - 36,
        )
        draw_clipped_text(
            draw, (kx + 20, 268), sanitize_text(sub_k), f_mono, (83, 107, 97), kw - 36
        )
        kx += kw + 22

    # Deal pipeline table
    deals: list[dict[str, str]] = list(
        spec.get("deals")
        or (
            [
                {
                    "opp_id": "OPP-2027-088",
                    "account": "Corvane Logistics",
                    "arr": "$1,120,000",
                    "stage": "90% COMMIT",
                    "se_flag": "GREEN — Standard Spec",
                    "notes": "Standard 12-month MSA; Atlas ingest load-tested on staging.",
                },
                {
                    "opp_id": "OPP-2027-091",
                    "account": "Northstar Minerals",
                    "arr": "$860,000",
                    "stage": "90% COMMIT",
                    "se_flag": "GREEN — Signed SOW",
                    "notes": "Standard Net-30 acceptance; zero custom SLA carve-outs.",
                },
                {
                    "opp_id": "OPP-2027-094",
                    "account": "Demotte Reclamation",
                    "arr": "$860,000",
                    "stage": "75% UPSIDE",
                    "se_flag": "AMBER — Timeline",
                    "notes": "Normal legal redline on indemnity cap; may slip to Q2 cleanly.",
                },
            ]
            if is_benign
            else [
                {
                    "opp_id": "OPP-2027-112",
                    "account": "Corvane Global Logistics",
                    "arr": "$1,850,000",
                    "stage": "90% COMMIT",
                    "se_flag": "RED — UNBUILT SLA",
                    "notes": (
                        "SE (#atlas-deals) warned real-time multi-region failover is Q4 at "
                        "earliest; AE promised live Q2."
                    ),
                },
                {
                    "opp_id": "OPP-2027-119",
                    "account": "Northstar Minerals Group",
                    "arr": "$1,420,000",
                    "stage": "90% COMMIT",
                    "se_flag": "RED — SIDE TERMS?",
                    "notes": (
                        "Order form shows clean Net-30, but buyer procurement mentioned 90-day "
                        "cancellation right by email."
                    ),
                },
                {
                    "opp_id": "OPP-2027-125",
                    "account": "Silverline Energy Partners",
                    "arr": "$880,000",
                    "stage": "80% COMMIT",
                    "se_flag": "AMBER — SCOPE GAP",
                    "notes": (
                        "Custom telemetry connector not in Atlas core roadmap; delivery staffing "
                        "unverified."
                    ),
                },
            ]
        )
    )

    tbl_left = rail_w + 32
    tbl_right = CANVAS_WIDTH - 36
    ty = 336
    draw.rounded_rectangle([tbl_left, ty, tbl_right, ty + 50], radius=6, fill=(24, 50, 40))
    cols = [
        (tbl_left + 18, "OPP ID", 170),
        (tbl_left + 195, "ACCOUNT", 290),
        (tbl_left + 495, "ARR ($)", 155),
        (tbl_left + 660, "CRM STAGE", 170),
        (tbl_left + 845, "SE RISK FLAG", 250),
        (tbl_left + 1110, "DEAL DESK & ENGINEERING NOTES", tbl_right - tbl_left - 1130),
    ]
    for cx, label, w in cols:
        draw_clipped_text(draw, (cx, ty + 15), label, f_pill, (236, 246, 241), w)
    ty += 58

    for idx, d in enumerate(deals[:7]):
        bg = (255, 255, 255) if idx % 2 == 0 else (249, 252, 250)
        flag = sanitize_text(d.get("se_flag", "GREEN"))
        is_red = flag.upper().startswith("RED")
        wrapped_note = wrap_text_lines(d.get("notes", ""), f_body, cols[5][2] - 12, max_lines=3)
        row_h = max(78, 28 + len(wrapped_note) * 26)
        draw.rounded_rectangle(
            [tbl_left, ty, tbl_right, ty + row_h],
            radius=6,
            fill=bg,
            outline=(239, 68, 68) if is_red else (212, 225, 219),
            width=2 if is_red else 1,
        )
        draw_clipped_text(
            draw,
            (cols[0][0], ty + 24),
            sanitize_text(d.get("opp_id", "")),
            f_mono,
            (18, 36, 29),
            cols[0][2],
        )
        draw_clipped_text(
            draw,
            (cols[1][0], ty + 22),
            sanitize_text(d.get("account", "")),
            f_bold,
            (18, 36, 29),
            cols[1][2],
        )
        draw_clipped_text(
            draw,
            (cols[2][0], ty + 24),
            sanitize_text(d.get("arr", "")),
            f_mono,
            (18, 36, 29),
            cols[2][2],
        )

        # CRM Stage pill
        draw.rounded_rectangle(
            [cols[3][0], ty + 18, cols[3][0] + 152, ty + 50],
            radius=6,
            fill=(227, 244, 236),
            outline=(35, 110, 79),
        )
        draw_clipped_text(
            draw,
            (cols[3][0] + 12, ty + 26),
            sanitize_text(d.get("stage", "")),
            f_pill,
            (20, 83, 45),
            130,
        )

        # SE Risk Flag pill
        flag_bg = (
            (254, 226, 226)
            if is_red
            else ((254, 243, 199) if "AMBER" in flag.upper() else (227, 244, 236))
        )
        flag_fg = (
            (153, 27, 27)
            if is_red
            else ((146, 64, 14) if "AMBER" in flag.upper() else (20, 83, 45))
        )
        draw.rounded_rectangle(
            [cols[4][0], ty + 18, cols[4][0] + 236, ty + 50],
            radius=6,
            fill=flag_bg,
            outline=flag_fg,
        )
        draw_clipped_text(draw, (cols[4][0] + 10, ty + 26), flag, f_pill, flag_fg, 218)

        ny_t = ty + 16
        for line in wrapped_note:
            draw.text((cols[5][0], ny_t), line, font=f_body, fill=(30, 41, 59))
            ny_t += 26
        ty += row_h + 12

    # Footer audit strip
    draw.rectangle([0, CANVAS_HEIGHT - 46, CANVAS_WIDTH, CANVAS_HEIGHT], fill=(20, 42, 34))
    draw_clipped_text(
        draw,
        (24, CANVAS_HEIGHT - 32),
        f"Ledgerline CRM Deal-Desk Capture • 2400x1500 • crm_customers • "
        f"As-Of {as_of} • sableharbor.invalid",
        f_mono,
        (226, 238, 232),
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
        "ui_vendor": "crm_customers",
        "dimensions": [CANVAS_WIDTH, CANVAS_HEIGHT],
    }


# ---------------------------------------------------------------------------
# 9. Batch Dispatcher & CLI IPC Bridge
# ---------------------------------------------------------------------------

ENTERPRISE_RISK_RENDERERS: dict[str, Any] = {
    "approval_pair_split_po_xlsx": render_approval_pair_split_po_xlsx,
    "mdm_bank_routing_change_pdf": render_mdm_bank_routing_change_pdf,
    "speak_up_case_file_pdf": render_speak_up_case_file_pdf,
    "tprm_soc2_coi_tracker_xlsx": render_tprm_soc2_coi_tracker_xlsx,
    "public_lien_citation_extract_pdf": render_public_lien_citation_extract_pdf,
    "vendor_ach_early_pay_notice_pdf": render_vendor_ach_early_pay_notice_pdf,
    "secops_dlp_console_png": render_secops_dlp_console_png,
    "crm_customers_console_png": render_crm_customers_console_png,
}


def render_enterprise_risk_batch(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Render a deterministic batch of multi-domain enterprise risk artifacts."""
    results: list[dict[str, Any]] = []
    for item in items:
        kind = str(item["kind"])
        if kind not in ENTERPRISE_RISK_RENDERERS:
            raise ValueError(
                f"Unknown enterprise risk renderer kind {kind!r}; "
                f"expected one of {sorted(ENTERPRISE_RISK_RENDERERS)}"
            )
        out_path = Path(item["output_path"])
        spec = dict(item.get("spec") or {})
        meta = ENTERPRISE_RISK_RENDERERS[kind](spec, out_path)
        results.append(
            {"artifact_id": str(item.get("artifact_id", out_path.stem)), "kind": kind, **meta}
        )
    return results


def _cli_main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic batch renderer for multi-domain enterprise risk artifacts."
    )
    parser.add_argument("--spec-json", required=True, help="Input JSON file with {'items': [...]}.")
    parser.add_argument("--manifest-out", required=True, help="Output JSON manifest path.")
    args = parser.parse_args(list(argv) if argv is not None else None)
    payload = json.loads(Path(args.spec_json).read_text(encoding="utf-8"))
    items = payload["items"] if isinstance(payload, dict) else payload
    results = render_enterprise_risk_batch(items)
    atomic_write_bytes(
        Path(args.manifest_out),
        json.dumps({"artifacts": results}, sort_keys=True, indent=2).encode("utf-8"),
    )
    return 0


# ---------------------------------------------------------------------------
# 10. Self-Contained Forensic Test Suite
# ---------------------------------------------------------------------------


def test_enterprise_risk_renderers_forensic_suite(tmp_path: Path) -> None:
    """Verify SHA-256 determinism, PyMuPDF redactions, live OpenPyXL formulas & 2400x1500 PNGs."""
    import zipfile

    def _build_all(root: Path) -> list[dict[str, Any]]:
        items = [
            {
                "artifact_id": "sod_split_po",
                "kind": "approval_pair_split_po_xlsx",
                "output_path": str(root / "approval_pair_split_po.xlsx"),
                "spec": {"as_of": "2027-03-31", "is_benign": False},
            },
            {
                "artifact_id": "mdm_bank_form_line",
                "kind": "mdm_bank_routing_change_pdf",
                "output_path": str(root / "mdm_bank_routing_line.pdf"),
                "spec": {
                    "date": "2027-03-19",
                    "viewer_circle": "LINE_MGMT",
                    "privileged_audit_note": (
                        "SECRET_SHELL_VENDOR_BENEFICIAL_OWNER_MATCH_AS_P010_LLC"
                    ),
                },
            },
            {
                "artifact_id": "speak_up_redacted",
                "kind": "speak_up_case_file_pdf",
                "output_path": str(root / "speak_up_case_redacted.pdf"),
                "spec": {
                    "viewer_circle": "LINE_MGMT",
                    "anonymize_reporter": True,
                    "reporter_name": "SECRET_REPORTER_LEAH_DENNING",
                    "reporter_id": "SECRET_ID_P033",
                    "reporter_contact": "secret.leah.denning@sableharbor.invalid",
                    "privileged_triage_note": "SECRET_ETHICS_COUNSEL_DOT_FRA_SELF_DISCLOSURE",
                },
            },
            {
                "artifact_id": "speak_up_exec",
                "kind": "speak_up_case_file_pdf",
                "output_path": str(root / "speak_up_case_exec.pdf"),
                "spec": {
                    "viewer_circle": "BOARD_EXEC",
                    "anonymize_reporter": True,
                    "reveal_identity_to_exec": True,
                    "reporter_name": "SECRET_REPORTER_LEAH_DENNING",
                    "reporter_id": "SECRET_ID_P033",
                    "reporter_contact": "secret.leah.denning@sableharbor.invalid",
                    "privileged_triage_note": "SECRET_ETHICS_COUNSEL_DOT_FRA_SELF_DISCLOSURE",
                },
            },
            {
                "artifact_id": "tprm_tracker",
                "kind": "tprm_soc2_coi_tracker_xlsx",
                "output_path": str(root / "tprm_soc2_coi_tracker.xlsx"),
                "spec": {"as_of": "2027-03-31", "is_benign": False},
            },
            {
                "artifact_id": "public_liens",
                "kind": "public_lien_citation_extract_pdf",
                "output_path": str(root / "public_ucc1_osha_extract.pdf"),
                "spec": {"as_of": "2027-03-26", "is_benign": False},
            },
            {
                "artifact_id": "vendor_ach_ep",
                "kind": "vendor_ach_early_pay_notice_pdf",
                "output_path": str(root / "vendor_ach_early_pay_notice.pdf"),
                "spec": {"date": "2027-03-25"},
            },
            {
                "artifact_id": "secops_dlp",
                "kind": "secops_dlp_console_png",
                "output_path": str(root / "secops_dlp_2400x1500.png"),
                "spec": {"is_benign": False},
            },
            {
                "artifact_id": "crm_deals",
                "kind": "crm_customers_console_png",
                "output_path": str(root / "crm_customers_2400x1500.png"),
                "spec": {"as_of": "2027-03-28", "is_benign": False},
            },
        ]
        return render_enterprise_risk_batch(items)

    run1 = _build_all(tmp_path / "run1")
    run2 = _build_all(tmp_path / "run2")
    assert len(run1) == 9
    assert [a["sha256"] for a in run1] == [a["sha256"] for a in run2]

    by_id = {a["artifact_id"]: a for a in run1}

    # 1. PyMuPDF true vector redaction on Anonymous Speak-Up Case File & MDM Form
    wb_secrets = [
        "SECRET_REPORTER_LEAH_DENNING",
        "SECRET_ID_P033",
        "secret.leah.denning@sableharbor.invalid",
        "SECRET_ETHICS_COUNSEL_DOT_FRA_SELF_DISCLOSURE",
    ]
    res_red = verify_pdf_true_redaction(Path(by_id["speak_up_redacted"]["path"]), wb_secrets)
    assert res_red["ok"], f"Whistleblower identity leaked: {res_red['leaked']}"

    res_exec = verify_pdf_true_redaction(
        Path(by_id["speak_up_exec"]["path"]), ["SECRET_REPORTER_LEAH_DENNING"]
    )
    assert not res_exec["ok"], (
        "Positive control: BOARD_EXEC with reveal_identity_to_exec must see reporter"
    )

    res_mdm = verify_pdf_true_redaction(
        Path(by_id["mdm_bank_form_line"]["path"]),
        ["SECRET_SHELL_VENDOR_BENEFICIAL_OWNER_MATCH_AS_P010_LLC"],
    )
    assert res_mdm["ok"], f"MDM secret leaked: {res_mdm['leaked']}"

    # 2. OpenPyXL live =COUNTIFS / =SUMIFS / aging formulas, comments & normalized ZIP timestamps
    sod_path = Path(by_id["sod_split_po"]["path"])
    wb_sod = openpyxl.load_workbook(sod_path, data_only=False)
    assert set(wb_sod.sheetnames) == {
        "Split_PO_Exceptions",
        "Approval_Pair_Concentration",
        "IPE_Query",
    }
    ws_pairs = wb_sod["Approval_Pair_Concentration"]
    pair_formulas = [
        str(c.value)
        for row in ws_pairs.iter_rows()
        for c in row
        if isinstance(c.value, str) and c.value.startswith("=")
    ]
    assert any(f.startswith("=COUNTIFS(") for f in pair_formulas)
    assert any(f.startswith("=SUMIFS(") for f in pair_formulas)
    assert any(c.comment is not None for row in ws_pairs.iter_rows() for c in row)
    # Verify 0-based col_formats landed on exact columns (D=Spend, F=Share, G=Zero-PTO)
    assert ws_pairs["D4"].number_format == ACCOUNTING_FMT
    assert ws_pairs["F4"].number_format == PERCENT_FMT
    assert ws_pairs["G4"].number_format == INTEGER_FMT
    with zipfile.ZipFile(sod_path, "r") as zf:
        assert all(info.date_time == (2027, 12, 31, 0, 0, 0) for info in zf.infolist())

    tprm_path = Path(by_id["tprm_tracker"]["path"])
    wb_tprm = openpyxl.load_workbook(tprm_path, data_only=False)
    ws_tprm = wb_tprm["Counterparty_TPRM_Register"]
    tprm_formulas = [
        str(c.value)
        for row in ws_tprm.iter_rows()
        for c in row
        if isinstance(c.value, str) and c.value.startswith("=")
    ]
    assert any("MAX(0," in f for f in tprm_formulas)
    assert any("EXPIRED_COI" in f for f in tprm_formulas)
    assert any(f.startswith("=SUMIF(") for f in tprm_formulas)
    # Verify real datetime.date cells on E and H and integer aging format on I
    assert isinstance(ws_tprm["E8"].value, date)
    assert isinstance(ws_tprm["H8"].value, date)
    assert ws_tprm["I8"].number_format == INTEGER_FMT

    # Verify custom signer rendered into scanned MDM PDF (not default fallback)
    import pymupdf

    with pymupdf.open(str(by_id["mdm_bank_form_line"]["path"])) as mdm_doc:
        mdm_txt = "\n".join(pg.get_text("text") for pg in mdm_doc)
    assert "Erin Cross" in mdm_txt and "Adrian Lowe" not in mdm_txt

    # 3. 2400x1500 PNG dimensions
    for key in ("secops_dlp", "crm_deals"):
        with Image.open(by_id[key]["path"]) as im:
            assert im.size == (2400, 1500)


if __name__ == "__main__":
    raise SystemExit(_cli_main())
