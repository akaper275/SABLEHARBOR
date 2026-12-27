"""Domain-authentic multi-tab OpenPyXL templates for all 12 XLSX template families."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from openpyxl.utils import get_column_letter
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord
from tools.evidence_universe.renderers.xlsx_renderer import (
    ACCOUNTING_FMT,
    INTEGER_FMT,
    WorkbookTheme,
    apply_sheet_chrome,
    autofit_sheet_columns,
    build_ipe_query_sheet,
    parse_decimal_number,
    safe_text,
    write_cell,
    write_kv_block,
    write_section_header,
    write_table,
)


def _get_payload_and_detail(record: SourceRecord) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else payload
    return payload, detail


def _amt(val: Any) -> Any:
    """Extract numeric scalar from raw number, numeric string, or ``{amount: ...}`` dict."""
    if isinstance(val, dict):
        for k in ("amount", "value", "quantity", "total"):
            if k in val:
                val = val[k]
                break
    parsed = parse_decimal_number(val, allow_int_string=True)
    return parsed if parsed is not None else val


def _collect_exceptions(payload: dict[str, Any], detail: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for container in (payload, detail):
        for key in ("exceptions", "findings", "data_gaps", "open_items"):
            val = container.get(key)
            if isinstance(val, list):
                for elem in val:
                    if isinstance(elem, dict):
                        entry = dict(elem)
                        entry.setdefault("_source_field", key)
                        items.append(entry)
                    elif elem is not None:
                        items.append({"_source_field": key, "detail": safe_text(elem)})
    # Detect explicit self-review or unbalanced/variance flags not already listed
    prep = detail.get("prepared_by")
    rev = detail.get("reviewed_by")
    if prep and rev and prep == rev:
        if not any(
            "SELF" in str(x.get("type", "")).upper() or "OWN" in str(x.get("type", "")).upper()
            for x in items
        ):
            items.append(
                {
                    "_source_field": "segregation_check",
                    "type": "PREPARER_REVIEWED_OWN_RECORD",
                    "prepared_by": prep,
                    "reviewed_by": rev,
                    "status": "OPEN",
                }
            )
    if detail.get("balanced") is False:
        items.append({"_source_field": "balance_check", "type": "UNBALANCED", "status": "OPEN"})
    return items


def _build_exceptions_sheet(
    wb: Workbook,
    exceptions: list[dict[str, Any]],
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: WorkbookTheme,
) -> None:
    if not exceptions:
        return
    ws = wb.create_sheet(title="Exceptions")
    all_keys: list[str] = []
    seen: set[str] = set()
    priority_keys = (
        "type",
        "status",
        "amount",
        "difference",
        "cause",
        "correction",
        "_source_field",
    )
    for k in priority_keys:
        if any(k in item for item in exceptions):
            all_keys.append(k)
            seen.add(k)
    for item in exceptions:
        for k in sorted(item):
            if k not in seen:
                all_keys.append(k)
                seen.add(k)

    max_col = max(4, len(all_keys))
    row = apply_sheet_chrome(
        ws,
        f"EXCEPTIONS & DISCREPANCIES ({len(exceptions)})",
        f"{brand.display_name} | {record.system} | {record.record}",
        plan,
        theme,
        max_col=max_col,
    )
    row = write_section_header(
        ws, row, "Seeded & Recorded Exceptions (Preserved Verbatim)", theme, max_col=max_col
    )
    headers = [k.replace("_", " ").title() for k in all_keys]
    rows: list[list[Any]] = []
    hl: dict[int, Any] = {}
    numeric_cols: set[int] = set()
    for c_idx, k in enumerate(all_keys):
        if k in {
            "amount",
            "difference",
            "charge_difference",
            "penalty_exposure",
            "days_late",
            "age_days",
            "business_days_late",
        }:
            numeric_cols.add(c_idx)
    for r_idx, item in enumerate(exceptions):
        rows.append(
            [
                _amt(item.get(k, "")) if c in numeric_cols else item.get(k, "")
                for c, k in enumerate(all_keys)
            ]
        )
        status_str = str(item.get("status", "")).upper()
        hl[r_idx] = (
            theme.prov_fill
            if "RESOLVED" in status_str or "RECORDED" in status_str
            else theme.err_fill
        )

    _, first_r, next_r = write_table(
        ws,
        row,
        headers,
        rows,
        theme,
        numeric_cols=numeric_cols,
        highlight_rows=hl,
        freeze_header=True,
    )
    last_r = next_r - 1
    write_cell(
        ws,
        next_r,
        1,
        "Total Exceptions",
        theme,
        font=theme.total_font,
        fill=theme.total_fill,
        border=theme.total_border,
        alignment=theme.align_left,
    )
    write_cell(
        ws,
        next_r,
        2,
        f"=COUNTA(A{first_r}:A{last_r})",
        theme,
        num_format=INTEGER_FMT,
        font=theme.total_font,
        fill=theme.total_fill,
        border=theme.total_border,
    )
    autofit_sheet_columns(ws)


def _setup_summary_sheet(
    wb: Workbook,
    title: str,
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: WorkbookTheme,
    exceptions: list[dict[str, Any]],
    extra_meta: list[tuple[str, Any, bool]] | None = None,
) -> tuple[Worksheet, int]:
    ws = wb.active
    ws.title = "Summary"
    row = apply_sheet_chrome(
        ws,
        title,
        f"{brand.display_name} | {record.history_id} ({record.branch})",
        plan,
        theme,
        max_col=5,
    )
    row = write_section_header(ws, row, "1. Document & Control Metadata", theme, max_col=5)
    meta: list[tuple[str, Any, bool]] = [
        ("Record ID", record.record, False),
        ("Version", record.version, True),
        ("Source System", record.system, False),
        ("Entity / Brand", brand.display_name, False),
        ("Event Timestamp (UTC)", record.event_at, False),
        ("Control Code (Primary)", plan.control.control_code, False),
        ("Canon State", plan.canon.state, False),
        ("Exception Count", len(exceptions), True),
    ]
    if extra_meta:
        meta.extend(extra_meta)
    row = write_kv_block(ws, row, meta, theme)
    row += 1
    return ws, row


def _write_summary_tieout_section(
    ws: Worksheet,
    row: int,
    label: str,
    items: list[tuple[str, Any, bool, str | None]],
    theme: WorkbookTheme,
) -> int:
    row = write_section_header(ws, row, label, theme, max_col=5)
    for k, val, is_num, fmt in items:
        lc = ws.cell(row=row, column=1, value=safe_text(k))
        lc.font = theme.label_font
        lc.fill = theme.label_fill
        lc.border = theme.cell_border
        lc.alignment = theme.align_left
        write_cell(
            ws,
            row,
            2,
            val,
            theme,
            is_numeric=is_num,
            num_format=fmt,
            font=theme.total_font
            if isinstance(val, str) and val.startswith("=")
            else theme.body_font,
            border=theme.cell_border,
        )
        ws.row_dimensions[row].height = 18
        row += 1
    return row


def _dict_table_rows(
    items: list[dict[str, Any]],
    preferred_cols: list[str] | None = None,
) -> tuple[list[str], list[list[Any]], set[int]]:
    """Build deterministic columns & rows from a list of dicts."""
    if not items:
        return ["Item"], [["(none)"]], set()
    cols: list[str] = []
    seen: set[str] = set()
    for k in preferred_cols or []:
        if any(k in d for d in items):
            cols.append(k)
            seen.add(k)
    for d in items:
        for k in sorted(d):
            if k not in seen:
                cols.append(k)
                seen.add(k)

    numeric_keywords = (
        "amount",
        "balance",
        "cost",
        "credit",
        "debit",
        "diff",
        "discount",
        "fee",
        "gross",
        "headroom",
        "hours",
        "invoiced",
        "liability",
        "net",
        "paid",
        "payment",
        "pct",
        "price",
        "principal",
        "qty",
        "quantity",
        "rate",
        "rou",
        "salary",
        "tax",
        "total",
        "variance",
        "wages",
        "employees",
        "entitled",
        "assigned",
        "capacity",
        "active",
        "count",
        "interest",
        "amortization",
        "holdback",
        "release",
        "match",
        "deferrals",
        "repayments",
        "deposit",
        "medicare",
        "security",
        "tier",
        "carry",
        "threshold",
        "income",
        "reserve",
        "opening",
        "closing",
        "additions",
        "disposals",
        "depreciation",
        "accretion",
        "revisions",
        "settlements",
        "unapplied",
        "current",
        "over_90",
        "31_60",
        "61_90",
        "in_transit",
        "heel",
        "rail_in",
        "truck_out",
        "received",
        "unexplained",
        "tolerance",
        "cars",
        "items",
        "runs",
        "share",
        "charge",
        "retained",
    )
    text_keywords = (
        "id",
        "code",
        "account",
        "date",
        "period",
        "month",
        "quarter",
        "status",
        "name",
        "type",
        "basis",
        "note",
        "description",
        "unit",
        "uom",
        "method",
        "masked",
        "entity",
        "site",
        "center",
        "person",
        "vendor",
        "customer",
        "tag",
        "serial",
        "sku",
        "bin",
        "url",
        "flag",
        "record",
        "document",
        "journal",
        "invoice",
        "receipt",
        "report",
        "memo",
        "check",
        "finding",
        "resolution",
        "correction",
        "investigation",
    )

    numeric_cols: set[int] = set()
    for idx, col_key in enumerate(cols):
        lk = col_key.lower()
        is_text_col = any(tk == lk or lk.endswith(f"_{tk}") for tk in text_keywords)
        if not is_text_col and any(nk in lk for nk in numeric_keywords):
            has_numeric = False
            all_valid = True
            for d in items:
                raw_val = d.get(col_key)
                if raw_val is None or (isinstance(raw_val, str) and not raw_val.strip()):
                    continue
                if isinstance(raw_val, (bool, list)):
                    all_valid = False
                    break
                if parse_decimal_number(raw_val, allow_int_string=True) is None:
                    all_valid = False
                    break
                has_numeric = True
            if has_numeric and all_valid:
                numeric_cols.add(idx)

    rows: list[list[Any]] = []
    for d in items:
        row_vals: list[Any] = []
        for idx, k in enumerate(cols):
            val = d.get(k, "")
            if idx in numeric_cols:
                row_vals.append(_amt(val))
            else:
                row_vals.append(val)
        rows.append(row_vals)
    return [c.replace("_", " ").title() for c in cols], rows, numeric_cols


def _sum_totals_row(
    headers: list[str], numeric_cols: set[int], first_r: int, last_r: int
) -> list[Any]:
    label_col = (
        0
        if 0 not in numeric_cols
        else next((i for i in range(len(headers)) if i not in numeric_cols), None)
    )
    totals: list[Any] = []
    for idx in range(len(headers)):
        if idx == label_col:
            totals.append("TOTAL")
        elif idx in numeric_cols:
            if last_r < first_r:
                totals.append(0.0)
            else:
                col_ltr = get_column_letter(idx + 1)
                totals.append(f"=SUM({col_ltr}{first_r}:{col_ltr}{last_r})")
        else:
            totals.append("")
    return totals


# ---------------------------------------------------------------------------
# 1. xlsx_bank_reconciliation
# ---------------------------------------------------------------------------
def _build_bank_reconciliation(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    if sys_name == "treasury-history.bank_reconciliation":
        meta = [
            ("Reconciliation ID", detail.get("reconciliation_id", record.record), False),
            ("Bank Account ID", detail.get("bank_account_id", ""), False),
            ("GL Account", detail.get("gl_account", ""), False),
            ("Period", detail.get("period", ""), False),
            ("Prepared By", detail.get("prepared_by", ""), False),
            ("Reported Status", detail.get("status", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "TREASURY BANK RECONCILIATION SUMMARY", record, plan, brand, theme, exceptions, meta
        )

        # Tab 2: Bank_Reconciliation
        ws_rec = wb.create_sheet(title="Bank_Reconciliation")
        r_row = apply_sheet_chrome(
            ws_rec,
            "BANK RECONCILIATION SCHEDULE",
            f"{record.record} | {detail.get('period', '')}",
            plan,
            theme,
            max_col=4,
        )
        r_row = write_section_header(ws_rec, r_row, "Bank-to-Book Tie-Out", theme, max_col=4)

        items = detail.get("reconciling_items") or []
        bank_adj_rows = []
        book_adj_rows = []
        for idx, it in enumerate(items, start=1):
            adj = str(it.get("adjusts", "")).upper()
            if "BOOK" in adj or "GL" in adj:
                book_adj_rows.append(idx)
            else:
                bank_adj_rows.append(idx)

        # Write Reconciling_Items first so we know exact row range
        ws_items = wb.create_sheet(title="Reconciling_Items")
        i_row = apply_sheet_chrome(
            ws_items,
            "RECONCILING ITEMS",
            f"{record.record} | {detail.get('bank_account_id', '')}",
            plan,
            theme,
            max_col=8,
        )
        i_row = write_section_header(
            ws_items, i_row, "Bank & Book Reconciling Items", theme, max_col=8
        )
        pref_cols = [
            "category",
            "adjusts",
            "unit",
            "amount",
            "age_days",
            "first_bank_date",
            "cleared_subsequently_on",
            "bank_references",
            "journal_entries",
            "investigation",
            "proposed_adjusting_entry",
        ]
        headers, rows, num_cols = _dict_table_rows(items, pref_cols)
        hl_items: dict[int, Any] = {}
        for r_idx, it in enumerate(items):
            if it.get("investigation") or (parse_decimal_number(it.get("age_days")) or 0) > 30:
                hl_items[r_idx] = theme.prov_fill
        if not items:
            headers = ["Category", "Adjusts", "Amount", "Status"]
            rows = [["No reconciling items", "NONE", 0.0, "CLEAR"]]
            num_cols = {2}
        adj_col_idx = next((i for i, h in enumerate(headers) if h.lower() == "adjusts"), None)
        amt_col_idx = next((i for i, h in enumerate(headers) if h.lower() == "amount"), 3)
        _, first_i, next_i = write_table(
            ws_items,
            i_row,
            headers,
            rows,
            theme,
            numeric_cols=num_cols,
            highlight_rows=hl_items,
            freeze_header=True,
        )
        last_i = next_i - 1
        amt_ltr = get_column_letter(amt_col_idx + 1)
        tot_items = _sum_totals_row(headers, num_cols, first_i, last_i)
        for c_i, val in enumerate(tot_items, start=1):
            write_cell(
                ws_items,
                next_i,
                c_i,
                val,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        autofit_sheet_columns(ws_items)

        if adj_col_idx is not None and items:
            adj_ltr = get_column_letter(adj_col_idx + 1)
            adj_rng = f"Reconciling_Items!{adj_ltr}{first_i}:{adj_ltr}{last_i}"
            amt_rng = f"Reconciling_Items!{amt_ltr}{first_i}:{amt_ltr}{last_i}"
            bank_adj_formula = f'=SUMIF({adj_rng},"BANK",{amt_rng})'
            book_adj_formula = f'=SUMIF({adj_rng},"BOOK",{amt_rng})'
        else:
            bank_adj_formula = 0.0
            book_adj_formula = 0.0

        stmt_bal = _amt(detail.get("statement_balance", 0))
        gl_bal = _amt(detail.get("gl_balance", 0))
        rep_adj_bank = _amt(detail.get("adjusted_bank_balance", 0))
        rep_adj_book = _amt(detail.get("adjusted_book_balance", 0))

        rec_headers = ["Line Item", "Amount (USD)", "Reported / Reference", "Notes"]
        # Row offsets relative to first_rec_row
        first_rec_r = r_row + 1
        rec_rows = [
            [
                "Bank Statement Ending Balance",
                stmt_bal,
                detail.get("account_number_masked", ""),
                "Per bank statement",
            ],
            [
                "Net Bank Reconciling Adjustments",
                bank_adj_formula,
                f"{len(bank_adj_rows)} items",
                "SUMIF Adjusts=BANK",
            ],
            [
                "Computed Adjusted Bank Balance",
                f"=B{first_rec_r}+B{first_rec_r + 1}",
                rep_adj_bank,
                "Statement + Bank Adjustments",
            ],
            [
                "General Ledger Ending Balance",
                gl_bal,
                f"GL {detail.get('gl_account', '')}",
                f"As of {detail.get('gl_detail_as_of', '')}",
            ],
            [
                "Net Book Reconciling Adjustments",
                book_adj_formula,
                f"{len(book_adj_rows)} items",
                "SUMIF Adjusts=BOOK",
            ],
            [
                "Computed Adjusted Book Balance",
                f"=B{first_rec_r + 3}+B{first_rec_r + 4}",
                rep_adj_book,
                "GL + Book Adjustments",
            ],
            [
                "Computed Unexplained Variance",
                f"=B{first_rec_r + 2}-B{first_rec_r + 5}",
                _amt(detail.get("unexplained_difference", 0)),
                "Adjusted Bank - Adjusted Book",
            ],
            [
                "Reconciliation Control Check",
                f'=IF(ABS(B{first_rec_r + 6})<0.01,"RECONCILED","VARIANCE")',
                detail.get("status", ""),
                "Formula tolerance < $0.01",
            ],
        ]
        _, fr, _ = write_table(
            ws_rec,
            r_row,
            rec_headers,
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT, 2: ACCOUNTING_FMT},
            highlight_rows={6: theme.err_fill} if exceptions else None,
        )
        autofit_sheet_columns(ws_rec)

        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Reconciliation Tie-Out (Live Formulas)",
            [
                ("Adjusted Bank Balance", f"=Bank_Reconciliation!B{fr + 2}", False, ACCOUNTING_FMT),
                ("Adjusted Book Balance", f"=Bank_Reconciliation!B{fr + 5}", False, ACCOUNTING_FMT),
                ("Computed Variance", f"=Bank_Reconciliation!B{fr + 6}", False, ACCOUNTING_FMT),
                ("Tie-Out Conclusion", f"=Bank_Reconciliation!B{fr + 7}", False, None),
            ],
            theme,
        )

    elif sys_name == "treasury-history.bank_statement":
        meta = [
            ("Statement ID", detail.get("statement_id", record.record), False),
            ("Bank", detail.get("bank", ""), False),
            ("Account", detail.get("account_number_masked", ""), False),
            ("Period", detail.get("statement_period", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "BANK STATEMENT SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        txns = detail.get("transactions") or []
        ws_tx = wb.create_sheet(title="Reconciling_Items")
        t_row = apply_sheet_chrome(
            ws_tx,
            "BANK STATEMENT TRANSACTIONS",
            str(detail.get("statement_id", "")),
            plan,
            theme,
            max_col=5,
        )
        t_row = write_section_header(ws_tx, t_row, "Statement Activity", theme, max_col=5)
        headers, rows, num_cols = _dict_table_rows(
            txns, ["date", "bank_reference", "description", "amount"]
        )
        _, first_t, next_t = write_table(
            ws_tx, t_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        last_t = next_t - 1
        amt_col = next((i for i, h in enumerate(headers) if h.lower() == "amount"), 0)
        amt_ltr = get_column_letter(amt_col + 1)
        tot = _sum_totals_row(headers, num_cols, first_t, last_t)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_tx,
                next_t,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        autofit_sheet_columns(ws_tx)

        ws_rec = wb.create_sheet(title="Bank_Reconciliation")
        r_row = apply_sheet_chrome(
            ws_rec,
            "STATEMENT ROLLFORWARD",
            str(detail.get("statement_id", "")),
            plan,
            theme,
            max_col=4,
        )
        r_row = write_section_header(
            ws_rec, r_row, "Opening-to-Closing Cash Rollforward", theme, max_col=4
        )
        fr = r_row + 1
        roll_rows = [
            ["Opening Balance", _amt(detail.get("opening_balance", 0)), "Per Statement"],
            ["Total Credits", _amt(detail.get("total_credits", 0)), "Reported Credits"],
            ["Total Debits", _amt(detail.get("total_debits", 0)), "Reported Debits"],
            [
                "Net Transaction Sum (Detail)",
                f"=SUM(Reconciling_Items!{amt_ltr}{first_t}:{amt_ltr}{last_t})"
                if txns and last_t >= first_t
                else 0.0,
                f"{len(txns)} transactions",
            ],
            [
                "Computed Closing Balance",
                f"=B{fr}+B{fr + 1}-B{fr + 2}",
                "Opening + Credits - Debits",
            ],
            ["Reported Closing Balance", _amt(detail.get("closing_balance", 0)), "Per Statement"],
            ["Rollforward Difference", f"=B{fr + 4}-B{fr + 5}", "Computed - Reported"],
            [
                "Tie-Out Status",
                f'=IF(ABS(B{fr + 6})<0.01,"RECONCILED","VARIANCE")',
                "Formula check",
            ],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Line Item", "Amount (USD)", "Notes"],
            roll_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        autofit_sheet_columns(ws_rec)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Statement Proof",
            [
                (
                    "Computed Closing Balance",
                    f"=Bank_Reconciliation!B{fr + 4}",
                    False,
                    ACCOUNTING_FMT,
                ),
                (
                    "Rollforward Difference",
                    f"=Bank_Reconciliation!B{fr + 6}",
                    False,
                    ACCOUNTING_FMT,
                ),
                ("Tie-Out Status", f"=Bank_Reconciliation!B{fr + 7}", False, None),
            ],
            theme,
        )

    elif sys_name == "treasury-history.cash_forecast":
        meta = [
            ("Forecast ID", detail.get("forecast_id", record.record), False),
            ("As Of", detail.get("as_of", ""), False),
            ("Horizon", detail.get("horizon", ""), False),
            ("Liquidity Floor", detail.get("liquidity_floor", ""), False),
            ("Reviewed By", detail.get("reviewed_by", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "13-WEEK CASH FORECAST SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        weeks = detail.get("weeks") or []
        ws_w = wb.create_sheet(title="Reconciling_Items")
        w_row = apply_sheet_chrome(
            ws_w,
            "WEEKLY CASH FLOW PROJECTIONS",
            str(detail.get("forecast_id", "")),
            plan,
            theme,
            max_col=6,
        )
        w_row = write_section_header(ws_w, w_row, "Weekly Entity Cash Flows", theme, max_col=6)
        headers, rows, num_cols = _dict_table_rows(
            weeks, ["week", "week_ending", "entity", "net_flow", "projected_balance"]
        )
        _, first_w, next_w = write_table(
            ws_w, w_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        last_w = next_w - 1
        tot = _sum_totals_row(headers, num_cols, first_w, last_w)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_w,
                next_w,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        autofit_sheet_columns(ws_w)

        ws_rec = wb.create_sheet(title="Bank_Reconciliation")
        r_row = apply_sheet_chrome(
            ws_rec,
            "ENTITY LIQUIDITY POSITION",
            str(detail.get("forecast_id", "")),
            plan,
            theme,
            max_col=4,
        )
        r_row = write_section_header(
            ws_rec, r_row, "Opening & Minimum Projected Balances", theme, max_col=4
        )
        open_b = detail.get("opening_bank_balances") or {}
        min_b = detail.get("minimum_projected_balance") or {}
        ent_rows = []
        for ent in sorted(set(open_b) | set(min_b)):
            ent_rows.append([ent, _amt(open_b.get(ent, 0)), _amt(min_b.get(ent, 0))])
        _, fr, nr = write_table(
            ws_rec,
            r_row,
            ["Entity", "Opening Balance", "Min Projected Balance"],
            ent_rows,
            theme,
            numeric_cols={1, 2},
            col_formats={1: ACCOUNTING_FMT, 2: ACCOUNTING_FMT},
        )
        lr = nr - 1
        write_cell(
            ws_rec,
            nr,
            1,
            "Combined Total",
            theme,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
            alignment=theme.align_left,
        )
        write_cell(
            ws_rec,
            nr,
            2,
            f"=SUM(B{fr}:B{lr})" if lr >= fr else 0.0,
            theme,
            num_format=ACCOUNTING_FMT,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
        )
        write_cell(
            ws_rec,
            nr,
            3,
            f"=SUM(C{fr}:C{lr})" if lr >= fr else 0.0,
            theme,
            num_format=ACCOUNTING_FMT,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
        )
        autofit_sheet_columns(ws_rec)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Forecast Summary",
            [
                ("Combined Opening Cash", f"=Bank_Reconciliation!B{nr}", False, ACCOUNTING_FMT),
                (
                    "Week Rows Forecasted",
                    f"=COUNTA(Reconciling_Items!A{first_w}:A{last_w})",
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )

    elif sys_name == "treasury-history.merchant_statement":
        meta = [
            ("Statement ID", detail.get("statement_id", record.record), False),
            ("Agreement ID", detail.get("agreement_id", ""), False),
            ("Merchant ID", detail.get("merchant_id_masked", ""), False),
            ("Period", detail.get("period", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "MERCHANT STATEMENT SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        batches = detail.get("batches") or []
        ws_b = wb.create_sheet(title="Reconciling_Items")
        b_row = apply_sheet_chrome(
            ws_b,
            "MERCHANT SETTLEMENT BATCHES",
            str(detail.get("statement_id", "")),
            plan,
            theme,
            max_col=8,
        )
        b_row = write_section_header(ws_b, b_row, "Settlement Batches", theme, max_col=8)
        headers, rows, num_cols = _dict_table_rows(
            batches,
            [
                "batch_date",
                "deposit_date",
                "items",
                "gross_sales",
                "discount_fees",
                "reserve_holdback",
                "net_deposit",
            ],
        )
        _, first_b, next_b = write_table(
            ws_b, b_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        last_b = next_b - 1
        tot = _sum_totals_row(headers, num_cols, first_b, last_b)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_b,
                next_b,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        autofit_sheet_columns(ws_b)

        ws_rec = wb.create_sheet(title="Bank_Reconciliation")
        r_row = apply_sheet_chrome(
            ws_rec,
            "MERCHANT RESERVE ROLLFORWARD",
            str(detail.get("statement_id", "")),
            plan,
            theme,
            max_col=4,
        )
        r_row = write_section_header(ws_rec, r_row, "Reserve Rollforward", theme, max_col=4)
        rr = detail.get("reserve_rollforward") or {}
        fr = r_row + 1
        roll_rows = [
            ["Opening Reserve", _amt(rr.get("opening", 0))],
            ["Plus: Reserve Holdbacks", _amt(rr.get("holdbacks", 0))],
            ["Less: Reserve Releases", _amt(rr.get("releases", 0))],
            ["Computed Closing Reserve", f"=B{fr}+B{fr + 1}-B{fr + 2}"],
            ["Reported Closing Reserve", _amt(rr.get("closing", 0))],
            ["Difference", f"=B{fr + 3}-B{fr + 4}"],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Reserve Component", "Amount (USD)"],
            roll_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        autofit_sheet_columns(ws_rec)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Merchant Rollforward Tie-Out",
            [
                (
                    "Computed Closing Reserve",
                    f"=Bank_Reconciliation!B{fr + 3}",
                    False,
                    ACCOUNTING_FMT,
                ),
                ("Reserve Variance", f"=Bank_Reconciliation!B{fr + 5}", False, ACCOUNTING_FMT),
            ],
            theme,
        )

    else:  # treasury-history.bank_account_register
        meta = [
            ("Bank Account ID", detail.get("bank_account_id", record.record), False),
            ("Bank", detail.get("bank", ""), False),
            ("Entity", detail.get("entity_legal_name", detail.get("entity_id", "")), False),
            ("GL Account", detail.get("gl_account", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "BANK ACCOUNT REGISTER SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        ws_reg = wb.create_sheet(title="Bank_Reconciliation")
        r_row = apply_sheet_chrome(
            ws_reg,
            "BANK ACCOUNT CONTROLS & CONVERSION",
            str(detail.get("bank_account_id", "")),
            plan,
            theme,
            max_col=4,
        )
        r_row = write_section_header(ws_reg, r_row, "Account Attributes", theme, max_col=4)
        kv = [
            (k.replace("_", " ").title(), _amt(v) if "balance" in k else v, "balance" in k)
            for k, v in sorted(detail.items())
            if not isinstance(v, (list, dict))
        ]
        write_kv_block(ws_reg, r_row, kv, theme)
        autofit_sheet_columns(ws_reg)

        ws_it = wb.create_sheet(title="Reconciling_Items")
        i_row = apply_sheet_chrome(
            ws_it,
            "AUTHORIZED SIGNERS & ADMINS",
            str(detail.get("bank_account_id", "")),
            plan,
            theme,
            max_col=4,
        )
        i_row = write_section_header(ws_it, i_row, "Banking Authority Matrix", theme, max_col=4)
        auth_rows = []
        for s in detail.get("authorized_signers") or []:
            auth_rows.append(["Authorized Signer", s])
        for a in detail.get("online_banking_administrators") or []:
            auth_rows.append(["Online Banking Admin", a])
        if not auth_rows:
            auth_rows = [["None", "-"]]
        _, fa, na = write_table(ws_it, i_row, ["Role", "Person ID"], auth_rows, theme)
        la = na - 1
        autofit_sheet_columns(ws_it)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Authority & Balance Controls",
            [
                (
                    "Conversion Balance",
                    _amt(detail.get("conversion_balance_2027_01_31", 0)),
                    True,
                    ACCOUNTING_FMT,
                ),
                (
                    "Configured Signers & Admins",
                    f"=COUNTA(Reconciling_Items!B{fa}:B{la})",
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )


# ---------------------------------------------------------------------------
# 2. xlsx_trial_balance
# ---------------------------------------------------------------------------
def _build_trial_balance(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    if sys_name == "finance-history.trial_balance":
        meta = [
            ("Trial Balance ID", detail.get("trial_balance_id", record.record), False),
            ("Entity", detail.get("entity_legal_name", detail.get("entity_id", "")), False),
            ("Fiscal Year", detail.get("fiscal_year", ""), True),
            ("Status", detail.get("status", ""), False),
            ("Approved By", detail.get("approved_by", "UNAPPROVED"), False),
            ("Journal Count", detail.get("journal_count", 0), True),
            (
                "Entries Posted After Close",
                detail.get("entries_posted_after_period_close", 0),
                True,
            ),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "GENERAL LEDGER TRIAL BALANCE SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        ws_tb = wb.create_sheet(title="Trial_Balance")
        t_row = apply_sheet_chrome(
            ws_tb,
            "TRIAL BALANCE SCHEDULE",
            f"{detail.get('entity_legal_name', '')} | FY{detail.get('fiscal_year', '')}",
            plan,
            theme,
            max_col=6,
        )
        t_row = write_section_header(ws_tb, t_row, "Account Balances", theme, max_col=6)
        accounts = detail.get("accounts") or []
        tb_headers = ["Account", "Account Name", "Debits (USD)", "Credits (USD)", "Net (Dr - Cr)"]
        tb_rows: list[list[Any]] = []
        first_tb = t_row + 1
        for idx, acct in enumerate(accounts):
            r_num = first_tb + idx
            tb_rows.append(
                [
                    str(acct.get("account", "")),
                    acct.get("account_name", ""),
                    _amt(acct.get("debits", 0)),
                    _amt(acct.get("credits", 0)),
                    f"=C{r_num}-D{r_num}",
                ]
            )
        _, first_tb, next_tb = write_table(
            ws_tb,
            t_row,
            tb_headers,
            tb_rows,
            theme,
            numeric_cols={2, 3, 4},
            col_formats={2: ACCOUNTING_FMT, 3: ACCOUNTING_FMT, 4: ACCOUNTING_FMT},
            freeze_header=True,
        )
        last_tb = next_tb - 1
        tot = [
            "TOTAL",
            f'=COUNTA(A{first_tb}:A{last_tb}) & " Accounts"'
            if last_tb >= first_tb
            else '0 & " Accounts"',
            f"=SUM(C{first_tb}:C{last_tb})" if last_tb >= first_tb else 0.0,
            f"=SUM(D{first_tb}:D{last_tb})" if last_tb >= first_tb else 0.0,
            f"=SUM(E{first_tb}:E{last_tb})" if last_tb >= first_tb else 0.0,
        ]
        for c_i, val in enumerate(tot, start=1):
            write_cell(
                ws_tb,
                next_tb,
                c_i,
                val,
                theme,
                is_numeric=(c_i >= 3),
                num_format=ACCOUNTING_FMT if c_i >= 3 else None,
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        autofit_sheet_columns(ws_tb)

        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Trial Balance Totals & Check (Live Formulas)",
            [
                (
                    "Account Count",
                    f"=COUNTA(Trial_Balance!A{first_tb}:A{last_tb})",
                    False,
                    INTEGER_FMT,
                ),
                ("Total Debits", f"=Trial_Balance!C{next_tb}", False, ACCOUNTING_FMT),
                ("Total Credits", f"=Trial_Balance!D{next_tb}", False, ACCOUNTING_FMT),
                (
                    "Net Out-of-Balance",
                    f"=Trial_Balance!C{next_tb}-Trial_Balance!D{next_tb}",
                    False,
                    ACCOUNTING_FMT,
                ),
                (
                    "Balance Status",
                    f'=IF(ABS(B{s_row + 4})<0.01,"BALANCED","OUT_OF_BALANCE")',
                    False,
                    None,
                ),
            ],
            theme,
        )

    elif sys_name == "finance-history.close_calendar":
        meta = [
            ("Calendar ID", detail.get("calendar_id", record.record), False),
            ("Fiscal Year", detail.get("fiscal_year", ""), True),
            ("Deadline Rule", detail.get("close_deadline_rule", ""), False),
            ("Timezone", detail.get("timezone_for_cutoff", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "FISCAL CLOSE CALENDAR SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        ws_cal = wb.create_sheet(title="Trial_Balance")
        c_row = apply_sheet_chrome(
            ws_cal,
            "CLOSE PERIODS & HOLIDAYS",
            str(detail.get("calendar_id", "")),
            plan,
            theme,
            max_col=5,
        )
        c_row = write_section_header(ws_cal, c_row, "1. Accounting Close Periods", theme, max_col=5)
        periods = detail.get("periods") or []
        p_headers, p_rows, _ = _dict_table_rows(
            periods, ["period", "period_end", "close_deadline", "cutoff_at"]
        )
        _, fp, np_row = write_table(ws_cal, c_row, p_headers, p_rows, theme)
        lp = np_row - 1
        c_row = np_row + 1
        c_row = write_section_header(
            ws_cal, c_row, "2. Observed Federal Holidays", theme, max_col=5
        )
        holidays = detail.get("holidays") or []
        h_headers, h_rows, _ = _dict_table_rows(holidays, ["date", "name"])
        _, fh, nh_row = write_table(ws_cal, c_row, h_headers, h_rows, theme)
        lh = nh_row - 1
        autofit_sheet_columns(ws_cal)

        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Calendar Completeness Counts (Live Formulas)",
            [
                (
                    "Close Periods Defined",
                    f"=COUNTA(Trial_Balance!A{fp}:A{lp})",
                    False,
                    INTEGER_FMT,
                ),
                ("Holidays Observed", f"=COUNTA(Trial_Balance!A{fh}:A{lh})", False, INTEGER_FMT),
            ],
            theme,
        )

    elif sys_name == "finance-history.cross_ledger_review":
        meta = [
            ("Review ID", detail.get("review_id", record.record), False),
            ("Prepared By", detail.get("prepared_by", ""), False),
            ("Status", detail.get("status", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "CROSS-LEDGER REVIEW SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        ws_rev = wb.create_sheet(title="Trial_Balance")
        r_row = apply_sheet_chrome(
            ws_rev,
            "CROSS-LEDGER REVIEW ITEMS",
            str(detail.get("review_id", "")),
            plan,
            theme,
            max_col=6,
        )
        r_row = write_section_header(ws_rev, r_row, "Review Checklist & Findings", theme, max_col=6)
        items = detail.get("items") or []
        headers, rows, num_cols = _dict_table_rows(
            items, ["key", "check", "status", "finding", "corrections", "resolution"]
        )
        _, fr, nr = write_table(
            ws_rev, r_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        lr = nr - 1
        st_col = next((i for i, h in enumerate(headers) if h.lower() == "status"), 2)
        st_ltr = get_column_letter(st_col + 1)
        autofit_sheet_columns(ws_rev)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Review Metrics (Live Formulas)",
            [
                ("Total Review Checks", f"=COUNTA(Trial_Balance!A{fr}:A{lr})", False, INTEGER_FMT),
                (
                    "Open / Flagged Items",
                    f'=COUNTIF(Trial_Balance!{st_ltr}{fr}:{st_ltr}{lr},"*OPEN*")',
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )

    elif sys_name in {"operating_period_ledger", "period-history.operating_period_ledger"}:
        plan_obj = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
        meta = [
            ("Period ID", plan_obj.get("period_id", record.record), False),
            ("Owner ID", plan_obj.get("owner_id", ""), False),
            ("Period Start", plan_obj.get("period_start", ""), False),
            ("Period End", plan_obj.get("period_end_exclusive", ""), False),
            ("Qualification", payload.get("qualification", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb, "OPERATING PERIOD LEDGER SUMMARY", record, plan, brand, theme, exceptions, meta
        )
        ws_pl = wb.create_sheet(title="Trial_Balance")
        p_row = apply_sheet_chrome(
            ws_pl,
            "DECLARED INVENTORY & SCHEDULE",
            str(plan_obj.get("period_id", record.record)),
            plan,
            theme,
            max_col=7,
        )
        p_row = write_section_header(ws_pl, p_row, "1. Declared Schedule", theme, max_col=7)
        sched = plan_obj.get("schedule") or []
        s_headers, s_rows, _ = _dict_table_rows(
            sched,
            [
                "id",
                "control_id",
                "due_at",
                "window_start",
                "window_end_exclusive",
                "inventory_ids",
                "depends_on",
            ],
        )
        _, fs, ns_row = write_table(ws_pl, p_row, s_headers, s_rows, theme)
        ls = ns_row - 1
        p_row = ns_row + 1
        p_row = write_section_header(ws_pl, p_row, "2. Declared Inventory", theme, max_col=7)
        inv = plan_obj.get("inventory") or []
        i_headers, i_rows, _ = _dict_table_rows(inv, ["id", "description"])
        _, fi, ni_row = write_table(ws_pl, p_row, i_headers, i_rows, theme)
        li = ni_row - 1
        autofit_sheet_columns(ws_pl)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Declared Period Counts (Live Formulas)",
            [
                ("Scheduled Activities", f"=COUNTA(Trial_Balance!A{fs}:A{ls})", False, INTEGER_FMT),
                (
                    "Declared Inventory Objects",
                    f"=COUNTA(Trial_Balance!A{fi}:A{li})",
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )

    else:
        # finance-history.close_task, cost_center_master, gl_account_master
        meta = [
            (
                "Master / Task Key",
                detail.get("account_code")
                or detail.get("cost_center")
                or detail.get("task_id")
                or record.record,
                False,
            ),
            ("Name / Task", detail.get("name") or detail.get("task") or "", False),
            ("Status", detail.get("status", ""), False),
        ]
        ws_sum, s_row = _setup_summary_sheet(
            wb,
            f"FINANCE MASTER SCHEDULE ({record.system.split('.')[-1].upper()})",
            record,
            plan,
            brand,
            theme,
            exceptions,
            meta,
        )
        ws_m = wb.create_sheet(title="Trial_Balance")
        m_row = apply_sheet_chrome(
            ws_m, "MASTER RECORD ATTRIBUTES", record.record, plan, theme, max_col=4
        )
        m_row = write_section_header(ws_m, m_row, "Attribute Schedule", theme, max_col=4)
        attr_rows = []
        for k in sorted(detail):
            if k == "exceptions":
                continue
            v = detail[k]
            cat = "Control" if "control" in k or "status" in k or "approved" in k else "Attribute"
            attr_rows.append([k, cat, v if not isinstance(v, (dict, list)) else safe_text(v)])
        _, fm, nm = write_table(ws_m, m_row, ["Field", "Category", "Value"], attr_rows, theme)
        lm = nm - 1
        autofit_sheet_columns(ws_m)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Completeness & Status Checks (Live Formulas)",
            [
                ("Attributes Recorded", f"=COUNTA(Trial_Balance!A{fm}:A{lm})", False, INTEGER_FMT),
                (
                    "Populated Values",
                    f'=COUNTIF(Trial_Balance!C{fm}:C{lm},"<>")',
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )


# ---------------------------------------------------------------------------
# 3. xlsx_account_reconciliation
# ---------------------------------------------------------------------------
def _build_account_reconciliation(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"ACCOUNT RECONCILIATION ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "Primary Key",
                detail.get("reconciliation_id")
                or detail.get("tracker_id")
                or detail.get("return_id")
                or detail.get("remittance_id")
                or record.record,
                False,
            )
        ],
    )
    ws_rec = wb.create_sheet(title="Account_Reconciliation")
    r_row = apply_sheet_chrome(
        ws_rec, "RECONCILIATION & COMPUTATION", record.record, plan, theme, max_col=5
    )
    ws_sup = wb.create_sheet(title="Supporting_Lines")
    sup_row = apply_sheet_chrome(
        ws_sup, "SUPPORTING SCHEDULE LINES", record.record, plan, theme, max_col=8
    )

    if sys_name == "close-history.account_reconciliation":
        r_row = write_section_header(ws_rec, r_row, "GL vs Supporting Tie-Out", theme, max_col=5)
        fr = r_row + 1
        rec_rows = [
            ["Account", f"{detail.get('gl_account', '')} — {detail.get('account_name', '')}", ""],
            [
                "General Ledger Balance",
                _amt(detail.get("gl_balance", 0)),
                f"As of {detail.get('gl_detail_as_of', '')}",
            ],
            [
                "Supporting Schedule Balance",
                _amt(detail.get("supporting_balance", 0)),
                f"{len(detail.get('support_records') or [])} support refs",
            ],
            [
                "Computed Variance (GL - Support)",
                f"=B{fr + 1}-B{fr + 2}",
                f"Reported diff: {detail.get('difference', '0.00')}",
            ],
            [
                "Tie-Out Status",
                f'=IF(ABS(B{fr + 3})<0.01,"RECONCILED","VARIANCE")',
                detail.get("status", ""),
            ],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Line Item", "Amount / Value", "Reference"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        sup_recs = [{"support_record_id": x} for x in (detail.get("support_records") or [])]
        sup_row = write_section_header(
            ws_sup, sup_row, "Referenced Support Records", theme, max_col=5
        )
        headers, rows, _ = _dict_table_rows(sup_recs, ["support_record_id"])
        _, fs, ns = write_table(ws_sup, sup_row, headers, rows, theme)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Reconciliation Proof",
            [
                ("Computed Variance", f"=Account_Reconciliation!B{fr + 3}", False, ACCOUNTING_FMT),
                ("Status", f"=Account_Reconciliation!B{fr + 4}", False, None),
                (
                    "Support Records Linked",
                    f"=COUNTA(Supporting_Lines!A{fs}:A{ns - 1})",
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )

    elif sys_name == "benefits-history.contribution_remittance":
        r_row = write_section_header(
            ws_rec, r_row, "401(k) Contribution Remittance Tie-Out", theme, max_col=5
        )
        fr = r_row + 1
        policy_limit_days = int(detail.get("policy_limit_business_days", 3) or 3)
        rec_rows = [
            [
                "Covered Gross Wages",
                _amt(detail.get("covered_gross_wages", 0)),
                detail.get("payroll_run_id", ""),
            ],
            [
                "Elective Deferrals",
                _amt(detail.get("elective_deferrals", 0)),
                detail.get("plan_id", ""),
            ],
            ["Employer Match", _amt(detail.get("employer_match", 0)), ""],
            ["Loan Repayments", _amt(detail.get("loan_repayments", 0)), ""],
            [
                "Computed Total Remittance",
                f"=SUM(B{fr + 1}:B{fr + 3})",
                "Deferrals + Match + Loans",
            ],
            [
                "Reported Total Remitted",
                _amt(detail.get("total_remitted", 0)),
                detail.get("funding_reference", ""),
            ],
            ["Remittance Variance", f"=B{fr + 4}-B{fr + 5}", ""],
            [
                "Business Days After Pay Date",
                _amt(detail.get("business_days_after_pay_date", 0)),
                f"Policy limit: {policy_limit_days}",
            ],
            [
                "Timeliness Check",
                f'=IF(B{fr + 7}<={policy_limit_days},"TIMELY","LATE_REMITTANCE")',
                f"Funded: {detail.get('funded_on', '')}",
            ],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Component", "Amount / Days", "Reference"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        sup_row = write_section_header(ws_sup, sup_row, "Funding Metadata", theme, max_col=5)
        write_kv_block(
            ws_sup,
            sup_row,
            [(k, v, False) for k, v in sorted(detail.items()) if not isinstance(v, (list, dict))],
            theme,
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Remittance Tie-Out",
            [
                (
                    "Computed Total Remittance",
                    f"=Account_Reconciliation!B{fr + 4}",
                    False,
                    ACCOUNTING_FMT,
                ),
                (
                    "Remittance Variance",
                    f"=Account_Reconciliation!B{fr + 6}",
                    False,
                    ACCOUNTING_FMT,
                ),
                ("Timeliness Check", f"=Account_Reconciliation!B{fr + 8}", False, None),
            ],
            theme,
        )

    elif sys_name == "environmental-history.aro_annual_reconciliation":
        r_row = write_section_header(ws_rec, r_row, "ARO Liability Rollforward", theme, max_col=5)
        fr = r_row + 1
        rec_rows = [
            [
                "Opening ARO Liability",
                _amt(detail.get("opening_liability", 0)),
                detail.get("entity", ""),
            ],
            ["Accretion Expense", _amt(detail.get("accretion", 0)), ""],
            [
                "Revisions to Estimate",
                _amt(detail.get("revisions", 0)),
                detail.get("engineering_estimate", ""),
            ],
            ["Settlements", _amt(detail.get("settlements", 0)), ""],
            [
                "Computed Closing Liability",
                f"=SUM(B{fr}:B{fr + 3})",
                "Opening + Accretion + Revisions + Settlements",
            ],
            [
                "Reported Closing Liability",
                _amt(detail.get("closing_liability", 0)),
                f"As of {detail.get('as_of', '')}",
            ],
            ["Rollforward Difference", f"=B{fr + 4}-B{fr + 5}", ""],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Rollforward Line", "Amount (USD)", "Notes"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        sup_row = write_section_header(
            ws_sup, sup_row, "Permit & Engineering Basis", theme, max_col=5
        )
        write_kv_block(
            ws_sup,
            sup_row,
            [(k, v, "cost" in k) for k, v in sorted(detail.items()) if k != "exceptions"],
            theme,
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. ARO Tie-Out",
            [
                (
                    "Computed Closing Liability",
                    f"=Account_Reconciliation!B{fr + 4}",
                    False,
                    ACCOUNTING_FMT,
                ),
                (
                    "Rollforward Difference",
                    f"=Account_Reconciliation!B{fr + 6}",
                    False,
                    ACCOUNTING_FMT,
                ),
            ],
            theme,
        )

    elif sys_name == "intercompany-history.cost_allocation_run":
        pools = detail.get("pools") or []
        sup_row = write_section_header(ws_sup, sup_row, "Cost Allocation Pools", theme, max_col=8)
        headers, rows, num_cols = _dict_table_rows(
            pools,
            [
                "pool",
                "name",
                "cost_center",
                "allocation_key",
                "pool_cost",
                "bst_share",
                "bst_charge",
                "aru_retained",
            ],
        )
        _, fs, ns = write_table(
            ws_sup, sup_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        ls = ns - 1
        tot = _sum_totals_row(headers, num_cols, fs, ls)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_sup,
                ns,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        bst_idx = next((i for i, h in enumerate(headers) if "bst charge" in h.lower()), 0)
        bst_ltr = get_column_letter(bst_idx + 1)

        r_row = write_section_header(
            ws_rec, r_row, "Intercompany Allocation Tie-Out", theme, max_col=4
        )
        fr = r_row + 1
        rec_rows = [
            ["Sum of Pool BST Charges", f"=Supporting_Lines!{bst_ltr}{ns}"],
            ["Reported Total BST Charge", _amt(detail.get("total_bst_charge", 0))],
            ["Allocation Variance", f"=B{fr}-B{fr + 1}"],
            ["Tie-Out Status", f'=IF(ABS(B{fr + 2})<0.01,"RECONCILED","VARIANCE")'],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Line Item", "Amount / Status"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Allocation Tie-Out",
            [
                ("Computed BST Charge", f"=Account_Reconciliation!B{fr}", False, ACCOUNTING_FMT),
                ("Variance", f"=Account_Reconciliation!B{fr + 2}", False, ACCOUNTING_FMT),
            ],
            theme,
        )

    elif sys_name == "intercompany-history.intercompany_reconciliation":
        pairs = detail.get("pairs") or []
        sup_row = write_section_header(
            ws_sup, sup_row, "Intercompany Counterparty Pairs", theme, max_col=7
        )
        headers, rows, num_cols = _dict_table_rows(
            pairs,
            [
                "receivable_entity",
                "payable_entity",
                "receivable_balance_1150",
                "payable_balance_2150",
                "difference",
                "documents",
                "investigation",
            ],
        )
        _, fs, ns = write_table(
            ws_sup, sup_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        ls = ns - 1
        tot = _sum_totals_row(headers, num_cols, fs, ls)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_sup,
                ns,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        diff_idx = next((i for i, h in enumerate(headers) if h.lower() == "difference"), 4)
        diff_ltr = get_column_letter(diff_idx + 1)

        r_row = write_section_header(
            ws_rec, r_row, "Consolidation Elimination Summary", theme, max_col=4
        )
        fr = r_row + 1
        rec_rows = [
            ["Total Intercompany Difference", f"=Supporting_Lines!{diff_ltr}{ns}"],
            ["Elimination Conclusion", detail.get("elimination", "")],
            ["Tie-Out Status", f'=IF(ABS(B{fr})<0.01,"ELIMINATES_CLEANLY","VARIANCE_OPEN")'],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Metric", "Value"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Intercompany Tie-Out",
            [
                (
                    "Net Intercompany Difference",
                    f"=Account_Reconciliation!B{fr}",
                    False,
                    ACCOUNTING_FMT,
                ),
                ("Elimination Status", f"=Account_Reconciliation!B{fr + 2}", False, None),
            ],
            theme,
        )

    elif sys_name == "pbc-history.status_tracker":
        items = detail.get("items") or []
        sup_row = write_section_header(ws_sup, sup_row, "PBC Request Items", theme, max_col=5)
        headers, rows, _ = _dict_table_rows(
            items, ["item", "due_date", "status", "cited_submission_version"]
        )
        _, fs, ns = write_table(ws_sup, sup_row, headers, rows, theme, freeze_header=True)
        ls = ns - 1
        st_idx = next((i for i, h in enumerate(headers) if h.lower() == "status"), 2)
        st_ltr = get_column_letter(st_idx + 1)

        r_row = write_section_header(ws_rec, r_row, "PBC Completeness Tracker", theme, max_col=4)
        fr = r_row + 1
        rec_rows = [
            ["Total PBC Items", f"=COUNTA(Supporting_Lines!A{fs}:A{ls})", "Count of tracked items"],
            [
                "Items Received",
                f'=COUNTIF(Supporting_Lines!{st_ltr}{fs}:{st_ltr}{ls},"RECEIVED")',
                f"Reported: {detail.get('received_items', 0)}",
            ],
            ["Items Open", f"=B{fr}-B{fr + 1}", f"Reported: {detail.get('open_items', 0)}"],
        ]
        write_table(
            ws_rec,
            r_row,
            ["Metric", "Count", "Reference"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: INTEGER_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. PBC Status Counts (Live Formulas)",
            [
                ("Total Tracked Items", f"=Account_Reconciliation!B{fr}", False, INTEGER_FMT),
                ("Received Items", f"=Account_Reconciliation!B{fr + 1}", False, INTEGER_FMT),
                ("Open Items", f"=Account_Reconciliation!B{fr + 2}", False, INTEGER_FMT),
            ],
            theme,
        )

    elif sys_name in {"tax-history.sales_tax_return", "tax-history.use_tax_return"}:
        r_row = write_section_header(ws_rec, r_row, "Sales / Use Tax Calculation", theme, max_col=4)
        fr = r_row + 1
        if sys_name == "tax-history.sales_tax_return":
            rec_rows = [
                ["Gross Sales", _amt(detail.get("gross_sales", 0))],
                ["Nontaxable Services", _amt(detail.get("nontaxable_services", 0))],
                ["Taxable Sales", _amt(detail.get("taxable_sales", 0))],
                ["State Tax (4%)", _amt(detail.get("state_tax_4pct", 0))],
                ["County Tax (1%)", _amt(detail.get("county_tax_1pct", 0))],
                ["Computed Total Tax", f"=B{fr + 3}+B{fr + 4}"],
                ["Reported Tax Due", _amt(detail.get("tax_due", 0))],
                ["Variance", f"=B{fr + 5}-B{fr + 6}"],
            ]
            certs = detail.get("exempt_sales_by_certificate") or []
            sup_row = write_section_header(
                ws_sup, sup_row, "Exempt Sales by Certificate", theme, max_col=4
            )
            ch, cr, cnum = _dict_table_rows(
                certs or [{"certificate_id": "(none)", "amount": 0}],
                ["certificate_id", "customer_id", "amount"],
            )
            _, fs, ns = write_table(ws_sup, sup_row, ch, cr, theme, numeric_cols=cnum)
        else:
            rec_rows = [
                ["Taxable Purchases", _amt(detail.get("taxable_purchases", 0))],
                ["State Rate", _amt(detail.get("state_rate", 0))],
                ["Local Rate", _amt(detail.get("local_rate", 0))],
                ["Computed Use Tax", f"=B{fr}*(B{fr + 1}+B{fr + 2})"],
                ["Reported Tax Due", _amt(detail.get("tax_due", 0))],
                ["Variance", f"=B{fr + 3}-B{fr + 4}"],
            ]
            sup_row = write_section_header(ws_sup, sup_row, "Filing Details", theme, max_col=4)
            write_kv_block(
                ws_sup,
                sup_row,
                [(k, v, False) for k, v in sorted(detail.items()) if not isinstance(v, dict)],
                theme,
            )
        write_table(
            ws_rec,
            r_row,
            ["Line Item", "Amount / Rate"],
            rec_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Tax Tie-Out",
            [
                (
                    "Computed Tax",
                    f"=Account_Reconciliation!B{fr + 5}"
                    if sys_name == "tax-history.sales_tax_return"
                    else f"=Account_Reconciliation!B{fr + 3}",
                    False,
                    ACCOUNTING_FMT,
                ),
                (
                    "Variance",
                    f"=Account_Reconciliation!B{fr + 7}"
                    if sys_name == "tax-history.sales_tax_return"
                    else f"=Account_Reconciliation!B{fr + 5}",
                    False,
                    ACCOUNTING_FMT,
                ),
            ],
            theme,
        )

    else:
        # Generic rich account reconciliation for accrual_schedule, closure_cost_estimate,
        # lobbying_reconciliation, form_1099_workpaper, provision_workpaper,
        # vendor_1099_population, qre_computation, nondiscrimination_test
        list_key = next(
            (
                k
                for k in ("rows", "entities", "vendors_flagged", "scope_elements", "tests")
                if isinstance(detail.get(k), list) and detail[k]
            ),
            None,
        )
        sup_row = write_section_header(
            ws_sup, sup_row, f"Detail Schedule ({list_key or 'Attributes'})", theme, max_col=8
        )
        if list_key and isinstance(detail[list_key][0], dict):
            headers, rows, num_cols = _dict_table_rows(detail[list_key])
            _, fs, ns = write_table(
                ws_sup, sup_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
            )
            ls = ns - 1
            tot = _sum_totals_row(headers, num_cols, fs, ls)
            for c_i, v in enumerate(tot, start=1):
                write_cell(
                    ws_sup,
                    ns,
                    c_i,
                    v,
                    theme,
                    is_numeric=((c_i - 1) in num_cols),
                    font=theme.total_font,
                    fill=theme.total_fill,
                    border=theme.total_border,
                )
        else:
            items_list = (
                [{"item": x} for x in (detail.get(list_key) or [])]
                if list_key
                else [
                    {"field": k, "value": v} for k, v in sorted(detail.items()) if k != "exceptions"
                ]
            )
            headers, rows, num_cols = _dict_table_rows(items_list)
            _, fs, ns = write_table(ws_sup, sup_row, headers, rows, theme, numeric_cols=num_cols)
            ls = ns - 1

        r_row = write_section_header(ws_rec, r_row, "Schedule Summary & Totals", theme, max_col=4)
        scalar_rows = []
        for k in sorted(detail):
            if k in {"exceptions", list_key}:
                continue
            v = detail[k]
            parsed = parse_decimal_number(v, allow_int_string=False)
            if parsed is not None or (isinstance(v, dict) and "amount" in v):
                scalar_rows.append([k.replace("_", " ").title(), _amt(v)])
            elif not isinstance(v, (dict, list)):
                scalar_rows.append([k.replace("_", " ").title(), v])
        if not scalar_rows:
            scalar_rows = [["Record", record.record]]
        _, fr, nr = write_table(ws_rec, r_row, ["Line Item", "Value / Amount"], scalar_rows, theme)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Schedule Counts (Live Formulas)",
            [
                ("Supporting Rows", f"=COUNTA(Supporting_Lines!A{fs}:A{ls})", False, INTEGER_FMT),
                (
                    "Schedule Lines",
                    f"=COUNTA(Account_Reconciliation!A{fr}:A{nr - 1})",
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )

    autofit_sheet_columns(ws_rec)
    autofit_sheet_columns(ws_sup)


# ---------------------------------------------------------------------------
# 4. xlsx_cutoff_population
# ---------------------------------------------------------------------------
def _build_cutoff_population(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"CUTOFF & SUBLEDGER POPULATION ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "Period / Quarter",
                detail.get("quarter")
                or detail.get("gl_period")
                or detail.get("event_period")
                or "",
                False,
            )
        ],
    )
    ws_pop = wb.create_sheet(title="Cutoff_Population")
    p_row = apply_sheet_chrome(
        ws_pop, "CUTOFF POPULATION SCHEDULE", record.record, plan, theme, max_col=9
    )
    p_row = write_section_header(ws_pop, p_row, "Population Line Items", theme, max_col=9)

    if sys_name == "close-history.cutoff_population":
        items = detail.get("items") or []
        if items and isinstance(items[0], dict):
            headers, rows, num_cols = _dict_table_rows(
                items,
                [
                    "record",
                    "kind",
                    "event_period",
                    "recorded_period",
                    "amount",
                    "recorded_via",
                    "flags",
                ],
            )
            headers.append("Period Match")
            ep_idx = next((i for i, h in enumerate(headers) if "event period" in h.lower()), 2)
            rp_idx = next((i for i, h in enumerate(headers) if "recorded period" in h.lower()), 3)
            ep_ltr = get_column_letter(ep_idx + 1)
            rp_ltr = get_column_letter(rp_idx + 1)
            fp = p_row + 1
            hl: dict[int, Any] = {}
            for idx, r in enumerate(rows):
                r_num = fp + idx
                r.append(f'=IF({ep_ltr}{r_num}={rp_ltr}{r_num},"MATCH","CUTOFF_ERROR")')
                if items[idx].get("event_period") != items[idx].get("recorded_period") or items[
                    idx
                ].get("flags"):
                    hl[idx] = theme.err_fill
            _, fp, np = write_table(
                ws_pop,
                p_row,
                headers,
                rows,
                theme,
                numeric_cols=num_cols,
                highlight_rows=hl,
                freeze_header=True,
            )
            lp = np - 1
            tot = _sum_totals_row(headers, num_cols, fp, lp)
            for c_i, v in enumerate(tot, start=1):
                write_cell(
                    ws_pop,
                    np,
                    c_i,
                    v,
                    theme,
                    is_numeric=((c_i - 1) in num_cols),
                    font=theme.total_font,
                    fill=theme.total_fill,
                    border=theme.total_border,
                )
            match_ltr = get_column_letter(len(headers))
            amt_idx = next((i for i, h in enumerate(headers) if h.lower() == "amount"), 4)
            amt_ltr = get_column_letter(amt_idx + 1)
            _write_summary_tieout_section(
                ws_sum,
                s_row,
                "2. Cutoff Testing Summary (Live Formulas)",
                [
                    (
                        "Population Items",
                        f"=COUNTA(Cutoff_Population!A{fp}:A{lp})",
                        False,
                        INTEGER_FMT,
                    ),
                    (
                        "Total Population Amount",
                        f"=Cutoff_Population!{amt_ltr}{np}",
                        False,
                        ACCOUNTING_FMT,
                    ),
                    (
                        "Cutoff Period Errors",
                        f'=COUNTIF(Cutoff_Population!{match_ltr}{fp}:{match_ltr}{lp},"CUTOFF_ERROR")',
                        False,
                        INTEGER_FMT,
                    ),
                ],
                theme,
            )
        else:
            rows = [[x] for x in items] or [["(none)"]]
            _, fp, np = write_table(ws_pop, p_row, ["Record ID"], rows, theme)
            _write_summary_tieout_section(
                ws_sum,
                s_row,
                "2. Population Summary",
                [
                    (
                        "Population Item Count",
                        f"=COUNTA(Cutoff_Population!A{fp}:A{np - 1})",
                        False,
                        INTEGER_FMT,
                    )
                ],
                theme,
            )

        tests = detail.get("tests") or []
        if tests:
            ws_t = wb.create_sheet(title="Cutoff_Tests")
            t_row = apply_sheet_chrome(
                ws_t, "CUTOFF AUDIT TESTS", record.record, plan, theme, max_col=7
            )
            t_row = write_section_header(
                ws_t, t_row, "Sample Cutoff Test Results", theme, max_col=7
            )
            th, tr, tn = _dict_table_rows(tests)
            write_table(ws_t, t_row, th, tr, theme, numeric_cols=tn, freeze_header=True)
            autofit_sheet_columns(ws_t)
    else:
        # invoice_register, receiving_log, shipment_log
        qty = _amt(detail.get("quantity", 1)) if "quantity" in detail else 1
        unit_val = _amt(
            detail.get("unit_cost") or detail.get("unit_price") or detail.get("amount") or 0
        )
        ext_val = _amt(detail.get("extended_amount") or detail.get("amount") or 0)
        fp = p_row + 1
        rows = [
            [
                record.record,
                detail.get("description")
                or detail.get("event_description")
                or detail.get("direction")
                or "",
                detail.get("event_period") or detail.get("gl_period") or "",
                qty,
                unit_val,
                f"=D{fp}*E{fp}",
                ext_val,
                f"=F{fp}-G{fp}",
            ]
        ]
        _, fp, np = write_table(
            ws_pop,
            p_row,
            [
                "Record ID",
                "Description",
                "Period",
                "Quantity",
                "Unit Price/Cost",
                "Computed Extended",
                "Reported Extended",
                "Variance",
            ],
            rows,
            theme,
            numeric_cols={3, 4, 5, 6, 7},
            col_formats={
                4: ACCOUNTING_FMT,
                5: ACCOUNTING_FMT,
                6: ACCOUNTING_FMT,
                7: ACCOUNTING_FMT,
            },
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Transaction Proof (Live Formulas)",
            [
                ("Computed Extended Amount", f"=Cutoff_Population!F{fp}", False, ACCOUNTING_FMT),
                ("Variance vs Reported", f"=Cutoff_Population!H{fp}", False, ACCOUNTING_FMT),
            ],
            theme,
        )

    autofit_sheet_columns(ws_pop)


# ---------------------------------------------------------------------------
# 5. xlsx_ar_aging
# ---------------------------------------------------------------------------
def _build_ar_aging(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"ACCOUNTS RECEIVABLE ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            ("Entity", detail.get("entity_legal_name") or detail.get("entity_id", ""), False),
            ("As Of", detail.get("as_of", ""), False),
        ],
    )
    ws_ar = wb.create_sheet(title="AR_Aging")
    a_row = apply_sheet_chrome(
        ws_ar, "ACCOUNTS RECEIVABLE AGING & SCHEDULE", record.record, plan, theme, max_col=8
    )

    if sys_name == "customer-history.ar_aging_report":
        a_row = write_section_header(
            ws_ar, a_row, "1. Customer Receivables & Aging Buckets", theme, max_col=8
        )
        buckets = detail.get("buckets") or {}
        customers = detail.get("customers") or {}
        cust_headers = [
            "Customer ID",
            "Legal Name",
            "Invoices",
            "Current / Open",
            "Unapplied",
            "Computed Total",
            "Reported Total",
            "Notes",
        ]
        cust_rows: list[list[Any]] = []
        fc = a_row + 1
        for idx, cid in enumerate(sorted(customers)):
            cinfo = customers[cid]
            r_num = fc + idx
            tot_val = _amt(cinfo.get("total", 0))
            unap_val = _amt(cinfo.get("unapplied", 0))
            open_val = (
                (tot_val - unap_val)
                if isinstance(tot_val, (int, float)) and isinstance(unap_val, (int, float))
                else tot_val
            )
            cust_rows.append(
                [
                    cid,
                    cinfo.get("legal_name", ""),
                    cinfo.get("invoices", []),
                    open_val,
                    unap_val,
                    f"=D{r_num}+E{r_num}",
                    tot_val,
                    cinfo.get("note", ""),
                ]
            )
        _, fc, nc = write_table(
            ws_ar,
            a_row,
            cust_headers,
            cust_rows,
            theme,
            numeric_cols={3, 4, 5, 6},
            col_formats={
                3: ACCOUNTING_FMT,
                4: ACCOUNTING_FMT,
                5: ACCOUNTING_FMT,
                6: ACCOUNTING_FMT,
            },
        )
        lc = nc - 1
        tot = _sum_totals_row(cust_headers, {3, 4, 5, 6}, fc, lc)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_ar,
                nc,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in {3, 4, 5, 6}),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )

        b_start = nc + 2
        b_start = write_section_header(ws_ar, b_start, "2. Aging Bucket Totals", theme, max_col=8)
        b_headers = [
            "Current",
            "31-60 Days",
            "61-90 Days",
            "Over 90 Days",
            "Unapplied",
            "Bucket Sum",
            "Reported Total",
            "Variance",
        ]
        fb = b_start + 1
        b_rows = [
            [
                _amt(buckets.get("current", 0)),
                _amt(buckets.get("31_60", 0)),
                _amt(buckets.get("61_90", 0)),
                _amt(buckets.get("over_90", 0)),
                _amt(buckets.get("unapplied", 0)),
                f"=SUM(A{fb}:E{fb})",
                _amt(detail.get("total", 0)),
                f"=F{fb}-G{fb}",
            ]
        ]
        write_table(
            ws_ar,
            b_start,
            b_headers,
            b_rows,
            theme,
            numeric_cols=set(range(8)),
            col_formats=dict.fromkeys(range(8), ACCOUNTING_FMT),
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. AR Aging Totals (Live Formulas)",
            [
                ("Customer Total", f"=AR_Aging!F{nc}", False, ACCOUNTING_FMT),
                ("Bucket Sum", f"=AR_Aging!F{fb}", False, ACCOUNTING_FMT),
                ("Bucket vs Reported Variance", f"=AR_Aging!H{fb}", False, ACCOUNTING_FMT),
            ],
            theme,
        )
    else:
        # customer-history.ar_reconciliation
        a_row = write_section_header(ws_ar, a_row, "1. AR Subledger Rollforward", theme, max_col=5)
        rf = detail.get("rollforward") or {}
        fr = a_row + 1
        rf_rows = [
            ["Opening Balance", _amt(rf.get("opening", 0))],
            ["Invoices Billed", _amt(rf.get("invoices", 0))],
            ["Cash Applied", _amt(rf.get("cash_applied", 0))],
            ["Credit Memos", _amt(rf.get("credit_memos", 0))],
            ["Write-Offs", _amt(rf.get("write_offs", 0))],
            ["Computed Closing Subledger", f"=SUM(B{fr}:B{fr + 4})"],
            ["Reported Closing Subledger", _amt(rf.get("closing", 0))],
            ["GL Balance (Account 1100)", _amt((detail.get("gl_balance") or {}).get("total", 0))],
            ["GL Less Subledger", f"=B{fr + 7}-B{fr + 5}"],
        ]
        write_table(
            ws_ar,
            a_row,
            ["Rollforward Component", "Amount (USD)"],
            rf_rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. AR GL-to-Subledger Tie-Out",
            [
                ("Computed Closing Subledger", f"=AR_Aging!B{fr + 5}", False, ACCOUNTING_FMT),
                ("GL Less Subledger", f"=AR_Aging!B{fr + 8}", False, ACCOUNTING_FMT),
                ("Reconciliation Result", detail.get("result", ""), False, None),
            ],
            theme,
        )
    autofit_sheet_columns(ws_ar)


# ---------------------------------------------------------------------------
# 6. xlsx_ppe_rollforward
# ---------------------------------------------------------------------------
def _build_ppe_rollforward(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"FIXED ASSETS & PPE ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [("Period", detail.get("period", ""), False)],
    )
    ws_ppe = wb.create_sheet(title="PPE_Rollforward")
    p_row = apply_sheet_chrome(
        ws_ppe, "PROPERTY, PLANT & EQUIPMENT ROLLFORWARD", record.record, plan, theme, max_col=10
    )

    if sys_name == "fixedasset-history.ppe_rollforward_leadsheet":
        p_row = write_section_header(
            ws_ppe,
            p_row,
            "Cost & Accumulated Depreciation Rollforward by Entity",
            theme,
            max_col=10,
        )
        entities = detail.get("entities") or {}
        headers = [
            "Entity",
            "Cost Opening",
            "Additions",
            "Disposals Cost",
            "Cost Closing (Formula)",
            "AD Opening",
            "Depreciation",
            "AD Disposals",
            "AD Closing (Formula)",
            "Net Book Value (Formula)",
        ]
        rows: list[list[Any]] = []
        fp = p_row + 1
        for idx, ent in enumerate(sorted(entities)):
            e = entities[ent]
            r_num = fp + idx
            rows.append(
                [
                    ent,
                    _amt(e.get("cost_opening", 0)),
                    _amt(e.get("additions", 0)),
                    _amt(e.get("disposals_cost", 0)),
                    f"=B{r_num}+C{r_num}-D{r_num}",
                    _amt(e.get("ad_opening", 0)),
                    _amt(e.get("depreciation", 0)),
                    _amt(e.get("ad_disposals", 0)),
                    f"=F{r_num}+G{r_num}-H{r_num}",
                    f"=E{r_num}-I{r_num}",
                ]
            )
        _, fp, np = write_table(
            ws_ppe,
            p_row,
            headers,
            rows,
            theme,
            numeric_cols=set(range(1, 10)),
            col_formats=dict.fromkeys(range(1, 10), ACCOUNTING_FMT),
        )
        lp = np - 1
        tot = _sum_totals_row(headers, set(range(1, 10)), fp, lp)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_ppe,
                np,
                c_i,
                v,
                theme,
                is_numeric=(c_i > 1),
                num_format=ACCOUNTING_FMT if c_i > 1 else None,
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. PPE Rollforward Totals (Live Formulas)",
            [
                ("Total Closing Cost", f"=PPE_Rollforward!E{np}", False, ACCOUNTING_FMT),
                ("Total Closing Accum. Depr.", f"=PPE_Rollforward!I{np}", False, ACCOUNTING_FMT),
                ("Total Net Book Value", f"=PPE_Rollforward!J{np}", False, ACCOUNTING_FMT),
                ("FY Depreciation Expense", f"=PPE_Rollforward!G{np}", False, ACCOUNTING_FMT),
            ],
            theme,
        )
    elif sys_name == "fixedasset-history.asset_register":
        p_row = write_section_header(
            ws_ppe, p_row, "Fixed Asset Card & Depreciation", theme, max_col=7
        )
        dep = detail.get("depreciation") or {}
        fp = p_row + 1
        rows = [
            [
                detail.get("asset_tag", record.record),
                detail.get("entity_id", ""),
                detail.get("description", ""),
                _amt(detail.get("cost", 0)),
                _amt(detail.get("accumulated_depreciation_2027_01_01", 0)),
                _amt(dep.get("monthly_amount", 0)),
                f"=D{fp}-E{fp}",
            ]
        ]
        write_table(
            ws_ppe,
            p_row,
            [
                "Asset Tag",
                "Entity",
                "Description",
                "Cost",
                "Opening AD",
                "Monthly Depr.",
                "Opening NBV",
            ],
            rows,
            theme,
            numeric_cols={3, 4, 5, 6},
            col_formats=dict.fromkeys((3, 4, 5, 6), ACCOUNTING_FMT),
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Asset Valuation",
            [
                ("Opening Net Book Value", f"=PPE_Rollforward!G{fp}", False, ACCOUNTING_FMT),
                (
                    "Annualized Depreciation (12m)",
                    f"=PPE_Rollforward!F{fp}*12",
                    False,
                    ACCOUNTING_FMT,
                ),
            ],
            theme,
        )
    else:
        # depreciation_run or rollforward_reconciliation
        items = detail.get("lines") or detail.get("assets") or []
        p_row = write_section_header(ws_ppe, p_row, "Asset Depreciation Schedule", theme, max_col=7)
        headers, rows, num_cols = _dict_table_rows(items)
        _, fp, np = write_table(
            ws_ppe, p_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        lp = np - 1
        tot = _sum_totals_row(headers, num_cols, fp, lp)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_ppe,
                np,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        dep_idx = next((i for i, h in enumerate(headers) if "depreciation" in h.lower()), 1)
        dep_ltr = get_column_letter(dep_idx + 1)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Depreciation Schedule Totals",
            [
                ("Asset Lines", f"=COUNTA(PPE_Rollforward!A{fp}:A{lp})", False, INTEGER_FMT),
                ("Total Depreciation", f"=PPE_Rollforward!{dep_ltr}{np}", False, ACCOUNTING_FMT),
            ],
            theme,
        )
    autofit_sheet_columns(ws_ppe)


# ---------------------------------------------------------------------------
# 7. xlsx_payroll_tieout
# ---------------------------------------------------------------------------
def _build_payroll_tieout(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"PAYROLL & WORKFORCE TIE-OUT ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "Period / Run",
                detail.get("run_id") or detail.get("period") or detail.get("tax_year") or "",
                False,
            )
        ],
    )
    ws_pay = wb.create_sheet(title="Payroll_Schedule")
    p_row = apply_sheet_chrome(
        ws_pay, "PAYROLL DETAIL SCHEDULE", record.record, plan, theme, max_col=10
    )
    ws_tie = wb.create_sheet(title="Tie_Out")
    t_row = apply_sheet_chrome(
        ws_tie, "PAYROLL TIE-OUT & RECONCILIATION", record.record, plan, theme, max_col=6
    )

    list_key = next(
        (
            k
            for k in ("runs", "companies", "deposits", "rows", "employees", "comparisons")
            if isinstance(detail.get(k), list) and detail[k]
        ),
        None,
    )
    items = detail.get(list_key) or [] if list_key else []
    p_row = write_section_header(
        ws_pay, p_row, f"Schedule: {list_key or 'Details'}", theme, max_col=10
    )
    if items and isinstance(items[0], dict):
        # Flatten nested dict fields cleanly for payroll_register companies
        flat_items = []
        for it in items:
            row_d = {}
            for k, v in it.items():
                if k == "totals" and isinstance(v, dict):
                    for tk, tv in v.items():
                        row_d[f"total_{tk}"] = tv
                elif isinstance(v, (dict, list)):
                    row_d[k] = safe_text(v)
                else:
                    row_d[k] = v
            flat_items.append(row_d)
        headers, rows, num_cols = _dict_table_rows(flat_items)
        _, fp, np = write_table(
            ws_pay, p_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        lp = np - 1
        tot = _sum_totals_row(headers, num_cols, fp, lp)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_pay,
                np,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
    else:
        _, fp, np = write_table(
            ws_pay, p_row, ["Field", "Value"], [[k, v] for k, v in sorted(detail.items())], theme
        )
        lp = np - 1

    t_row = write_section_header(ws_tie, t_row, "Payroll Control Tie-Out", theme, max_col=6)
    ft = t_row + 1
    if sys_name == "payroll-history.register_journal_tieout":
        tie_rows = [
            ["Register Cost Total", _amt(detail.get("register_cost_total", 0))],
            ["Journal Expense Total", _amt(detail.get("journal_expense_total", 0))],
            ["Computed Variance", f"=B{ft}-B{ft + 1}"],
            ["Tie-Out Status", f'=IF(ABS(B{ft + 2})<0.01,"RECONCILED","VARIANCE")'],
        ]
    elif sys_name == "payroll-history.payroll_register":
        ts = detail.get("timesheet_tieout") or {}
        tie_rows = [
            ["Register Overtime Hours", _amt(ts.get("register_overtime_hours", 0))],
            ["Timesheet Overtime Hours", _amt(ts.get("timesheet_overtime_hours", 0))],
            ["Overtime Hour Difference", f"=B{ft}-B{ft + 1}"],
            ["Tie-Out Status", f'=IF(ABS(B{ft + 2})<0.01,"RECONCILED","VARIANCE")'],
        ]
    elif sys_name == "payroll-history.w2_reconciliation":
        w3 = detail.get("w3_totals") or {}
        tie_rows = [[k.replace("_", " ").title(), _amt(v)] for k, v in sorted(w3.items())]
        tie_rows.append(
            ["Computed SS + Medicare Wages Check", f"=COUNT(B{ft}:B{ft + len(tie_rows) - 1})"]
        )
    else:
        tie_rows = [
            ["Schedule Row Count", f"=COUNTA(Payroll_Schedule!A{fp}:A{lp})"],
            ["Reported Exceptions", len(exceptions)],
            ["Status", detail.get("result") or detail.get("status") or "RECORDED"],
        ]
    write_table(
        ws_tie,
        t_row,
        ["Tie-Out Metric", "Value"],
        tie_rows,
        theme,
        numeric_cols={1},
        col_formats={1: ACCOUNTING_FMT},
    )
    _write_summary_tieout_section(
        ws_sum,
        s_row,
        "2. Payroll Schedule & Tie-Out (Live Formulas)",
        [
            ("Schedule Rows", f"=COUNTA(Payroll_Schedule!A{fp}:A{lp})", False, INTEGER_FMT),
            (
                "Primary Tie-Out Metric",
                f"=Tie_Out!B{ft + 2}" if len(tie_rows) >= 3 else f"=Tie_Out!B{ft}",
                False,
                ACCOUNTING_FMT,
            ),
        ],
        theme,
    )
    autofit_sheet_columns(ws_pay)
    autofit_sheet_columns(ws_tie)


# ---------------------------------------------------------------------------
# 8. xlsx_lease_schedule
# ---------------------------------------------------------------------------
def _build_lease_schedule(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"ASC 842 LEASE ACCOUNTING ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "Lease / Register ID",
                detail.get("lease_id") or detail.get("register_id") or record.record,
                False,
            )
        ],
    )
    ws_ls = wb.create_sheet(title="Lease_Schedule")
    l_row = apply_sheet_chrome(
        ws_ls, "LEASE MEASUREMENT & PORTFOLIO", record.record, plan, theme, max_col=10
    )
    ws_ps = wb.create_sheet(title="Payment_Schedule")
    p_row = apply_sheet_chrome(
        ws_ps, "LEASE PAYMENT RECONCILIATION", record.record, plan, theme, max_col=9
    )

    if sys_name == "lease-history.measurement_schedule":
        l_row = write_section_header(
            ws_ls, l_row, "Initial & Opening Measurement", theme, max_col=6
        )
        b27 = detail.get("balance_2027_02_01") or {}
        write_kv_block(
            ws_ls,
            l_row,
            [
                ("Initial Liability", _amt(detail.get("initial_liability", 0)), True),
                ("Initial ROU Asset", _amt(detail.get("initial_rou_asset", 0)), True),
                ("Discount Rate (%)", _amt(detail.get("discount_rate_pct", 0)), True),
                ("2027-02-01 Liability", _amt(b27.get("liability", 0)), True),
                ("2027-02-01 ROU Asset", _amt(b27.get("rou_asset", 0)), True),
            ],
            theme,
        )

        rows_27 = detail.get("rows_2027") or []
        p_row = write_section_header(
            ws_ps, p_row, "2027 Monthly Amortization Schedule", theme, max_col=9
        )
        headers = [
            "Month",
            "Opening Liability",
            "Payment",
            "Interest",
            "Principal (Formula)",
            "Closing Liability (Formula)",
            "Opening ROU",
            "ROU Amort.",
            "Closing ROU (Formula)",
        ]
        fp = p_row + 1
        p_rows: list[list[Any]] = []
        for idx, r in enumerate(rows_27):
            rn = fp + idx
            p_rows.append(
                [
                    r.get("month", ""),
                    _amt(r.get("opening_liability", 0)),
                    _amt(r.get("payment", 0)),
                    _amt(r.get("interest", 0)),
                    f"=C{rn}-D{rn}",
                    f"=B{rn}-E{rn}",
                    _amt(r.get("opening_rou", 0)),
                    _amt(r.get("rou_amortization", 0)),
                    f"=G{rn}-H{rn}",
                ]
            )
        _, fp, np = write_table(
            ws_ps,
            p_row,
            headers,
            p_rows,
            theme,
            numeric_cols=set(range(1, 9)),
            col_formats=dict.fromkeys(range(1, 9), ACCOUNTING_FMT),
            freeze_header=True,
        )
        lp = np - 1
        tot = _sum_totals_row(headers, {2, 3, 4, 7}, fp, lp)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_ps,
                np,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in {2, 3, 4, 7}),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Lease Schedule Totals (Live Formulas)",
            [
                ("2027 Total Lease Payments", f"=Payment_Schedule!C{np}", False, ACCOUNTING_FMT),
                ("2027 Total Interest Expense", f"=Payment_Schedule!D{np}", False, ACCOUNTING_FMT),
                ("2027 Total ROU Amortization", f"=Payment_Schedule!H{np}", False, ACCOUNTING_FMT),
            ],
            theme,
        )
    elif sys_name == "lease-history.payment_register":
        payments = detail.get("payments") or []
        p_row = write_section_header(
            ws_ps, p_row, "Quarterly Lease Payment Tie-Out", theme, max_col=9
        )
        headers = [
            "Month",
            "Per Schedule",
            "Invoiced",
            "Paid",
            "Sched vs Inv (Formula)",
            "Inv vs Paid (Formula)",
            "Paid On",
            "Invoice",
            "Journal",
        ]
        fp = p_row + 1
        p_rows = []
        for idx, p in enumerate(payments):
            rn = fp + idx
            p_rows.append(
                [
                    p.get("month", ""),
                    _amt(p.get("per_schedule", 0)),
                    _amt(p.get("invoiced", 0)),
                    _amt(p.get("paid", 0)),
                    f"=B{rn}-C{rn}",
                    f"=C{rn}-D{rn}",
                    p.get("paid_on", ""),
                    p.get("lessor_invoice", ""),
                    p.get("journal", ""),
                ]
            )
        _, fp, np = write_table(
            ws_ps,
            p_row,
            headers,
            p_rows,
            theme,
            numeric_cols={1, 2, 3, 4, 5},
            col_formats=dict.fromkeys({1, 2, 3, 4, 5}, ACCOUNTING_FMT),
        )
        lp = np - 1
        tot = _sum_totals_row(headers, {1, 2, 3, 4, 5}, fp, lp)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_ps,
                np,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in {1, 2, 3, 4, 5}),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        l_row = write_section_header(ws_ls, l_row, "Payment Register Summary", theme, max_col=4)
        write_kv_block(
            ws_ls,
            l_row,
            [
                ("Quarter", detail.get("quarter", ""), False),
                ("Reported Total Paid", _amt(detail.get("total_paid", 0)), True),
            ],
            theme,
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Payment Register Proof",
            [
                ("Total Paid (Formula)", f"=Payment_Schedule!D{np}", False, ACCOUNTING_FMT),
                (
                    "Schedule vs Invoiced Variance",
                    f"=Payment_Schedule!E{np}",
                    False,
                    ACCOUNTING_FMT,
                ),
            ],
            theme,
        )
    else:  # portfolio_register
        leases = detail.get("leases") or []
        l_row = write_section_header(ws_ls, l_row, "Lease Portfolio Register", theme, max_col=7)
        headers, rows, num_cols = _dict_table_rows(
            leases,
            [
                "lease_id",
                "classification",
                "state",
                "liability_2027_12_31",
                "rou_2027_12_31",
                "note",
            ],
        )
        _, fp, np = write_table(ws_ls, l_row, headers, rows, theme, numeric_cols=num_cols)
        lp = np - 1
        tot = _sum_totals_row(headers, num_cols, fp, lp)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_ls,
                np,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        p_row = write_section_header(ws_ps, p_row, "Short-Term Election", theme, max_col=4)
        write_kv_block(
            ws_ps, p_row, [("Short-Term Leases", detail.get("short_term_leases", ""), False)], theme
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Portfolio Totals (Live Formulas)",
            [
                (
                    "Active Leases in Register",
                    f"=COUNTA(Lease_Schedule!A{fp}:A{lp})",
                    False,
                    INTEGER_FMT,
                )
            ],
            theme,
        )
    autofit_sheet_columns(ws_ls)
    autofit_sheet_columns(ws_ps)


# ---------------------------------------------------------------------------
# 9. xlsx_inventory_count
# ---------------------------------------------------------------------------
def _build_inventory_count(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"INVENTORY & MASS BALANCE ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            ("Site ID", detail.get("site_id") or "", False),
            ("Status", detail.get("status", ""), False),
        ],
    )
    ws_inv = wb.create_sheet(title="Inventory_Counts")
    i_row = apply_sheet_chrome(
        ws_inv, "PHYSICAL INVENTORY & MASS BALANCE", record.record, plan, theme, max_col=10
    )

    if sys_name in {"inventory-history.count_sheet", "inventory-history.cycle_count"}:
        lines = detail.get("lines") or []
        i_row = write_section_header(ws_inv, i_row, "Itemized Count Lines", theme, max_col=10)
        has_sys = any("system_qty" in ln or "book_qty" in ln for ln in lines)
        has_cost = any("unit_standard_cost" in ln for ln in lines)
        if has_sys and has_cost:
            headers = [
                "SKU",
                "Description",
                "Bin",
                "UOM",
                "System Qty",
                "Counted Qty",
                "Variance Qty (Formula)",
                "Unit Cost",
                "Extended Counted (Formula)",
                "Variance Value (Formula)",
            ]
            fi = i_row + 1
            rows: list[list[Any]] = []
            for idx, ln in enumerate(lines):
                rn = fi + idx
                sys_q = _amt(ln.get("system_qty") if "system_qty" in ln else ln.get("book_qty", 0))
                cnt_q = _amt(ln.get("counted_qty", 0))
                uc = _amt(ln.get("unit_standard_cost", 0))
                rows.append(
                    [
                        ln.get("sku", ""),
                        ln.get("description", ""),
                        ln.get("bin", ""),
                        ln.get("uom", ""),
                        sys_q,
                        cnt_q,
                        f"=F{rn}-E{rn}",
                        uc,
                        f"=F{rn}*H{rn}",
                        f"=G{rn}*H{rn}",
                    ]
                )
            _, fi, ni = write_table(
                ws_inv,
                i_row,
                headers,
                rows,
                theme,
                numeric_cols={4, 5, 6, 7, 8, 9},
                col_formats={7: ACCOUNTING_FMT, 8: ACCOUNTING_FMT, 9: ACCOUNTING_FMT},
                freeze_header=True,
            )
            li = ni - 1
            tot = _sum_totals_row(headers, {4, 5, 6, 8, 9}, fi, li)
            for c_i, v in enumerate(tot, start=1):
                write_cell(
                    ws_inv,
                    ni,
                    c_i,
                    v,
                    theme,
                    is_numeric=((c_i - 1) in {4, 5, 6, 8, 9}),
                    font=theme.total_font,
                    fill=theme.total_fill,
                    border=theme.total_border,
                )
            _write_summary_tieout_section(
                ws_sum,
                s_row,
                "2. Count Valuation Summary (Live Formulas)",
                [
                    (
                        "SKU Lines Counted",
                        f"=COUNTA(Inventory_Counts!A{fi}:A{li})",
                        False,
                        INTEGER_FMT,
                    ),
                    ("Extended Counted Value", f"=Inventory_Counts!I{ni}", False, ACCOUNTING_FMT),
                    ("Total Variance Value", f"=Inventory_Counts!J{ni}", False, ACCOUNTING_FMT),
                ],
                theme,
            )
        else:
            headers, rows, num_cols = _dict_table_rows(
                lines, ["tag", "sku", "description", "bin", "uom", "counted_qty"]
            )
            _, fi, ni = write_table(
                ws_inv, i_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
            )
            li = ni - 1
            tot = _sum_totals_row(headers, num_cols, fi, li)
            for c_i, v in enumerate(tot, start=1):
                write_cell(
                    ws_inv,
                    ni,
                    c_i,
                    v,
                    theme,
                    is_numeric=((c_i - 1) in num_cols),
                    font=theme.total_font,
                    fill=theme.total_fill,
                    border=theme.total_border,
                )
            _write_summary_tieout_section(
                ws_sum,
                s_row,
                "2. Blind Count Totals",
                [
                    (
                        "Tags Counted",
                        f"=COUNTA(Inventory_Counts!A{fi}:A{li})" if li >= fi else 0,
                        li < fi,
                        INTEGER_FMT,
                    )
                ],
                theme,
            )

    elif sys_name == "logistics-history.terminal_mass_balance":
        by_comm = detail.get("by_commodity") or {}
        by_car = detail.get("by_car") or {}
        i_row = write_section_header(
            ws_inv, i_row, "Commodity & Railcar Mass Balance (Pounds)", theme, max_col=9
        )
        headers = [
            "Commodity",
            "Car(s)",
            "Rail In (lb)",
            "Red Wash Received (lb)",
            "In-Transit Var (Formula)",
            "Truck Out (lb)",
            "Heel (lb)",
            "Unexplained (Formula)",
            "Reported Unexplained %",
        ]
        fi = i_row + 1
        rows = []
        if by_comm:
            for comm in sorted(by_comm):
                c = by_comm[comm]
                rn = fi + len(rows)
                cars_raw = c.get("cars", "")
                cars_val = (
                    ", ".join(str(x) for x in cars_raw)
                    if isinstance(cars_raw, list)
                    else str(cars_raw)
                )
                rows.append(
                    [
                        comm,
                        cars_val,
                        _amt(c.get("rail_in_lb", 0)),
                        _amt(c.get("red_wash_received_lb", 0)),
                        f"=C{rn}-D{rn}",
                        _amt(c.get("truck_out_lb", 0)),
                        _amt(c.get("heel_lb", 0)),
                        f"=D{rn}-F{rn}-G{rn}",
                        _amt(c.get("terminal_unexplained_pct", 0)),
                    ]
                )
        elif by_car:
            for comm in sorted(by_car):
                for c in by_car[comm] or []:
                    rn = fi + len(rows)
                    rows.append(
                        [
                            comm,
                            str(c.get("car", "")),
                            _amt(c.get("rail_in_lb", 0)),
                            _amt(c.get("red_wash_received_lb", 0)),
                            f"=C{rn}-D{rn}",
                            _amt(c.get("truck_out_lb", 0)),
                            _amt(c.get("heel_lb", 0)),
                            f"=D{rn}-F{rn}-G{rn}",
                            _amt(c.get("terminal_unexplained_pct", 0)),
                        ]
                    )
        _, fi, ni = write_table(ws_inv, i_row, headers, rows, theme, numeric_cols=set(range(2, 9)))
        li = ni - 1
        tot = _sum_totals_row(headers, {2, 3, 4, 5, 6, 7}, fi, li)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_inv,
                ni,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in {2, 3, 4, 5, 6, 7}),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Terminal Mass Balance Totals",
            [
                ("Total Rail In (lb)", f"=Inventory_Counts!C{ni}", False, ACCOUNTING_FMT),
                (
                    "Total Terminal Unexplained (lb)",
                    f"=Inventory_Counts!H{ni}",
                    False,
                    ACCOUNTING_FMT,
                ),
            ],
            theme,
        )

    elif sys_name == "inventory-history.physical_inventory":
        tc = detail.get("tag_control") or {}
        vars_list = detail.get("variances") or []
        i_row = write_section_header(ws_inv, i_row, "1. Tag Control Summary", theme, max_col=6)
        fi = i_row + 1
        tc_rows = [
            ["Tags Issued", _amt(tc.get("issued", 0))],
            ["Tags Used", _amt(tc.get("used", 0))],
            ["Tags Voided", _amt(tc.get("voided", 0))],
            ["Computed Unaccounted Tags", f"=B{fi}-B{fi + 1}-B{fi + 2}"],
        ]
        _, fi, ni = write_table(
            ws_inv,
            i_row,
            ["Tag Metric", "Count"],
            tc_rows,
            theme,
            numeric_cols={1},
            col_formats={1: INTEGER_FMT},
        )
        if vars_list:
            v_start = ni + 1
            v_start = write_section_header(ws_inv, v_start, "2. Count Variances", theme, max_col=8)
            vh, vr, vn = _dict_table_rows(vars_list)
            write_table(ws_inv, v_start, vh, vr, theme, numeric_cols=vn)
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Tag Control Proof",
            [("Unaccounted Tags (Formula)", f"=Inventory_Counts!B{fi + 3}", False, INTEGER_FMT)],
            theme,
        )
    else:  # tier2_inventory
        chems = detail.get("chemicals_above_threshold") or []
        i_row = write_section_header(
            ws_inv, i_row, "Tier II Hazardous Chemicals Above Threshold", theme, max_col=4
        )
        _, fi, ni = write_table(
            ws_inv, i_row, ["Chemical Name"], [[c] for c in chems] or [["(none)"]], theme
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Chemical Inventory Count",
            [
                (
                    "Chemicals Above Threshold",
                    f"=COUNTA(Inventory_Counts!A{fi}:A{ni - 1})",
                    False,
                    INTEGER_FMT,
                )
            ],
            theme,
        )
    autofit_sheet_columns(ws_inv)


# ---------------------------------------------------------------------------
# 10. xlsx_card_expense
# ---------------------------------------------------------------------------
def _build_card_expense(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"CARD & EXPENSE MANAGEMENT ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "ID",
                detail.get("reconciliation_id")
                or detail.get("statement_id")
                or detail.get("report_id")
                or detail.get("extract_id")
                or record.record,
                False,
            )
        ],
    )
    ws_tx = wb.create_sheet(title="Transactions")
    t_row = apply_sheet_chrome(
        ws_tx, "CARD / EXPENSE LINE ITEMS", record.record, plan, theme, max_col=9
    )
    ws_rec = wb.create_sheet(title="Reconciliation")
    r_row = apply_sheet_chrome(
        ws_rec, "STATEMENT / REPORT TIE-OUT", record.record, plan, theme, max_col=4
    )

    lines = detail.get("lines") or []
    t_row = write_section_header(ws_tx, t_row, "Transaction / Expense Lines", theme, max_col=9)
    headers, rows, num_cols = _dict_table_rows(
        lines,
        [
            "txn_date",
            "date",
            "post_date",
            "line_id",
            "cardholder",
            "merchant",
            "category",
            "description",
            "business_purpose",
            "cost_center",
            "account",
            "amount",
        ],
    )
    _, ft, nt = write_table(
        ws_tx, t_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
    )
    lt = nt - 1
    tot = _sum_totals_row(headers, num_cols, ft, lt)
    for c_i, v in enumerate(tot, start=1):
        write_cell(
            ws_tx,
            nt,
            c_i,
            v,
            theme,
            is_numeric=((c_i - 1) in num_cols),
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
        )
    amt_idx = next((i for i, h in enumerate(headers) if h.lower() == "amount"), None)
    amt_ref = (
        f"=Transactions!{get_column_letter(amt_idx + 1)}{nt}"
        if amt_idx is not None and amt_idx in num_cols
        else 0.0
    )

    r_row = write_section_header(ws_rec, r_row, "Tie-Out Proof", theme, max_col=4)
    fr = r_row + 1
    if sys_name == "card-history.card_statement":
        rec_rows = [
            ["Previous Balance", _amt(detail.get("previous_balance", 0))],
            ["Payments Received", _amt(detail.get("payments_received", 0))],
            ["New Charges (Sum of Lines)", amt_ref],
            ["Credits", _amt(detail.get("credits", 0))],
            ["Computed New Balance", f"=SUM(B{fr}:B{fr + 3})"],
            ["Reported New Balance", _amt(detail.get("new_balance", 0))],
            ["Variance", f"=B{fr + 4}-B{fr + 5}"],
        ]
    elif sys_name == "te-history.expense_report":
        rec_rows = [
            ["Sum of Expense Lines", amt_ref],
            ["Reported Total Expenses", _amt(detail.get("total_expenses", 0))],
            ["Company Paid", _amt(detail.get("company_paid", 0))],
            ["Computed Reimbursement Due", f"=B{fr}-B{fr + 2}"],
            ["Reported Reimbursement Due", _amt(detail.get("reimbursement_due", 0))],
            ["Line Total Variance", f"=B{fr}-B{fr + 1}"],
        ]
    else:
        rec_rows = [
            ["Sum of Line Items", amt_ref],
            ["Reported Total", _amt(detail.get("total", 0))],
            ["Variance", f"=B{fr}-B{fr + 1}"],
            ["Tie-Out Status", f'=IF(ABS(B{fr + 2})<0.01,"RECONCILED","VARIANCE")'],
        ]
    write_table(
        ws_rec,
        r_row,
        ["Line Item", "Amount / Status"],
        rec_rows,
        theme,
        numeric_cols={1},
        col_formats={1: ACCOUNTING_FMT},
    )
    _write_summary_tieout_section(
        ws_sum,
        s_row,
        "2. Card / Expense Tie-Out (Live Formulas)",
        [
            (
                "Transaction Line Count",
                f"=COUNTA(Transactions!A{ft}:A{lt})" if lines and lt >= ft else 0,
                not lines or lt < ft,
                INTEGER_FMT,
            ),
            ("Line Amount Sum", amt_ref, not isinstance(amt_ref, str), ACCOUNTING_FMT),
            (
                "Tie-Out Variance",
                f"=Reconciliation!B{fr + 6}"
                if sys_name == "card-history.card_statement"
                else (
                    f"=Reconciliation!B{fr + 5}"
                    if sys_name == "te-history.expense_report"
                    else f"=Reconciliation!B{fr + 2}"
                ),
                False,
                ACCOUNTING_FMT,
            ),
        ],
        theme,
    )
    autofit_sheet_columns(ws_tx)
    autofit_sheet_columns(ws_rec)


# ---------------------------------------------------------------------------
# 11. xlsx_workplace_bridge
# ---------------------------------------------------------------------------
def _build_workplace_bridge(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"WORKPLACE CAPACITY & BRIDGE ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "Site / Person",
                detail.get("site_id") or detail.get("person_id") or record.record,
                False,
            )
        ],
    )
    ws_cap = wb.create_sheet(title="Capacity_Bridge")
    c_row = apply_sheet_chrome(
        ws_cap, "WORKPLACE CAPACITY BRIDGE", record.record, plan, theme, max_col=8
    )
    ws_asn = wb.create_sheet(title="Assignments")
    a_row = apply_sheet_chrome(
        ws_asn, "WORKPLACE ASSIGNMENTS & AFFILIATIONS", record.record, plan, theme, max_col=6
    )

    if sys_name == "workplace-history.headcount_capacity_bridge":
        sites = detail.get("sites") or []
        c_row = write_section_header(
            ws_cap, c_row, "Site Capacity vs Assigned Headcount", theme, max_col=8
        )
        headers = [
            "Site ID",
            "Status",
            "Counted",
            "Desk Capacity",
            "Named Assigned",
            "Unnamed Desk Use",
            "Computed Variance (Formula)",
            "Reported Variance",
        ]
        has_num_unnamed = any(
            parse_decimal_number(s.get("unnamed_site_workforce_desk_use"), allow_int_string=True)
            is not None
            for s in sites
        ) and all(
            (s.get("unnamed_site_workforce_desk_use") in (None, ""))
            or (
                parse_decimal_number(
                    s.get("unnamed_site_workforce_desk_use"), allow_int_string=True
                )
                is not None
            )
            for s in sites
        )
        site_num_cols = {3, 4, 6, 7} | ({5} if has_num_unnamed else set())
        fc = c_row + 1
        rows = []
        for idx, s in enumerate(sites):
            rn = fc + idx
            rows.append(
                [
                    s.get("site_id", ""),
                    s.get("status", ""),
                    s.get("counted_in_available_capacity", False),
                    _amt(s.get("desk_capacity", 0)),
                    _amt(s.get("named_assigned_count", 0)),
                    _amt(s.get("unnamed_site_workforce_desk_use", 0)),
                    f"=D{rn}-E{rn}-IF(ISNUMBER(F{rn}),F{rn},0)",
                    _amt(s.get("variance", 0)),
                ]
            )
        _, fc, nc = write_table(
            ws_cap,
            c_row,
            headers,
            rows,
            theme,
            numeric_cols=site_num_cols,
            col_formats=dict.fromkeys(site_num_cols, INTEGER_FMT),
        )
        lc = nc - 1
        tot = _sum_totals_row(headers, site_num_cols, fc, lc)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_cap,
                nc,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in site_num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )

        aff = detail.get("affiliation_population_by_relationship_kind") or {}
        a_row = write_section_header(
            ws_asn, a_row, "Affiliation Population by Relationship Kind", theme, max_col=4
        )
        aff_rows = [[k, _amt(v)] for k, v in sorted(aff.items())]
        _, fa, na = write_table(
            ws_asn,
            a_row,
            ["Relationship Kind", "Count"],
            aff_rows,
            theme,
            numeric_cols={1},
            col_formats={1: INTEGER_FMT},
        )
        write_cell(
            ws_asn,
            na,
            1,
            "Total Affiliations",
            theme,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
            alignment=theme.align_left,
        )
        write_cell(
            ws_asn,
            na,
            2,
            f"=SUM(B{fa}:B{na - 1})" if na - 1 >= fa else 0,
            theme,
            num_format=INTEGER_FMT,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
        )

        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Capacity Bridge Totals (Live Formulas)",
            [
                ("Total Desk Capacity (All Sites)", f"=Capacity_Bridge!D{nc}", False, INTEGER_FMT),
                ("Named Assigned Count", f"=Capacity_Bridge!E{nc}", False, INTEGER_FMT),
                ("Total Affiliation Population", f"=Assignments!B{na}", False, INTEGER_FMT),
            ],
            theme,
        )
    elif sys_name == "workplace-history.capacity_register":
        cap = detail.get("capacity") or {}
        c_row = write_section_header(ws_cap, c_row, "Site Capacity Breakdown", theme, max_col=4)
        fc = c_row + 1
        rows = [
            ["Assigned Desks", _amt(cap.get("assigned_desks", 0))],
            ["Shared Desks", _amt(cap.get("shared_desks", 0))],
            ["Computed Desk Capacity (Assigned + Shared)", f"=B{fc}+B{fc + 1}"],
            ["Reported Desk Capacity", _amt(detail.get("desk_capacity", 0))],
            ["Meeting Seats (Activity Capacity)", _amt(cap.get("meeting_seats", 0))],
            ["Touchdown Seats", _amt(cap.get("touchdown_seats", 0))],
        ]
        write_table(
            ws_cap,
            c_row,
            ["Space Category", "Seats / Desks"],
            rows,
            theme,
            numeric_cols={1},
            col_formats={1: INTEGER_FMT},
        )
        a_row = write_section_header(ws_asn, a_row, "Site Register Attributes", theme, max_col=4)
        write_kv_block(
            ws_asn,
            a_row,
            [(k, v, False) for k, v in sorted(detail.items()) if not isinstance(v, dict)],
            theme,
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Capacity Tie-Out",
            [
                ("Computed Desk Capacity", f"=Capacity_Bridge!B{fc + 2}", False, INTEGER_FMT),
                (
                    "Capacity Variance",
                    f"=Capacity_Bridge!B{fc + 2}-Capacity_Bridge!B{fc + 3}",
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )
    else:  # workplace_assignment
        a_row = write_section_header(ws_asn, a_row, "Individual Desk Assignment", theme, max_col=4)
        rows = [[k, v] for k, v in sorted(detail.items())]
        _, fa, na = write_table(ws_asn, a_row, ["Attribute", "Value"], rows, theme)
        la = na - 1
        c_row = write_section_header(ws_cap, c_row, "Assignment Completeness", theme, max_col=4)
        write_kv_block(
            ws_cap,
            c_row,
            [("Approved By", detail.get("approved_by") or "UNAPPROVED", False)],
            theme,
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Assignment Validation (Live Formulas)",
            [
                ("Attributes Recorded", f"=COUNTA(Assignments!A{fa}:A{la})", False, INTEGER_FMT),
                (
                    "Populated Attributes",
                    f'=COUNTIF(Assignments!B{fa}:B{la},"<>")',
                    False,
                    INTEGER_FMT,
                ),
            ],
            theme,
        )
    autofit_sheet_columns(ws_cap)
    autofit_sheet_columns(ws_asn)


# ---------------------------------------------------------------------------
# 12. xlsx_register_schedule
# ---------------------------------------------------------------------------
def _build_register_schedule(
    wb: Workbook, record: SourceRecord, plan: RenderPlan, brand: BrandSpec, theme: WorkbookTheme
) -> None:
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    sys_name = record.system

    ws_sum, s_row = _setup_summary_sheet(
        wb,
        f"IT ASSET & LICENSE REGISTER ({sys_name.split('.')[-1].upper()})",
        record,
        plan,
        brand,
        theme,
        exceptions,
        [
            (
                "Record ID",
                detail.get("asset_tag")
                or detail.get("reconciliation_id")
                or detail.get("entitlement_id")
                or detail.get("schedule_id")
                or detail.get("report_id")
                or record.record,
                False,
            )
        ],
    )
    ws_reg = wb.create_sheet(title="Register_Schedule")
    r_row = apply_sheet_chrome(
        ws_reg, "REGISTER / SCHEDULE DETAIL", record.record, plan, theme, max_col=8
    )

    list_key = next(
        (
            k
            for k in (
                "monthly",
                "rows",
                "lines",
                "comparison",
                "entitlements",
                "entitlements_after_amendment",
            )
            if isinstance(detail.get(k), list) and detail[k]
        ),
        None,
    )
    if list_key:
        items = detail[list_key]
        r_row = write_section_header(
            ws_reg, r_row, f"Schedule Lines ({list_key})", theme, max_col=8
        )
        headers, rows, num_cols = _dict_table_rows(items)
        _, fr, nr = write_table(
            ws_reg, r_row, headers, rows, theme, numeric_cols=num_cols, freeze_header=True
        )
        lr = nr - 1
        tot = _sum_totals_row(headers, num_cols, fr, lr)
        for c_i, v in enumerate(tot, start=1):
            write_cell(
                ws_reg,
                nr,
                c_i,
                v,
                theme,
                is_numeric=((c_i - 1) in num_cols),
                font=theme.total_font,
                fill=theme.total_fill,
                border=theme.total_border,
            )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Schedule Totals (Live Formulas)",
            [
                (
                    "Schedule Line Count",
                    f"=COUNTA(Register_Schedule!A{fr}:A{lr})",
                    False,
                    INTEGER_FMT,
                )
            ],
            theme,
        )
    elif sys_name == "itasset-history.asset_reconciliation":
        r_row = write_section_header(
            ws_reg, r_row, "IT Asset vs MDM Reconciliation", theme, max_col=4
        )
        fr = r_row + 1
        rows = [
            [
                "Register Devices Held by Users",
                _amt(detail.get("register_devices_held_by_users", 0)),
            ],
            ["Register Devices in Stock", _amt(detail.get("register_devices_in_stock", 0))],
            [
                "Register Devices at Vendor RMA",
                _amt(detail.get("register_devices_at_vendor_rma", 0)),
            ],
            ["Total Registered Devices", f"=SUM(B{fr}:B{fr + 2})"],
            ["MDM Enrolled Devices", _amt(detail.get("mdm_enrolled_devices", 0))],
            ["Held Minus Enrolled (Formula)", f"=B{fr}-B{fr + 4}"],
        ]
        write_table(
            ws_reg,
            r_row,
            ["Device Metric", "Count"],
            rows,
            theme,
            numeric_cols={1},
            col_formats={1: INTEGER_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. ITAM Reconciliation Proof",
            [
                ("Total Registered Devices", f"=Register_Schedule!B{fr + 3}", False, INTEGER_FMT),
                ("Held Minus Enrolled", f"=Register_Schedule!B{fr + 5}", False, INTEGER_FMT),
            ],
            theme,
        )
    elif sys_name == "itasset-history.opening_population":
        dc = detail.get("device_counts") or {}
        r_row = write_section_header(ws_reg, r_row, "Opening Device Counts", theme, max_col=4)
        rows = [[k, _amt(v)] for k, v in sorted(dc.items())]
        _, fr, nr = write_table(
            ws_reg,
            r_row,
            ["Device Type", "Count"],
            rows,
            theme,
            numeric_cols={1},
            col_formats={1: INTEGER_FMT},
        )
        write_cell(
            ws_reg,
            nr,
            1,
            "Total Devices",
            theme,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
            alignment=theme.align_left,
        )
        write_cell(
            ws_reg,
            nr,
            2,
            f"=SUM(B{fr}:B{nr - 1})" if nr - 1 >= fr else 0,
            theme,
            num_format=INTEGER_FMT,
            font=theme.total_font,
            fill=theme.total_fill,
            border=theme.total_border,
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Opening Population Tie-Out",
            [("Total Devices (Formula)", f"=Register_Schedule!B{nr}", False, INTEGER_FMT)],
            theme,
        )
    else:  # itasset-history.asset_register
        r_row = write_section_header(
            ws_reg, r_row, "Asset Custody & Capitalization Check", theme, max_col=5
        )
        fr = r_row + 1
        rows = [
            [
                "Acquisition Cost",
                _amt(detail.get("acquisition_cost", 0)),
                detail.get("accounting_treatment", ""),
            ],
            [
                "Capitalization Threshold",
                _amt(detail.get("capitalization_threshold_per_unit", 0)),
                detail.get("tracking_basis", ""),
            ],
            [
                "Capitalization Check",
                f'=IF(B{fr}>=B{fr + 1},"CAPITALIZE","EXPENSE_TRACKED")',
                detail.get("status", ""),
            ],
        ]
        write_table(
            ws_reg,
            r_row,
            ["Metric", "Amount / Decision", "Policy Basis"],
            rows,
            theme,
            numeric_cols={1},
            col_formats={1: ACCOUNTING_FMT},
        )
        _write_summary_tieout_section(
            ws_sum,
            s_row,
            "2. Asset Valuation Check",
            [
                ("Acquisition Cost", f"=Register_Schedule!B{fr}", False, ACCOUNTING_FMT),
                ("Capitalization Decision", f"=Register_Schedule!B{fr + 2}", False, None),
            ],
            theme,
        )
    autofit_sheet_columns(ws_reg)


_TEMPLATE_BUILDERS: dict[
    str,
    Callable[[Workbook, SourceRecord, RenderPlan, BrandSpec, WorkbookTheme], None],
] = {
    "xlsx_bank_reconciliation": _build_bank_reconciliation,
    "xlsx_trial_balance": _build_trial_balance,
    "xlsx_account_reconciliation": _build_account_reconciliation,
    "xlsx_cutoff_population": _build_cutoff_population,
    "xlsx_ar_aging": _build_ar_aging,
    "xlsx_ppe_rollforward": _build_ppe_rollforward,
    "xlsx_payroll_tieout": _build_payroll_tieout,
    "xlsx_lease_schedule": _build_lease_schedule,
    "xlsx_inventory_count": _build_inventory_count,
    "xlsx_card_expense": _build_card_expense,
    "xlsx_workplace_bridge": _build_workplace_bridge,
    "xlsx_register_schedule": _build_register_schedule,
}


def build_xlsx_workbook(
    wb: Workbook,
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: WorkbookTheme,
) -> None:
    """Dispatch workbook construction across all 12 XLSX template families."""
    builder = _TEMPLATE_BUILDERS.get(plan.template_family)
    if builder is None:
        raise ValueError(f"Unsupported XLSX template family: {plan.template_family!r}")

    builder(wb, record, plan, brand, theme)
    payload, detail = _get_payload_and_detail(record)
    exceptions = _collect_exceptions(payload, detail)
    _build_exceptions_sheet(wb, exceptions, record, plan, brand, theme)
    build_ipe_query_sheet(wb, record, plan, brand, theme)
    autofit_sheet_columns(wb["Summary"])
