"""Black-box acceptance tests for PDF, XLSX, PNG, EML, and LOG renderers."""

from __future__ import annotations

import re
from email.parser import BytesParser
from email.policy import default as email_default_policy
from pathlib import Path
from typing import Any

import openpyxl
import pypdf
import pypdfium2
import pytest
from openpyxl.utils import column_index_from_string
from PIL import Image

from sable_harbor.exports.safety import spreadsheet_safe_value
from tests.evidence_universe.conftest import (
    REPO_ROOT,
    build_source_record,
    call_resolve_brand,
    call_route_record,
    find_entry,
)


def _render_entry(
    entry: dict[str, Any],
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
    out_dir: Path,
    *,
    fmt_filter: str | None = None,
) -> list[tuple[Any, Path]]:
    from tools.evidence_universe.renderers import render_artifact

    rec = build_source_record(entry, source_manifest, provenance_index)
    brand = call_resolve_brand(rec)
    plans = call_route_record(rec)
    rendered: list[tuple[Any, Path]] = []
    for plan in plans:
        if fmt_filter is not None and plan.fmt != fmt_filter:
            continue
        target = out_dir / plan.rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        render_artifact(rec, plan, brand, target)
        rendered.append((plan, target))
    return rendered


@pytest.mark.parametrize(
    ("history_id", "system", "record_id", "expected_marker"),
    [
        ("history-01", "finance-history.journal_entry", "JE-ACPA-AGT-2027-Q2", None),
        ("history-02", "finance-history.journal_entry", "JE-ALS-DEP-ARU-2027-06", "PROVISIONAL"),
        ("history-01", "backup_object", "B-BOISE-V2", None),
        ("history-01", "iam005-human.local_object", "LOCAL-IAM005-TRACE-OBJECT", None),
        ("history-01", "sec001component.challenge", "UNSUPPORTED-CHALLENGE", "DESIGN_ONLY"),
        ("history-01", "bcm.business_impact", "SVC-COMPUTE", "DEFICIENCY"),
        ("history-01", "collab-history.produced_message", None, None),
        ("history-01", "privacyops.privacy_authority", None, None),
        ("history-01", "assuranceops.assurance_scope", "SCOPE-01", None),
        ("history-01", "prd.change_request", None, None),
        ("history-01", "govapp.board_decision", None, None),
        ("history-01", "logistics-history.rail_waybill", "WB-LOG-0001", None),
        ("history-01", "permitting-history.permit_application", None, None),
    ],
)
def test_pdf_renderers_valid_fonts_rasterization_and_watermarks(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
    history_id: str,
    system: str,
    record_id: str | None,
    expected_marker: str | None,
) -> None:
    """Every PDF family renders a valid PDF, embeds a TrueType font, and shows canon banners."""
    entry = find_entry(source_manifest, history_id=history_id, system=system, record=record_id)
    outputs = _render_entry(entry, source_manifest, provenance_index, tmp_path, fmt_filter="pdf")
    assert len(outputs) == 1
    plan, pdf_path = outputs[0]
    assert pdf_path.is_file()
    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-")

    # Rasterize with pypdfium2 and extract text.
    doc = pypdfium2.PdfDocument(pdf_path)
    try:
        assert len(doc) >= 1
        page = doc[0]
        bmp = page.render(scale=1.0)
        pil_img = bmp.to_pil()
        assert pil_img.width > 400 and pil_img.height > 500
        text = page.get_textpage().get_text_bounded()
    finally:
        doc.close()

    assert len(text.strip()) > 40, f"Extracted PDF text too short for {plan.template_family}"
    if expected_marker is not None:
        assert expected_marker in text.upper(), (
            f"Expected canon banner/watermark {expected_marker!r} in {system}/{record_id}"
        )

    # Confirm a resolved portable TrueType font (NotoSans, AdwaitaMono, or DejaVu) is embedded.
    reader = pypdf.PdfReader(str(pdf_path))
    fonts: set[str] = set()
    for p in reader.pages:
        res = p.get("/Resources")
        if res and "/Font" in res:
            for font_ref in res["/Font"].values():
                font_obj = font_ref.get_object()
                base_font = str(font_obj.get("/BaseFont", ""))
                fonts.add(base_font)
    expected_fonts = ("NotoSans", "AdwaitaMono", "DejaVuSans")
    assert any(name in f for f in fonts for name in expected_fonts), (
        f"Expected embedded TrueType font ({'/'.join(expected_fonts)}) in {pdf_path.name}, "
        f"found {sorted(fonts)}"
    )


