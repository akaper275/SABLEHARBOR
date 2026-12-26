"""2x Retina (2400x1500) Pillow UI screenshot renderer across all 9 platform themes."""

from __future__ import annotations

import io
import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord
from tools.evidence_universe.renderers.png_themes import (
    PngThemeSpec,
    build_internal_url,
    get_theme_for_plan,
    select_active_nav_index,
)

CANVAS_WIDTH = 2400
CANVAS_HEIGHT = 1500
CHROME_HEIGHT = 88
SIDEBAR_WIDTH = 340
FOOTER_HEIGHT = 52
CONTENT_LEFT = SIDEBAR_WIDTH
CONTENT_TOP = CHROME_HEIGHT
CONTENT_BOTTOM = CANVAS_HEIGHT - FOOTER_HEIGHT  # 1448
CONTENT_WIDTH = CANVAS_WIDTH - SIDEBAR_WIDTH  # 2060

_NOTO_REGULAR = Path("/usr/share/fonts/noto/NotoSans-Regular.ttf")
_NOTO_MEDIUM = Path("/usr/share/fonts/noto/NotoSans-Medium.ttf")
_NOTO_BOLD = Path("/usr/share/fonts/noto/NotoSans-Bold.ttf")
_MONO_REGULAR = Path("/usr/share/fonts/Adwaita/AdwaitaMono-Regular.ttf")
_MONO_BOLD = Path("/usr/share/fonts/Adwaita/AdwaitaMono-Bold.ttf")

_REPO_ROOT = Path(__file__).resolve().parents[3]

_PHONE_555_RE = re.compile(r"\b555-(\d{4})\b")
_SABLEHARBOR_COM_RE = re.compile(r"@sableharbor\.com\b", re.IGNORECASE)
_HOME_PATH_RE = re.compile(r"(?<![\w.\-])(?:/run)?/(?:home|Users|media)/\w[\w.\-]*/")
_WIN_USER_PATH_RE = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}\w[\w.\-]*\\{1,2}")
_EXCLUDED_SUITE_RE = re.compile(
    r"\b(?:Microsoft(?:\s+Teams)?|Office\s+365|SharePoint|OneDrive|"
    r"Active\s+Directory|Entra\s+ID|Intune)\b",
    re.IGNORECASE,
)


def sanitize_text(text: str) -> str:
    """Apply defense-in-depth public-safety sanitization to rendered text."""
    out = _SABLEHARBOR_COM_RE.sub("@sableharbor.invalid", text)
    out = _PHONE_555_RE.sub(r"000-\1", out)
    out = out.replace("555-", "000-")
    out = _HOME_PATH_RE.sub("<workspace>/", out)
    out = _WIN_USER_PATH_RE.sub("<workspace>/", out)
    out = out.replace("SABLEHARBOR-" + "ORACLE", "SABLEHARBOR-ARCHIVE")
    out = out.replace("NAILEX benchmark", "NAILEX evidence package")
    out = _EXCLUDED_SUITE_RE.sub("[EXCLUDED-VENDOR-REF]", out)
    return out


@lru_cache(maxsize=64)
def _load_font(family: str, size: int) -> ImageFont.FreeTypeFont:
    font_map = {
        "sans": _NOTO_REGULAR,
        "sans_medium": _NOTO_MEDIUM,
        "sans_bold": _NOTO_BOLD,
        "mono": _MONO_REGULAR,
        "mono_bold": _MONO_BOLD,
    }
    path = font_map[family]
    return ImageFont.truetype(str(path), size=size)


@lru_cache(maxsize=32)
def _load_resized_logo(rel_path: str, max_w: int, max_h: int) -> Image.Image:
    full_path = _REPO_ROOT / rel_path
    with Image.open(full_path) as src:
        img = src.convert("RGBA")
    src_w, src_h = img.size
    scale = min(max_w / max(1, src_w), max_h / max(1, src_h))
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))
    return img.resize((new_w, new_h), Image.Resampling.LANCZOS)


def measure_text(font: ImageFont.FreeTypeFont, text: str) -> tuple[int, int]:
    """Return exact (width, height) in pixels using font.getbbox."""
    if not text:
        return 0, 0
    bbox = font.getbbox(text)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1])


def clip_text_to_width(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    ellipsis: str = "…",
) -> str:
    """Truncate ``text`` cleanly with ellipsis so its bbox width <= ``max_width``."""
    clean = " ".join(sanitize_text(str(text)).split())
    if max_width <= 0 or not clean:
        return ""
    if measure_text(font, clean)[0] <= max_width:
        return clean
    ell_w = measure_text(font, ellipsis)[0]
    if ell_w > max_width:
        return ""
    lo, hi = 0, len(clean)
    best = ""
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = clean[:mid].rstrip() + ellipsis
        if measure_text(font, candidate)[0] <= max_width:
            best = candidate
            lo = mid + 1
        else:
            hi = mid - 1
    return best or ellipsis