_SUM_RANGE_RE = re.compile(r"SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)", re.IGNORECASE)
_DIFF_REF_RE = re.compile(r"^=([A-Z]+)(\d+)-([A-Z]+)(\d+)$", re.IGNORECASE)
_SHEET_CELL_RE = re.compile(r"^=([A-Za-z0-9_]+)!([A-Z]+)(\d+)$")


def _eval_workbook_cell(wb: openpyxl.Workbook, sheet_name: str, coord: str) -> float:
    """Evaluate simple numeric, =SUM(r1:r2), =Sheet!Cell, and =A-B cells deterministically."""
    ws = wb[sheet_name]
    val = ws[coord].value
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    assert isinstance(val, str) and val.startswith("="), (
        f"Expected numeric value or formula at {sheet_name}!{coord}, got {val!r}"
    )
    sheet_match = _SHEET_CELL_RE.match(val.strip())
    if sheet_match:
        target_sheet, col_s, row_s = sheet_match.groups()
        return _eval_workbook_cell(wb, target_sheet, f"{col_s}{row_s}")
    diff_match = _DIFF_REF_RE.match(val.strip())
    if diff_match:
        c1, r1, c2, r2 = diff_match.groups()
        return _eval_workbook_cell(wb, sheet_name, f"{c1}{r1}") - _eval_workbook_cell(
            wb, sheet_name, f"{c2}{r2}"
        )
    sum_match = re.fullmatch(r"=SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)", val.strip(), re.IGNORECASE)
    if sum_match:
        c1_s, r1_s, c2_s, r2_s = sum_match.groups()
        c1, r1 = column_index_from_string(c1_s), int(r1_s)
        c2, r2 = column_index_from_string(c2_s), int(r2_s)
        assert r1 <= r2 and c1 <= c2, f"Inverted =SUM range in {sheet_name}!{coord}: {val!r}"
        total = 0.0
        for row_i in range(r1, r2 + 1):
            for col_i in range(c1, c2 + 1):
                cell_coord = f"{openpyxl.utils.get_column_letter(col_i)}{row_i}"
                total += _eval_workbook_cell(wb, sheet_name, cell_coord)
        return total
    raise AssertionError(f"Unsupported formula in test evaluator at {sheet_name}!{coord}: {val!r}")


def _assert_sum_formulas_well_formed(wb: openpyxl.Workbook, xlsx_name: str) -> None:
    """Ensure no =SUM(r1:r2) has r1 > r2 and no =SUM references JSON-list or text cells."""
    for sname in wb.sheetnames:
        ws = wb[sname]
        for row in ws.iter_rows():
            for cell in row:
                val = cell.value
                if not isinstance(val, str) or not val.startswith("="):
                    continue
                for c1_s, r1_s, c2_s, r2_s in _SUM_RANGE_RE.findall(val):
                    c1, r1 = column_index_from_string(c1_s), int(r1_s)
                    c2, r2 = column_index_from_string(c2_s), int(r2_s)
                    assert r1 <= r2, (
                        f"Inverted =SUM row range {val!r} in {xlsx_name} "
                        f"({sname}!{cell.coordinate})"
                    )
                    assert c1 <= c2, (
                        f"Inverted =SUM col range {val!r} in {xlsx_name} "
                        f"({sname}!{cell.coordinate})"
                    )
                    for ri in range(r1, r2 + 1):
                        for ci in range(c1, c2 + 1):
                            ref_val = ws.cell(ri, ci).value
                            if ref_val is None:
                                continue
                            if isinstance(ref_val, str) and ref_val.startswith("="):
                                continue
                            assert isinstance(ref_val, (int, float)) and not isinstance(
                                ref_val, bool
                            ), (
                                f"=SUM {val!r} in {xlsx_name} ({sname}!{cell.coordinate}) "
                                f"references non-numeric cell ({ri}, {ci})={ref_val!r}"
                            )


@pytest.mark.parametrize(
    ("history_id", "system", "record_id", "version", "expect_provisional"),
    [
        (
            "history-01",
            "treasury-history.bank_reconciliation",
            "BREC-FTC-ARU-1000-202707",
            1,
            False,
        ),
        ("history-01", "finance-history.trial_balance", None, 1, False),
        ("history-01", "close-history.account_reconciliation", "ARC-FTC-ARU-1120-202712", 1, False),
        ("history-01", "finance-history.close_calendar", "CLOSE-CALENDAR-2027", 1, False),
        ("history-01", "pbc-history.status_tracker", "PBCT-CLE-2027Q2", 1, False),
        ("history-01", "workplace-history.workplace_assignment", "P029", 1, False),
        ("history-02", "workplace-history.capacity_register", "SH-SITE-0001", 1, True),
        ("history-01", "card-history.card_statement", "CSTMT-FSP-ARU-2027-06", 1, False),
        ("history-01", "intercompany-history.cost_allocation_run", "CAR-FTC-202707", 1, False),
        ("history-01", "logistics-history.terminal_mass_balance", "MB-LOG-202708", 1, False),
        ("history-01", "customer-history.ar_aging_report", "AGE-FRV-ARU-2027-09", 1, False),
    ],
)
def test_xlsx_workbooks_formulas_ipe_query_and_numeric_cells(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
    history_id: str,
    system: str,
    record_id: str | None,
    version: int,
    expect_provisional: bool,
) -> None:
    """Every XLSX has live '=' formulas, numeric parsed values, and populated IPE_Query tab."""
    entry = find_entry(
        source_manifest,
        history_id=history_id,
        system=system,
        record=record_id,
        version=version,
    )
    outputs = _render_entry(entry, source_manifest, provenance_index, tmp_path, fmt_filter="xlsx")
    assert len(outputs) == 1
    _plan, xlsx_path = outputs[0]
    assert xlsx_path.is_file()

    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    try:
        assert "IPE_Query" in wb.sheetnames
        ipe_ws = wb["IPE_Query"]
        ipe_text = "\n".join(
            str(cell.value) for row in ipe_ws.iter_rows() for cell in row if cell.value is not None
        )
        assert entry["source_sha256"] in ipe_text
        assert history_id in ipe_text

        _assert_sum_formulas_well_formed(wb, xlsx_path.name)

        data_tab_formulas: list[str] = []
        numeric_cells: list[int | float] = []
        all_text_cells: list[str] = []
        for name in wb.sheetnames:
            ws = wb[name]
            for row in ws.iter_rows():
                for cell in row:
                    val = cell.value
                    if isinstance(val, str):
                        if val.startswith("="):
                            if name != "IPE_Query":
                                data_tab_formulas.append(val)
                        else:
                            all_text_cells.append(val)
                    elif isinstance(val, int | float) and not isinstance(val, bool):
                        numeric_cells.append(val)

        assert len(data_tab_formulas) >= 1, (
            f"Workbook {xlsx_path.name} lacks live Excel '=' formulas on data tabs"
        )
        if system in {
            "treasury-history.bank_reconciliation",
            "finance-history.trial_balance",
            "close-history.account_reconciliation",
            "card-history.card_statement",
            "intercompany-history.cost_allocation_run",
            "logistics-history.terminal_mass_balance",
            "customer-history.ar_aging_report",
        }:
            assert len(numeric_cells) >= 2, (
                f"Expected native numeric cells parsed from decimal strings in {system}"
            )
        if expect_provisional:
            joined = "\n".join(all_text_cells).upper()
            assert "PROVISIONAL" in joined
    finally:
        wb.close()