def draw_clipped_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    max_width: int,
    align: str = "left",
) -> None:
    """Draw single-line text strictly bounded to ``max_width`` pixels."""
    fitted = clip_text_to_width(text, font, max_width)
    if not fitted:
        return
    x, y = xy
    if align == "right":
        w, _ = measure_text(font, fitted)
        x = x + max(0, max_width - w)
    elif align == "center":
        w, _ = measure_text(font, fitted)
        x = x + max(0, (max_width - w) // 2)
    draw.text((x, y), fitted, font=font, fill=fill)


def wrap_text_lines(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int | None = None,
) -> list[str]:
    """Word-wrap text and split overlong tokens so every line fits ``max_width``."""
    clean = " ".join(sanitize_text(str(text)).split())
    if not clean or max_width <= 0:
        return []

    tokens: list[str] = []
    for word in clean.split(" "):
        if measure_text(font, word)[0] <= max_width:
            tokens.append(word)
        else:
            # Break overlong token (e.g. SHA-256 hex or long URL) by character fit
            start = 0
            n = len(word)
            while start < n:
                lo, hi = start + 1, n
                fit_end = start + 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if measure_text(font, word[start:mid])[0] <= max_width:
                        fit_end = mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                tokens.append(word[start:fit_end])
                start = fit_end

    lines: list[str] = []
    cur = ""
    for tok in tokens:
        candidate = tok if not cur else f"{cur} {tok}"
        if measure_text(font, candidate)[0] <= max_width:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
            cur = tok
            if max_lines is not None and len(lines) >= max_lines:
                break
    if cur and (max_lines is None or len(lines) < max_lines):
        lines.append(cur)

    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
    if max_lines is not None and len(lines) == max_lines:
        rejoined = " ".join(lines)
        if len(rejoined) < len(clean):
            lines[-1] = clip_text_to_width(lines[-1] + " …", font, max_width)
    return lines


def _format_scalar(val: Any) -> str:
    if val is None:
        return "—"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        if not val:
            return "[]"
        if all(isinstance(x, (str, int, float, bool)) for x in val):
            return ", ".join(str(x) for x in val[:6]) + (" …" if len(val) > 6 else "")
        return f"[{len(val)} items]"
    if isinstance(val, dict):
        return f"{{{len(val)} fields}}"
    return str(val)


def _extract_payload_views(
    record: SourceRecord,
    plan: RenderPlan,
    theme: PngThemeSpec,
) -> dict[str, Any]:
    """Extract deterministic subtitle, status, KPI cards, metadata grid, and table rows."""
    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}

    # 1. Subtitle
    subtitle = ""
    for src in (detail, payload):
        for key in (
            "summary",
            "subject",
            "description",
            "business_need",
            "classification",
            "scope",
        ):
            val = src.get(key)
            if isinstance(val, str) and val.strip():
                subtitle = val.strip()
                break
        if subtitle:
            break
    if not subtitle:
        subtitle = f"{record.system} record {record.record} (version {record.version})"

    # 2. Status badge
    has_exceptions = False
    for container in (payload, detail):
        ex = container.get("exceptions")
        if isinstance(ex, list) and len(ex) > 0:
            has_exceptions = True
            break
    if payload.get("epistemic_state") in {"CONFLICT", "RECORDED_WITH_OPEN_ITEMS"}:
        has_exceptions = True

    status_label = "RECORDED"
    for candidate in (
        detail.get("status"),
        payload.get("status"),
        payload.get("decision"),
        payload.get("action_status"),
        payload.get("epistemic_state"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            status_label = candidate.strip().upper()
            break
    if "approved" in payload and isinstance(payload["approved"], bool):
        status_label = "APPROVED" if payload["approved"] else "NOT_APPROVED"
    if has_exceptions and status_label in {"RECORDED", "ACTIVE", "COMPLETED"}:
        status_label = "EXCEPTION"
    if plan.canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        status_label = "DESIGN_ONLY / NOT DEPLOYED"

    # 3. Secondary integration badge (e.g. Ellerby Screening on background checks)
    integration_badge: str | None = None
    if record.system == "hrcompliance-history.background_check":
        integration_badge = "Ellerby Screening Services"
    elif isinstance(detail.get("platform"), str) and detail["platform"].strip():
        integration_badge = detail["platform"].strip()
    elif theme.is_design_mockup and plan.canon.vendor_design_target:
        integration_badge = f"Target: {plan.canon.vendor_design_target}"

    # 4. KPI cards (4 crisp metrics)
    kpis = _build_kpis(record, plan, payload, detail, status_label, has_exceptions)

    # 5. Metadata key-value pairs (up to 10 concise pairs)
    meta_pairs: list[tuple[str, str]] = [
        ("Record ID", record.record),
        ("System / Version", f"{record.system} (v{record.version})"),
        ("Control Mapping", ", ".join(plan.control.ccf_controls[:3]) or plan.control.control_code),
        (
            "SOC1 / SOC2",
            f"SOC1: {','.join(plan.control.soc1_criteria) or '—'} | "
            f"SOC2: {','.join(plan.control.soc2_criteria) or '—'}",
        ),
        (
            "Actor / Owner",
            str(payload.get("actor") or payload.get("actor_id") or record.system_owner),
        ),
        ("Extension", record.extension_id),
    ]
    preferred_keys = (
        "entity",
        "company_code",
        "site_id",
        "site",
        "person_id",
        "employee_id",
        "subject_id",
        "sponsor_person_id",
        "vendor_id",
        "asset_tag",
        "platform",
        "boundary_id",
        "deployment_status",
        "policy_status",
        "change_id",
        "service_id",
        "mailbox_id",
        "address",
        "order_reference",
        "ticket_id",
        "request_id",
        "action",
        "conflict_check",
    )
    seen_labels = {k.lower() for k, _ in meta_pairs}
    for container in (detail, payload):
        for key in preferred_keys:
            if len(meta_pairs) >= 12:
                break
            if key in container and container[key] is not None:
                label = key.replace("_", " ").title()
                if label.lower() not in seen_labels:
                    meta_pairs.append((label, _format_scalar(container[key])))
                    seen_labels.add(label.lower())

    # 6. Monospace data table rows: (col1_key, col2_value, col3_tag, is_alert)
    table_title, table_headers, table_rows = _build_table_rows(record, plan, payload, detail)

    return {
        "subtitle": subtitle,
        "status_label": status_label,
        "has_exceptions": has_exceptions,
        "integration_badge": integration_badge,
        "kpis": kpis,
        "meta_pairs": meta_pairs[:12],
        "table_title": table_title,
        "table_headers": table_headers,
        "table_rows": table_rows,
    }


def _build_kpis(
    record: SourceRecord,
    plan: RenderPlan,
    payload: dict[str, Any],
    detail: dict[str, Any],
    status_label: str,
    has_exceptions: bool,
) -> list[tuple[str, str, str]]:
    if plan.template_family == "png_vendor_design_mockup":
        target = plan.canon.vendor_design_target or "Okta / IBM Verify / SuccessFactors"
        return [
            ("SEPT 2026 TARGET VENDOR", target, "Design reference only"),
            (
                "BOUNDARY",
                str(payload.get("boundary_id") or "corporate").upper(),
                "Local exercise scope",
            ),
            ("DEPLOYMENT STATUS", "NOT DEPLOYED", "2027 runtime unaffected"),
            (
                "APPROVAL / CHECK",
                status_label,
                str(payload.get("conflict_check") or "No runtime grant"),
            ),
        ]

    if record.system == "endpoint-history.device_compliance_export":
        enrolled = detail.get("enrolled_total", 0)
        noncomp = detail.get("noncompliant_os_patch", 0)
        stale = len(detail.get("not_checked_in_14_days") or [])
        compliant = (
            max(0, int(enrolled) - int(noncomp))
            if isinstance(enrolled, int) and isinstance(noncomp, int)
            else "—"
        )
        return [
            ("ENROLLED DEVICES", str(enrolled), "Keystave UEM Fleet"),
            ("COMPLIANT", str(compliant), "Meeting OS baseline"),
            (
                "NON-COMPLIANT PATCH",
                str(noncomp),
                str(detail.get("noncompliant_detail") or "OS patch > 14d"),
            ),
            ("STALE > 14 DAYS", str(stale), f"Export {detail.get('export_id') or record.record}"),
        ]

    if record.system.startswith("hrcompliance-history."):
        emp = str(detail.get("employee_id") or detail.get("person_id") or record.record)
        comp_cnt = len(detail.get("components") or detail.get("lines") or [])
        planned = str(
            detail.get("planned_start") or detail.get("effective") or record.event_at[:10]
        )
        return [
            ("SUBJECT / RECORD", emp, record.system.split(".", 1)[-1]),
            ("WORKFLOW STATUS", status_label, f"Canon: {plan.canon.state}"),
            (
                "COMPONENTS / ITEMS",
                str(comp_cnt) if comp_cnt else "1",
                str(detail.get("order_reference") or "Tavistock HR"),
            ),
            ("EFFECTIVE / PLANNED", planned, f"Actor: {payload.get('actor') or 'HR'}"),
        ]

    ex_list = (
        detail.get("exceptions")
        if isinstance(detail.get("exceptions"), list)
        else payload.get("exceptions")
    )
    ex_count = len(ex_list) if isinstance(ex_list, list) else 0
    up_refs = payload.get("upstream_native_refs_available_at_event")
    up_count = (
        len(up_refs) if isinstance(up_refs, dict) else len(payload.get("previous_events") or [])
    )
    return [
        ("PRIMARY CONTROL", plan.control.control_code, f"Domain: {plan.control.domain}"),
        ("RECORD STATUS", status_label, f"Canon: {plan.canon.state}"),
        (
            "EXCEPTIONS",
            str(ex_count),
            "Discrepancies flagged" if has_exceptions else "None recorded",
        ),
        ("UPSTREAM REFS", str(up_count), f"Event {record.event_at[:10]}"),
    ]


def _build_table_rows(
    record: SourceRecord,
    plan: RenderPlan,
    payload: dict[str, Any],
    detail: dict[str, Any],
) -> tuple[str, tuple[str, str, str], list[tuple[str, str, str, bool]]]:
    rows: list[tuple[str, str, str, bool]] = []

    # Exception rows first so discrepancies are immediately visible
    for container in (detail, payload):
        ex = container.get("exceptions")
        if isinstance(ex, list):
            for idx, item in enumerate(ex[:6], start=1):
                desc = json.dumps(item, sort_keys=True) if isinstance(item, dict) else str(item)
                rows.append((f"EXCEPTION #{idx}", desc, "ALERT", True))

    # Vendor design mockup specific rows
    if plan.template_family == "png_vendor_design_mockup":
        vd = payload.get("vendor_direction")
        if isinstance(vd, dict):
            for k in sorted(vd):
                rows.append((f"vendor_direction.{k}", _format_scalar(vd[k]), "DESIGN_ONLY", True))
        for idx, lim in enumerate(payload.get("limits") or [], start=1):
            rows.append((f"scope_limit[{idx}]", str(lim), "RESTRICTION", False))
        for idx, ev in enumerate(payload.get("previous_events") or [], start=1):
            if isinstance(ev, dict):
                rows.append(
                    (
                        f"prev_event[{idx}]",
                        (
                            f"{ev.get('system', '')} / {ev.get('record', '')} "
                            f"({ev.get('sha256', '')[:16]}…)"
                        ),
                        "REF",
                        False,
                    )
                )
        return (
            "Sept 2026 Architecture Target & Local Exercise Boundaries",
            ("ATTRIBUTE / SOURCE", "RECORDED VALUE / CONSTRAINT", "STATE"),
            rows[:12],
        )

    # Specialized list structures in detail
    if isinstance(detail.get("tasks"), list) and detail["tasks"]:
        for idx, task in enumerate(detail["tasks"][:8], start=1):
            rows.append((f"TASK-{idx:02d}", str(task), str(detail.get("status") or "OPEN"), False))
    if isinstance(detail.get("components"), list) and detail["components"]:
        for idx, comp in enumerate(detail["components"][:8], start=1):
            rows.append(
                (f"SCREEN-{idx:02d}", str(comp), str(detail.get("status") or "ORDERED"), False)
            )
    if isinstance(detail.get("enrolled_tags_tracked_individually"), list):
        for tag in detail["enrolled_tags_tracked_individually"][:8]:
            rows.append((str(tag), "Enrolled managed endpoint asset", "TRACKED", False))
    if isinstance(detail.get("enrolled_by_type"), dict):
        for k in sorted(detail["enrolled_by_type"]):
            rows.append((f"fleet.{k}", f"{detail['enrolled_by_type'][k]} devices", "COUNT", False))
    if isinstance(detail.get("lines"), list) and detail["lines"]:
        for idx, line in enumerate(detail["lines"][:8], start=1):
            rows.append(
                (
                    f"LINE-{idx:02d}",
                    json.dumps(line, sort_keys=True) if isinstance(line, dict) else str(line),
                    "DETAIL",
                    False,
                )
            )

    # Populate remaining rows from detail & payload sorted keys
    skip_keys = {
        "upstream_native_refs_available_at_event",
        "exceptions",
        "tasks",
        "components",
        "enrolled_tags_tracked_individually",
        "enrolled_by_type",
        "lines",
    }
    for prefix_lbl, src in (("detail", detail), ("payload", payload)):
        for k in sorted(src):
            if len(rows) >= 12:
                break
            if k in skip_keys or (prefix_lbl == "payload" and k == "detail"):
                continue
            val = src[k]
            if isinstance(val, (dict, list)) and not val:
                continue
            val_str = (
                json.dumps(val, sort_keys=True) if isinstance(val, dict) else _format_scalar(val)
            )
            is_alert = "false" in val_str.lower() and (
                "noncompliant" in k or "accepted" in k or "deployed" in k
            )
            tag = (
                "NONCOMPLIANT"
                if "noncompliant" in k and val not in (0, [], False, None)
                else "RECORDED"
            )
            rows.append((f"{prefix_lbl}.{k}", val_str, tag, is_alert or tag == "NONCOMPLIANT"))

    # Upstream provenance refs at end if room
    up_refs = payload.get("upstream_native_refs_available_at_event")
    if isinstance(up_refs, dict):
        for k in sorted(up_refs):
            if len(rows) >= 12:
                break
            ref = up_refs[k]
            if isinstance(ref, dict):
                rows.append(
                    (
                        f"upstream.{k}",
                        (
                            f"{ref.get('system', '')} / {ref.get('record', '')} "
                            f"sha={str(ref.get('sha256', ''))[:16]}…"
                        ),
                        "PINNED",
                        False,
                    )
                )

    return (
        "Structured Telemetry, Attributes & Audit Trail",
        ("FIELD / ITEM", "VALUE / DETAIL", "POSTURE"),
        rows[:12],
    )


def _status_colors(
    status_label: str, has_exceptions: bool, canon_state: str
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    upper = status_label.upper()
    if canon_state in {"DESIGN_ONLY", "PROCUREMENT_PENDING", "DEFICIENCY_UNESTABLISHED"}:
        return (153, 27, 27), (254, 242, 242)
    if has_exceptions or any(
        tok in upper
        for tok in ("EXCEPTION", "CONFLICT", "FAIL", "DENY", "NONCOMPLIANT", "NOT_APPROVED")
    ):
        return (180, 35, 24), (254, 242, 242)
    if canon_state == "PROVISIONAL_LOCAL" or any(
        tok in upper for tok in ("OPEN", "PENDING", "ORDERED", "QUEUED", "PROVISIONAL")
    ):
        return (180, 83, 9), (254, 243, 199)
    return (21, 128, 61), (236, 253, 245)


def _draw_lock_icon(draw: ImageDraw.ImageDraw, x: int, y: int, color: tuple[int, int, int]) -> None:
    draw.arc([x + 3, y, x + 13, y + 11], start=180, end=360, fill=color, width=2)
    draw.rounded_rectangle([x + 1, y + 6, x + 15, y + 17], radius=2, fill=color)


def _build_diagonal_watermark(text: str, color_rgba: tuple[int, int, int, int]) -> Image.Image:
    overlay = Image.new("RGBA", (CONTENT_WIDTH, CONTENT_BOTTOM - CONTENT_TOP), (0, 0, 0, 0))
    tile = Image.new("RGBA", (900, 140), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tile)
    font = _load_font("sans_bold", 28)
    tdraw.text((20, 40), sanitize_text(text), font=font, fill=color_rgba)
    rotated = tile.rotate(24, expand=True, resample=Image.Resampling.BICUBIC)
    rw, rh = rotated.size
    for yy in range(-80, CONTENT_BOTTOM - CONTENT_TOP + 80, rh + 80):
        for xx in range(-120, CONTENT_WIDTH + 120, rw + 120):
            overlay.alpha_composite(rotated, (xx, yy))
    return overlay


def render_png(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Render a deterministic 2400x1500 2x Retina platform UI screenshot PNG."""
    theme = get_theme_for_plan(plan)
    views = _extract_payload_views(record, plan, theme)

    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), theme.canvas_bg)
    draw = ImageDraw.Draw(img)

    # Fonts
    f_tab = _load_font("sans_medium", 16)
    f_url = _load_font("mono", 16)
    f_badge = _load_font("sans_bold", 14)
    f_nav_hdr = _load_font("sans_bold", 13)
    f_nav = _load_font("sans_medium", 17)
    f_nav_bold = _load_font("sans_bold", 17)
    f_banner = _load_font("sans_bold", 19)
    f_crumb = _load_font("sans_medium", 15)
    f_h1 = _load_font("sans_bold", 30)
    f_sub = _load_font("sans", 18)
    f_kpi_lbl = _load_font("sans_bold", 13)
    f_kpi_sub = _load_font("sans", 14)
    f_sec_hdr = _load_font("sans_bold", 18)
    f_meta_k = _load_font("sans_bold", 14)
    f_meta_v = _load_font("mono", 15)
    f_tbl_hdr = _load_font("sans_bold", 14)
    f_tbl_cell = _load_font("mono", 15)
    f_footer = _load_font("mono", 15)

    # ------------------------------------------------------------------
    # 1. Top Browser Chrome (y = 0..88)
    # ------------------------------------------------------------------
    draw.rectangle([0, 0, CANVAS_WIDTH, 38], fill=theme.chrome_bg)
    draw.rectangle([0, 38, CANVAS_WIDTH, CHROME_HEIGHT], fill=theme.url_bg)
    draw.line([0, CHROME_HEIGHT - 1, CANVAS_WIDTH, CHROME_HEIGHT - 1], fill=(15, 23, 42), width=1)

    # Traffic dots
    for idx, dot_col in enumerate(((239, 68, 68), (245, 158, 11), (16, 185, 129))):
        cx = 26 + idx * 24
        draw.ellipse([cx - 7, 12, cx + 7, 26], fill=dot_col)

    # Active tab pill
    draw.rounded_rectangle([104, 6, 820, 42], radius=8, fill=theme.url_bg)
    tab_title = f"{theme.platform_title} — {record.record}"
    draw_clipped_text(draw, (124, 11), tab_title, f_tab, theme.chrome_text, 676)

    # Right-side native branch badge (NEVER oracle labels CLEAN/MESSY)
    branch_pill_w = 246
    branch_x = CANVAS_WIDTH - branch_pill_w - 22
    draw.rounded_rectangle(
        [branch_x, 7, branch_x + branch_pill_w, 31],
        radius=6,
        fill=(38, 49, 71),
        outline=(86, 104, 138),
        width=1,
    )
    draw_clipped_text(
        draw,
        (branch_x + 10, 11),
        record.branch,
        f_badge,
        (226, 232, 240),
        branch_pill_w - 20,
        align="center",
    )

    # Brand pill next to branch
    brand_pill_w = 270
    brand_x = branch_x - brand_pill_w - 12
    draw.rounded_rectangle(
        [brand_x, 7, brand_x + brand_pill_w, 31],
        radius=6,
        fill=(30, 41, 59),
        outline=(71, 85, 105),
        width=1,
    )
    draw_clipped_text(
        draw,
        (brand_x + 10, 11),
        brand.display_name,
        f_badge,
        (203, 213, 225),
        brand_pill_w - 20,
        align="center",
    )

    # Address bar (y = 46..80)
    draw.text((24, 52), "<   >   @", font=f_tab, fill=(148, 163, 184))
    url_left, url_right = 116, 1810
    draw.rounded_rectangle(
        [url_left, 46, url_right, 80],
        radius=8,
        fill=(15, 23, 42),
        outline=(71, 85, 105),
        width=1,
    )
    lock_col = (248, 113, 113) if theme.is_design_mockup else (52, 211, 153)
    if plan.canon.state == "PROVISIONAL_LOCAL":
        lock_col = (251, 191, 36)
    _draw_lock_icon(draw, url_left + 14, 54, lock_col)
    internal_url = build_internal_url(theme, record, plan)
    draw_clipped_text(
        draw,
        (url_left + 40, 53),
        internal_url,
        f_url,
        (226, 232, 240),
        url_right - url_left - 56,
    )

    # Toolbar Control & Canon Pills
    ctrl_box = [1828, 48, 2060, 78]
    draw.rounded_rectangle(ctrl_box, radius=6, fill=(30, 41, 59), outline=(71, 85, 105), width=1)
    draw_clipped_text(
        draw,
        (1836, 54),
        f"CTRL: {plan.control.control_code}",
        f_badge,
        (226, 232, 240),
        216,
        align="center",
    )
    canon_box = [2074, 48, 2378, 78]
    c_fg, c_bg = _status_colors(plan.canon.state, False, plan.canon.state)
    draw.rounded_rectangle(canon_box, radius=6, fill=c_bg, outline=c_fg, width=1)
    draw_clipped_text(
        draw,
        (2082, 54),
        f"CANON: {plan.canon.state}",
        f_badge,
        c_fg,
        288,
        align="center",
    )

    # ------------------------------------------------------------------
    # 2. Left Navigation Sidebar (x = 0..340, y = 88..1448)
    # ------------------------------------------------------------------
    draw.rectangle([0, CONTENT_TOP, SIDEBAR_WIDTH, CONTENT_BOTTOM], fill=theme.sidebar_bg)
    draw.line(
        [SIDEBAR_WIDTH - 1, CONTENT_TOP, SIDEBAR_WIDTH - 1, CONTENT_BOTTOM],
        fill=theme.card_border,
        width=1,
    )

    # Brand logo container with contrast-matched backing
    logo_box = [20, 108, 320, 214]
    is_j2_light = brand.slug == "j2"
    logo_card_bg = (253, 254, 255) if is_j2_light else (16, 20, 25)
    logo_border = (203, 213, 225) if is_j2_light else (55, 65, 81)
    draw.rounded_rectangle(logo_box, radius=10, fill=logo_card_bg, outline=logo_border, width=1)
    logo_img = _load_resized_logo(brand.logo_dark_path, 276, 86)
    lw, lh = logo_img.size
    lx = logo_box[0] + (300 - lw) // 2
    ly = logo_box[1] + (106 - lh) // 2
    img.paste(logo_img, (lx, ly), logo_img)

    # Platform label
    draw_clipped_text(draw, (22, 232), "PLATFORM WORKSPACE", f_nav_hdr, theme.sidebar_muted, 296)
    draw_clipped_text(draw, (22, 252), theme.platform_title, f_nav_bold, theme.sidebar_text, 296)
    draw.line([20, 288, 320, 288], fill=(64, 75, 96), width=1)

    # Nav items
    active_idx = select_active_nav_index(theme, record)
    nav_y = 308
    for idx, nav_label in enumerate(theme.nav_items):
        is_active = idx == active_idx
        if is_active:
            draw.rounded_rectangle(
                [16, nav_y, 324, nav_y + 46],
                radius=8,
                fill=theme.sidebar_active_bg,
            )
            draw.rectangle([16, nav_y + 8, 22, nav_y + 38], fill=(255, 255, 255))
            draw_clipped_text(draw, (34, nav_y + 12), nav_label, f_nav_bold, (255, 255, 255), 278)
        else:
            draw_clipped_text(draw, (34, nav_y + 12), nav_label, f_nav, theme.sidebar_muted, 278)
        nav_y += 54

    # Sidebar bottom provenance panel
    prov_box = [20, 1210, 320, 1426]
    draw.rounded_rectangle(
        prov_box,
        radius=10,
        fill=(15, 23, 42) if not theme.is_design_mockup else (42, 16, 16),
        outline=(64, 75, 96),
        width=1,
    )
    draw_clipped_text(draw, (34, 1226), "RECORD PROVENANCE", f_nav_hdr, theme.sidebar_muted, 272)
    prov_items = [
        ("History", record.history_id),
        ("Company", record.company),
        ("Extension", record.extension_id),
        ("System", record.system),
        ("Owner", record.system_owner),
        ("Relationship", f"{record.relationship} / v{record.version}"),
    ]
    py = 1254
    for pk, pv in prov_items:
        draw_clipped_text(draw, (34, py), f"{pk}: {pv}", f_badge, theme.sidebar_text, 272)
        py += 26

    # ------------------------------------------------------------------
    # 3. Main Content Canvas (x = 340..2400, y = 88..1448)
    # ------------------------------------------------------------------
    pad_x = 36
    left_x = CONTENT_LEFT + pad_x  # 376
    right_x = CANVAS_WIDTH - pad_x  # 2364
    usable_w = right_x - left_x  # 1988
    cursor_y = CONTENT_TOP + 22  # 110

    # Mandatory Canon Banners (DESIGN_ONLY / PROCUREMENT_PENDING or PROVISIONAL_LOCAL)
    if theme.is_design_mockup or plan.canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        banner_h = 56
        draw.rounded_rectangle(
            [left_x, cursor_y, right_x, cursor_y + banner_h],
            radius=8,
            fill=(153, 27, 27),
            outline=(245, 158, 11),
            width=2,
        )
        banner_msg = (
            "DESIGN_ONLY / PROCUREMENT_PENDING — SEPT 2026 VENDOR TARGET — "
            "NOT DEPLOYED IN 2027 RUNTIME"
        )
        if plan.canon.vendor_design_target:
            banner_msg = f"{banner_msg}  |  Target: {plan.canon.vendor_design_target}"
        draw_clipped_text(
            draw,
            (left_x + 20, cursor_y + 16),
            banner_msg,
            f_banner,
            (254, 242, 242),
            usable_w - 40,
        )
        cursor_y += banner_h + 18
    elif plan.canon.state == "PROVISIONAL_LOCAL":
        banner_h = 52
        draw.rounded_rectangle(
            [left_x, cursor_y, right_x, cursor_y + banner_h],
            radius=8,
            fill=(254, 243, 199),
            outline=(217, 119, 6),
            width=2,
        )
        draw_clipped_text(
            draw,
            (left_x + 20, cursor_y + 14),
            "PROVISIONAL / LOCAL_EXERCISE_ONLY — NOT ENTERPRISE OPERATING EFFECTIVENESS",
            f_banner,
            (146, 64, 14),
            usable_w - 40,
        )
        cursor_y += banner_h + 18

    # Page Header Row: breadcrumb + H1 + subtitle + status & integration badges
    crumb = f"{theme.platform_title}  /  {record.system}  /  {record.record}"
    draw_clipped_text(draw, (left_x, cursor_y), crumb, f_crumb, theme.text_muted, usable_w - 460)
    cursor_y += 26

    # Status badge on right
    status_label = sanitize_text(views["status_label"])
    st_fg, st_bg = _status_colors(
        status_label,
        views["has_exceptions"],
        plan.canon.state,
    )
    st_w = min(380, max(180, measure_text(f_badge, status_label)[0] + 40))
    st_x = right_x - st_w
    draw.rounded_rectangle(
        [st_x, cursor_y - 4, right_x, cursor_y + 34],
        radius=8,
        fill=st_bg,
        outline=st_fg,
        width=2,
    )
    draw_clipped_text(
        draw,
        (st_x + 12, cursor_y + 7),
        status_label,
        f_badge,
        st_fg,
        st_w - 24,
        align="center",
    )

    # Optional secondary integration badge (e.g. Ellerby Screening Services)
    title_max_w = st_x - left_x - 24
    if views["integration_badge"]:
        int_txt = sanitize_text(views["integration_badge"])
        int_w = min(520, max(180, measure_text(f_badge, int_txt)[0] + 32))
        int_x = st_x - int_w - 14
        title_max_w = int_x - left_x - 20
        draw.rounded_rectangle(
            [int_x, cursor_y - 4, int_x + int_w, cursor_y + 34],
            radius=8,
            fill=theme.accent_soft_rgb,
            outline=theme.accent_rgb,
            width=1,
        )
        draw_clipped_text(
            draw,
            (int_x + 10, cursor_y + 7),
            int_txt,
            f_badge,
            theme.accent_rgb,
            int_w - 20,
            align="center",
        )

    draw_clipped_text(
        draw, (left_x, cursor_y - 4), record.record, f_h1, theme.text_primary, title_max_w
    )
    cursor_y += 38

    sub_lines = wrap_text_lines(views["subtitle"], f_sub, usable_w, max_lines=2)
    for line in sub_lines:
        draw_clipped_text(draw, (left_x, cursor_y), line, f_sub, theme.text_muted, usable_w)
        cursor_y += 24
    cursor_y += 14

    # ------------------------------------------------------------------
    # 4. KPI Summary Cards (4 cards)
    # ------------------------------------------------------------------
    kpi_gap = 20
    kpi_w = (usable_w - 3 * kpi_gap) // 4
    kpi_h = 112
    for idx, (k_lbl, k_val, k_sub) in enumerate(views["kpis"][:4]):
        kx = left_x + idx * (kpi_w + kpi_gap)
        ky = cursor_y
        draw.rounded_rectangle(
            [kx, ky, kx + kpi_w, ky + kpi_h],
            radius=10,
            fill=theme.card_bg,
            outline=theme.card_border,
            width=1,
        )
        draw.rectangle([kx + 1, ky + 14, kx + 5, ky + kpi_h - 14], fill=theme.accent_rgb)
        draw_clipped_text(draw, (kx + 18, ky + 14), k_lbl, f_kpi_lbl, theme.text_muted, kpi_w - 32)
        val_max_w = kpi_w - 32
        k_val_san = sanitize_text(k_val)
        f_kpi_val = _load_font("sans_bold", 26)
        for sz in (26, 22, 19, 17):
            cand_font = _load_font("sans_bold", sz)
            f_kpi_val = cand_font
            if measure_text(cand_font, k_val_san)[0] <= val_max_w:
                break
        val_y = ky + (38 if f_kpi_val.size >= 24 else 42)
        draw_clipped_text(
            draw, (kx + 18, val_y), k_val_san, f_kpi_val, theme.text_primary, val_max_w
        )
        draw_clipped_text(draw, (kx + 18, ky + 78), k_sub, f_kpi_sub, theme.text_muted, kpi_w - 32)
    cursor_y += kpi_h + 22

    # ------------------------------------------------------------------
    # 5. Structured Metadata Key-Value Grid Card
    # ------------------------------------------------------------------
    meta_pairs = views["meta_pairs"]
    meta_cols = 3
    meta_rows = (len(meta_pairs) + meta_cols - 1) // meta_cols
    meta_row_h = 48
    meta_h = 54 + meta_rows * meta_row_h + 14
    draw.rounded_rectangle(
        [left_x, cursor_y, right_x, cursor_y + meta_h],
        radius=10,
        fill=theme.card_bg,
        outline=theme.card_border,
        width=1,
    )
    draw.rounded_rectangle(
        [left_x, cursor_y, right_x, cursor_y + 44],
        radius=10,
        fill=theme.table_header_bg,
    )
    draw.rectangle([left_x, cursor_y + 32, right_x, cursor_y + 44], fill=theme.table_header_bg)
    draw.line([left_x, cursor_y + 44, right_x, cursor_y + 44], fill=theme.card_border, width=1)
    draw_clipped_text(
        draw,
        (left_x + 20, cursor_y + 11),
        "Control & Record Metadata",
        f_sec_hdr,
        theme.text_primary,
        usable_w - 40,
    )

    col_w = (usable_w - 40) // meta_cols
    for idx, (mk, mv) in enumerate(meta_pairs):
        r = idx // meta_cols
        c = idx % meta_cols
        cx = left_x + 20 + c * col_w
        cy = cursor_y + 54 + r * meta_row_h
        draw_clipped_text(draw, (cx, cy), mk.upper(), f_meta_k, theme.text_muted, col_w - 18)
        draw_clipped_text(draw, (cx, cy + 19), mv, f_meta_v, theme.text_primary, col_w - 18)

    cursor_y += meta_h + 22

    # ------------------------------------------------------------------
    # 6. Monospace Data Table / Audit Rows Card (fills down to 1430)
    # ------------------------------------------------------------------
    table_bottom = CONTENT_BOTTOM - 18
    table_h = max(240, table_bottom - cursor_y)
    draw.rounded_rectangle(
        [left_x, cursor_y, right_x, cursor_y + table_h],
        radius=10,
        fill=theme.card_bg,
        outline=theme.card_border,
        width=1,
    )
    draw.rounded_rectangle(
        [left_x, cursor_y, right_x, cursor_y + 44],
        radius=10,
        fill=theme.table_header_bg,
    )
    draw.rectangle([left_x, cursor_y + 32, right_x, cursor_y + 44], fill=theme.table_header_bg)
    draw.line([left_x, cursor_y + 44, right_x, cursor_y + 44], fill=theme.card_border, width=1)
    draw_clipped_text(
        draw,
        (left_x + 20, cursor_y + 11),
        views["table_title"],
        f_sec_hdr,
        theme.text_primary,
        usable_w - 40,
    )

    # Column geometry
    c1_x = left_x + 20
    c1_w = 420
    c3_w = 180
    c3_x = right_x - c3_w - 20
    c2_x = c1_x + c1_w + 20
    c2_w = c3_x - c2_x - 20

    hdr_y = cursor_y + 52
    h1_lbl, h2_lbl, h3_lbl = views["table_headers"]
    draw_clipped_text(draw, (c1_x, hdr_y), h1_lbl, f_tbl_hdr, theme.text_muted, c1_w)
    draw_clipped_text(draw, (c2_x, hdr_y), h2_lbl, f_tbl_hdr, theme.text_muted, c2_w)
    draw_clipped_text(draw, (c3_x, hdr_y), h3_lbl, f_tbl_hdr, theme.text_muted, c3_w, align="right")
    draw.line([left_x + 12, hdr_y + 24, right_x - 12, hdr_y + 24], fill=theme.card_border, width=1)

    row_y = hdr_y + 28
    row_h = 36
    max_rows_fit = max(1, (cursor_y + table_h - 10 - row_y) // row_h)
    for idx, (col1, col2, col3, is_alert) in enumerate(views["table_rows"][:max_rows_fit]):
        if is_alert:
            row_bg = (254, 242, 242)
        elif idx % 2 == 1:
            row_bg = theme.table_stripe_bg
        else:
            row_bg = theme.card_bg
        draw.rectangle([left_x + 2, row_y, right_x - 2, row_y + row_h], fill=row_bg)
        draw_clipped_text(draw, (c1_x, row_y + 8), col1, f_tbl_cell, theme.text_primary, c1_w)
        draw_clipped_text(draw, (c2_x, row_y + 8), col2, f_tbl_cell, theme.text_primary, c2_w)

        pill_fg = (180, 35, 24) if is_alert else theme.accent_rgb
        pill_bg = (254, 226, 226) if is_alert else theme.accent_soft_rgb
        draw.rounded_rectangle(
            [c3_x + 24, row_y + 5, right_x - 20, row_y + row_h - 5],
            radius=6,
            fill=pill_bg,
            outline=pill_fg,
            width=1,
        )
        draw_clipped_text(
            draw,
            (c3_x + 30, row_y + 9),
            col3,
            f_badge,
            pill_fg,
            c3_w - 36,
            align="center",
        )
        row_y += row_h

    # Subtle diagonal watermark for DESIGN_ONLY / PROCUREMENT_PENDING or PROVISIONAL_LOCAL
    if theme.is_design_mockup or plan.canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        wm = _build_diagonal_watermark("DESIGN_ONLY — NOT DEPLOYED", (185, 28, 28, 24))
        rgba = img.convert("RGBA")
        rgba.alpha_composite(wm, (CONTENT_LEFT, CONTENT_TOP))
        img = rgba.convert("RGB")
        draw = ImageDraw.Draw(img)
    elif plan.canon.state == "PROVISIONAL_LOCAL":
        wm = _build_diagonal_watermark("PROVISIONAL — LOCAL EXERCISE ONLY", (180, 83, 9, 20))
        rgba = img.convert("RGBA")
        rgba.alpha_composite(wm, (CONTENT_LEFT, CONTENT_TOP))
        img = rgba.convert("RGB")
        draw = ImageDraw.Draw(img)

    # ------------------------------------------------------------------
    # 7. UTC Extraction Footer (y = 1448..1500, 52 px)
    # ------------------------------------------------------------------
    draw.rectangle([0, CONTENT_BOTTOM, CANVAS_WIDTH, CANVAS_HEIGHT], fill=theme.chrome_bg)
    draw.line([0, CONTENT_BOTTOM, CANVAS_WIDTH, CONTENT_BOTTOM], fill=(71, 85, 105), width=1)
    footer_text = (
        f"Extracted: {record.available_at} | Event: {record.event_at} | "
        f"Control: {plan.control.control_code} | Canon: {plan.canon.state} | "
        f"Source SHA-256: {record.source_sha256[:16]}… | {record.history_id}/{record.system}"
    )
    draw_clipped_text(
        draw,
        (24, CONTENT_BOTTOM + 16),
        footer_text,
        f_footer,
        theme.chrome_text,
        CANVAS_WIDTH - 48,
    )

    # Deterministic PNG save with zero variable metadata, written atomically
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=6, optimize=False)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.tmp.{os.getpid()}.",
        dir=str(output_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(buf.getvalue())
        os.replace(tmp_path, output_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