def test_xlsx_specific_formula_integrity_regressions(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Regression checks for card_statement, cost_allocation_run, mass_balance, and ar_aging."""
    # 1. card-history.card_statement: clean tie-out variance == 0.0
    card_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="card-history.card_statement",
        record="CSTMT-FSP-ARU-2027-06",
        version=1,
    )
    _, card_xlsx = _render_entry(
        card_entry, source_manifest, provenance_index, tmp_path / "card", fmt_filter="xlsx"
    )[0]
    wb_card = openpyxl.load_workbook(card_xlsx, data_only=False)
    try:
        _assert_sum_formulas_well_formed(wb_card, card_xlsx.name)
        ws_rec = wb_card["Reconciliation"]
        var_cell = next(
            row[1] for row in ws_rec.iter_rows(min_col=1, max_col=2) if row[0].value == "Variance"
        )
        assert isinstance(var_cell.value, str) and var_cell.value.startswith("=")
        assert abs(_eval_workbook_cell(wb_card, "Reconciliation", var_cell.coordinate)) < 1e-6
    finally:
        wb_card.close()

    # 2. intercompany-history.cost_allocation_run: Supporting_Lines & Allocation Variance == 0.0
    car_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="intercompany-history.cost_allocation_run",
        record="CAR-FTC-202707",
        version=1,
    )
    _, car_xlsx = _render_entry(
        car_entry, source_manifest, provenance_index, tmp_path / "car", fmt_filter="xlsx"
    )[0]
    wb_car = openpyxl.load_workbook(car_xlsx, data_only=False)
    try:
        _assert_sum_formulas_well_formed(wb_car, car_xlsx.name)
        ws_sup = wb_car["Supporting_Lines"]
        header_row = next(
            ri for ri in range(1, ws_sup.max_row + 1) if ws_sup.cell(ri, 1).value == "Pool"
        )
        headers = [
            str(ws_sup.cell(header_row, ci).value or "") for ci in range(1, ws_sup.max_column + 1)
        ]
        total_row = next(
            ri
            for ri in range(header_row + 1, ws_sup.max_row + 1)
            if ws_sup.cell(ri, 1).value == "TOTAL"
        )
        for col_label in ("Bst Share", "Bst Charge", "Aru Retained"):
            ci = headers.index(col_label) + 1
            tot_formula = ws_sup.cell(total_row, ci).value
            assert isinstance(tot_formula, str) and tot_formula.startswith("=SUM("), (
                f"Expected =SUM(...) total for {col_label}, got {tot_formula!r}"
            )

        ws_acc = wb_car["Account_Reconciliation"]
        alloc_var_cell = next(
            row[1]
            for row in ws_acc.iter_rows(min_col=1, max_col=2)
            if row[0].value == "Allocation Variance"
        )
        assert isinstance(alloc_var_cell.value, str) and alloc_var_cell.value.startswith("=")
        alloc_var = _eval_workbook_cell(wb_car, "Account_Reconciliation", alloc_var_cell.coordinate)
        assert abs(alloc_var) < 1e-6
    finally:
        wb_car.close()

    # 3. logistics-history.terminal_mass_balance (MB-LOG-202708): by_car rows & non-inverted =SUM
    mb_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="logistics-history.terminal_mass_balance",
        record="MB-LOG-202708",
        version=1,
    )
    _, mb_xlsx = _render_entry(
        mb_entry, source_manifest, provenance_index, tmp_path / "mb", fmt_filter="xlsx"
    )[0]
    wb_mb = openpyxl.load_workbook(mb_xlsx, data_only=False)
    try:
        _assert_sum_formulas_well_formed(wb_mb, mb_xlsx.name)
        ws_inv = wb_mb["Inventory_Counts"]
        hdr_row = next(
            ri for ri in range(1, ws_inv.max_row + 1) if ws_inv.cell(ri, 1).value == "Commodity"
        )
        tot_row = next(
            ri
            for ri in range(hdr_row + 1, ws_inv.max_row + 1)
            if ws_inv.cell(ri, 1).value == "TOTAL"
        )
        data_rows = tot_row - hdr_row - 1
        assert data_rows >= 2, f"Expected populated by_car rows in MB-LOG-202708, found {data_rows}"
        cars = [str(ws_inv.cell(ri, 2).value or "").strip() for ri in range(hdr_row + 1, tot_row)]
        assert all(cars) and any("RWMX" in c or "CRVX" in c for c in cars)
    finally:
        wb_mb.close()

    # 4. customer-history.ar_aging_report: no =SUM on JSON/strings, no "TOTAL" in col 0 numeric
    ar_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="customer-history.ar_aging_report",
        record="AGE-FRV-ARU-2027-09",
        version=1,
    )
    _, ar_xlsx = _render_entry(
        ar_entry, source_manifest, provenance_index, tmp_path / "ar", fmt_filter="xlsx"
    )[0]
    wb_ar = openpyxl.load_workbook(ar_xlsx, data_only=False)
    try:
        _assert_sum_formulas_well_formed(wb_ar, ar_xlsx.name)
        ws_ar = wb_ar["AR_Aging"]
        bucket_hdr_row = next(
            ri for ri in range(1, ws_ar.max_row + 1) if ws_ar.cell(ri, 1).value == "Current"
        )
        bucket_data_row = bucket_hdr_row + 1
        col0_val = ws_ar.cell(bucket_data_row, 1).value
        assert col0_val != "TOTAL"
        assert isinstance(col0_val, (int, float)) and not isinstance(col0_val, bool)
        expected_bucket_sum = f"=SUM(A{bucket_data_row}:E{bucket_data_row})"
        assert ws_ar.cell(bucket_data_row, 6).value == expected_bucket_sum
    finally:
        wb_ar.close()


def test_xlsx_preserves_history_02_messy_exceptions_and_sanitizes_strings(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """history-02 MESSY discrepancies are preserved honestly; dangerous prefixes sanitized."""
    assert spreadsheet_safe_value("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert spreadsheet_safe_value("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert spreadsheet_safe_value("+48.50") == "+48.50"
    assert spreadsheet_safe_value("-170.15") == "-170.15"
    assert spreadsheet_safe_value("+foo") == "'+foo"

    # End-to-end cell-escaping verification inside a rendered XLSX workbook.
    from dataclasses import replace

    from tools.evidence_universe.renderers import render_artifact

    sample_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="finance-history.close_calendar",
        record="CLOSE-CALENDAR-2027",
        version=1,
    )
    sample_rec = build_source_record(sample_entry, source_manifest, provenance_index)
    mutated_payload = dict(sample_rec.payload)
    mutated_detail = dict(mutated_payload.get("detail") or {})
    mutated_detail["scope"] = "=CMD|' /C calc'!A0"
    mutated_payload["actor"] = "@SUM(A1:A2)"
    mutated_payload["detail"] = mutated_detail
    mutated_rec = replace(sample_rec, payload=mutated_payload)
    plan = call_route_record(mutated_rec)[0]
    escaped_xlsx = tmp_path / "escaped_formula_test.xlsx"
    render_artifact(mutated_rec, plan, call_resolve_brand(mutated_rec), escaped_xlsx)
    wb_esc = openpyxl.load_workbook(escaped_xlsx, data_only=False)
    try:
        vals = [
            cell.value
            for name in wb_esc.sheetnames
            for row in wb_esc[name].iter_rows()
            for cell in row
            if isinstance(cell.value, str)
        ]
        assert "'=CMD|' /C calc'!A0" in vals
        assert "'@SUM(A1:A2)" in vals
        assert "=CMD|' /C calc'!A0" not in vals
        assert "@SUM(A1:A2)" not in vals
    finally:
        wb_esc.close()

    for system, record_id, version, expected_token in (
        ("treasury-history.bank_reconciliation", "BREC-FTC-ARU-1000-202707", 2, "1122.55"),
        ("close-history.cutoff_population", "CUT-CLE-2027Q1", 2, "RECORDED_IN_WRONG_PERIOD"),
        (
            "close-history.account_reconciliation",
            "ARC-FTC-ARU-2000-202712",
            2,
            "PREPARER_REVIEWED_OWN_RECORD",
        ),
    ):
        entry = find_entry(
            source_manifest,
            history_id="history-02",
            system=system,
            record=record_id,
            version=version,
        )
        outputs = _render_entry(
            entry, source_manifest, provenance_index, tmp_path, fmt_filter="xlsx"
        )
        assert len(outputs) == 1
        _plan, xlsx_path = outputs[0]
        wb = openpyxl.load_workbook(xlsx_path, data_only=False)
        try:
            flat_values = [
                str(cell.value)
                for name in wb.sheetnames
                for row in wb[name].iter_rows()
                for cell in row
                if cell.value is not None
            ]
            joined = "\n".join(flat_values)
            assert expected_token in joined, (
                f"Expected history-02 discrepancy {expected_token!r} preserved in {xlsx_path.name}"
            )
            assert any(name.lower() == "exceptions" for name in wb.sheetnames) or (
                "exception" in joined.lower()
            )
        finally:
            wb.close()


@pytest.mark.parametrize(
    ("history_id", "system", "record_id", "expected_banner"),
    [
        ("history-01", "person-access-history.account_directory", None, None),
        ("history-01", "endpoint-history.device_compliance_export", None, None),
        ("history-01", "hrcompliance-history.new_hire_onboarding", None, None),
        ("history-01", "masterdata-history.vendor_master", None, None),
        (
            "history-02",
            "masterdata-history.vendor_master",
            "SYN-V-20260906-ARU-MAINT",
            "PROVISIONAL",
        ),
        ("history-01", "collab-history.tenant_configuration", None, None),
        ("history-01", "resilience-history.dr_test_plan", None, None),
        ("history-01", "security-history.badge_request", None, None),
        ("history-01", "security-history.badge_credential", None, None),
        ("history-01", "security-history.visitor_registration", None, None),
        ("history-01", "physicalsite.site_zoning", None, None),
        ("history-01", "facilities-history.work_ticket", None, None),
        ("history-01", "sec005.local_boundary_decision", None, None),
        ("history-01", "baseline-lifecycle.identity_events", "CREATE", "DESIGN_ONLY"),
        ("history-01", "lifecycle-history.identity_events", "CREATE", "DESIGN_ONLY"),
    ],
)
def test_png_retina_dimensions_nonblank_and_canon_banners(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
    history_id: str,
    system: str,
    record_id: str | None,
    expected_banner: str | None,
) -> None:
    """Every PNG console screenshot is 2400x1500 RGB, non-blank, with visual canon banner."""
    entry = find_entry(source_manifest, history_id=history_id, system=system, record=record_id)
    outputs = _render_entry(entry, source_manifest, provenance_index, tmp_path, fmt_filter="png")
    assert len(outputs) == 1
    plan, png_path = outputs[0]
    assert png_path.is_file()

    with Image.open(png_path) as img:
        assert img.size == (2400, 1500)
        assert img.mode == "RGB"
        colors = img.getcolors(maxcolors=256)
        assert colors is None or len(colors) > 20, f"PNG appears blank/flat: {png_path}"

        banner_strip = img.crop((400, 95, 2300, 145))
        strip_pixels = banner_strip.getcolors(maxcolors=100000)
        assert strip_pixels is not None

        crimson_px = sum(
            count for count, (r, g, b) in strip_pixels if r >= 130 and g <= 50 and b <= 50
        )
        amber_fill_px = sum(
            count
            for count, (r, g, b) in strip_pixels
            if r >= 230 and g >= 220 and b <= 210 and r > g > b
        )
        amber_outline_px = sum(
            count for count, (r, g, b) in strip_pixels if r >= 190 and 90 <= g <= 150 and b <= 30
        )

    if expected_banner == "DESIGN_ONLY":
        assert plan.template_family == "png_vendor_design_mockup"
        assert plan.canon.watermark_text and "DESIGN_ONLY" in plan.canon.watermark_text
        assert crimson_px >= 10000, (
            f"Expected red/crimson DESIGN_ONLY warning bar in y=95..145 for {png_path.name}, "
            f"found crimson_px={crimson_px}"
        )
    elif expected_banner == "PROVISIONAL":
        assert plan.canon.state == "PROVISIONAL_LOCAL"
        assert plan.canon.watermark_text and "PROVISIONAL" in plan.canon.watermark_text
        assert amber_fill_px >= 10000 and amber_outline_px >= 500, (
            f"Expected amber PROVISIONAL warning bar in y=95..145 for {png_path.name}, "
            f"found amber_fill_px={amber_fill_px}, amber_outline_px={amber_outline_px}"
        )
    else:
        assert crimson_px == 0, f"Unexpected red warning banner in operating PNG {png_path.name}"
        assert amber_fill_px == 0, (
            f"Unexpected amber warning banner in operating PNG {png_path.name}"
        )


def test_png_renderer_sources_contain_zero_excluded_vendor_strings() -> None:
    """Verify excluded vendor brand names do not appear outside sanitizer/safety rule files."""
    excluded = ("microsoft", "office 365", "sharepoint", "onedrive", "entra id", "intune")
    allowed_safety_files = {"_common.py", "manifest.py", "xlsx_renderer.py"}
    pkg_root = REPO_ROOT / "tools" / "evidence_universe"
    for py_file in sorted(pkg_root.rglob("*.py")):
        if py_file.name in allowed_safety_files:
            continue
        text = py_file.read_text(encoding="utf-8").lower()
        for tok in excluded:
            assert tok not in text, f"Forbidden vendor string {tok!r} in {py_file}"


def test_brand_resolution_respects_company_code_and_site_id(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """company_code='ARU' and ARU site_id records resolve to american-resource-utility."""
    for system, rec_id in (
        ("hrcompliance-history.background_check", "PHR-BGC-EMP-132"),
        ("facilities-history.work_ticket", "FWT-FSEC-P029"),
    ):
        entry = find_entry(source_manifest, history_id="history-01", system=system, record=rec_id)
        rec = build_source_record(entry, source_manifest, provenance_index)
        assert call_resolve_brand(rec).slug == "american-resource-utility"


def test_eml_and_log_renderers_produce_rfc5322_and_structured_utc_logs(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """EML exports parse as valid RFC 5322; LOG exports contain provenance headers & UTC entries."""
    for system in ("collab-history.produced_message", "legaloriginals.legal_inbound_message"):
        entry = find_entry(source_manifest, history_id="history-01", system=system)
        outputs = _render_entry(
            entry, source_manifest, provenance_index, tmp_path, fmt_filter="eml"
        )
        assert len(outputs) == 1
        _plan, eml_path = outputs[0]
        raw = eml_path.read_bytes()
        msg = BytesParser(policy=email_default_policy).parsebytes(raw)
        assert msg["From"]
        assert msg["To"]
        assert msg["Subject"]
        assert msg["Date"]
        assert ".invalid" in (msg["From"] + msg["To"]).lower()

    for system in ("collab-history.platform_audit_log", "backup-runtime-history.backup_job"):
        entry = find_entry(source_manifest, history_id="history-01", system=system)
        outputs = _render_entry(
            entry, source_manifest, provenance_index, tmp_path, fmt_filter="log"
        )
        assert len(outputs) == 1
        plan, log_path = outputs[0]
        text = log_path.read_text(encoding="utf-8")
        assert "# SABLE HARBOR EVIDENCE LOG" in text
        assert f"# Canon-State: {plan.canon.state}" in text
        assert f"# Source-SHA256: {entry['source_sha256']}" in text
        assert "2027-" in text or "2028-" in text
