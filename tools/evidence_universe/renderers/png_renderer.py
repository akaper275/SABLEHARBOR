"""2x Retina (2400x1500) PNG renderer: Nano Banana physical templates + distinct vendor consoles."""

from __future__ import annotations

import io
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from tools.evidence_universe._common import (
    REPO_ROOT,
    TEMPLATES_DIR,
    atomic_write_bytes,
    resolve_font_paths,
    sanitize_text,
)
from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord
from tools.evidence_universe.renderers.png_themes import (
    PngThemeSpec,
    build_internal_url,
    get_theme_for_plan,
    select_active_nav_index,
)

CANVAS_WIDTH = 2400
CANVAS_HEIGHT = 1500
CHROME_HEIGHT = 86
SIDEBAR_WIDTH = 320
FOOTER_HEIGHT = 50
CONTENT_LEFT = SIDEBAR_WIDTH
CONTENT_TOP = CHROME_HEIGHT
CONTENT_BOTTOM = CANVAS_HEIGHT - FOOTER_HEIGHT  # 1450
CONTENT_WIDTH = CANVAS_WIDTH - SIDEBAR_WIDTH  # 2080

# Internal synthetic test-harness metadata keys that must not appear in enterprise UI screenshots.
_INTERNAL_NOISE_KEYS = frozenset(
    {
        "actual_personal_data",
        "actual_phi",
        "actual_real_world_operation",
        "company",
        "data_kind",
        "fictional_company_history",
        "network_packets",
        "real_site_action",
        "real_world_operation",
        "schema",
        "synthetic_world",
    }
)

# Physical / diegetic systems routed onto photorealistic blank templates under assets/templates/.
_PHYSICAL_TEMPLATE_MAP: dict[str, tuple[str, str]] = {
    "security-history.badge_credential": ("physical_badge_blank.png", "badge"),
    "security-history.badge_request": ("physical_badge_blank.png", "badge"),
    "security-history.badge_reissue_batch": ("physical_badge_blank.png", "badge"),
    "physicalsite.badge_lifecycle": ("physical_badge_blank.png", "badge"),
    "security-history.visitor_registration": ("visitor_pass_blank.png", "visitor"),
    "physicalsite.visitor_access": ("visitor_pass_blank.png", "visitor"),
    "physicalsite.site_zoning": ("cage_placard_blank.png", "placard"),
    "physicalsite.site_authority": ("cage_placard_blank.png", "placard"),
    "physicalsite.site_reconciliation": ("cage_placard_blank.png", "placard"),
    "physicalsite.environment_monitor": ("cage_placard_blank.png", "placard"),
    "physicalsite.environment_response": ("cage_placard_blank.png", "placard"),
    "facilities-history.work_ticket": ("work_ticket_clipboard_blank.png", "clipboard"),
    "facilities-history.workplace_move_request": ("work_ticket_clipboard_blank.png", "clipboard"),
    "security-history.deactivation_ticket": ("work_ticket_clipboard_blank.png", "clipboard"),
    "security-history.deactivation_confirmation": ("work_ticket_clipboard_blank.png", "clipboard"),
    "security-history.access_removal_notice": ("work_ticket_clipboard_blank.png", "clipboard"),
    "security-history.after_hours_exception": ("work_ticket_clipboard_blank.png", "clipboard"),
    "logistics-history.scale_ticket": ("scale_ticket_blank.png", "scale"),
}


@lru_cache(maxsize=64)
def _load_font(family: str, size: int) -> ImageFont.FreeTypeFont:
    font_paths = resolve_font_paths()
    return ImageFont.truetype(str(font_paths[family]), size=size)


@lru_cache(maxsize=32)
def _load_resized_logo(rel_path: str, max_w: int, max_h: int) -> Image.Image:
    full_path = REPO_ROOT / rel_path
    with Image.open(full_path) as src:
        img = src.convert("RGBA")
    src_w, src_h = img.size
    scale = min(max_w / max(1, src_w), max_h / max(1, src_h))
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))
    return img.resize((new_w, new_h), Image.Resampling.LANCZOS)


@lru_cache(maxsize=8)
def _load_template_base(filename: str) -> Image.Image:
    path = TEMPLATES_DIR / filename
    with Image.open(path) as src:
        img = src.convert("RGB")
    if img.size != (CANVAS_WIDTH, CANVAS_HEIGHT):
        img = img.resize((CANVAS_WIDTH, CANVAS_HEIGHT), Image.Resampling.LANCZOS)
    return img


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
    if measure_text(font, ellipsis)[0] > max_width:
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
            start, n = 0, len(word)
            while start < n:
                lo, hi, fit_end = start + 1, n, start + 1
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
        if len(" ".join(lines)) < len(clean):
            lines[-1] = clip_text_to_width(lines[-1] + " …", font, max_width)
    return lines


def _human_label(raw_key: str) -> str:
    cleaned = raw_key.removeprefix("detail.").removeprefix("payload.").replace("_", " ").strip()
    abbrevs = {
        "id": "ID",
        "url": "URL",
        "ip": "IP",
        "os": "OS",
        "hr": "HR",
        "it": "IT",
        "acs": "ACS",
        "dr": "DR",
        "sla": "SLA",
        "crm": "CRM",
        "mdm": "MDM",
        "fcra": "FCRA",
        "mfa": "MFA",
        "sso": "SSO",
    }
    words = [abbrevs.get(w.lower(), w.capitalize()) for w in cleaned.split()]
    return " ".join(words) or raw_key


def _format_scalar(val: Any) -> str:
    if val is None:
        return "—"
    if isinstance(val, bool):
        return "Yes" if val else "No"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        if not val:
            return "None"
        if all(isinstance(x, (str, int, float, bool)) for x in val):
            return ", ".join(str(x) for x in val[:6]) + (" …" if len(val) > 6 else "")
        return f"{len(val)} items"
    if isinstance(val, dict):
        return ", ".join(f"{k}: {v}" for k, v in list(sorted(val.items()))[:4])
    return str(val)


def _normalize_status_label(raw: str, canon_state: str, has_exceptions: bool) -> str:
    upper = raw.strip().upper()
    if canon_state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        return "DESIGN ONLY — NOT DEPLOYED"
    if canon_state == "DEFICIENCY_UNESTABLISHED":
        return "DEFICIENCY — NOT ESTABLISHED"
    if "SIMULATED_FUTURE" in upper or "NOT_ACTUAL_OPERATION" in upper:
        return "PLANNED REVIEW (LOCAL)"
    if has_exceptions and upper in {"RECORDED", "ACTIVE", "COMPLETED"}:
        return "EXCEPTION FLAGGED"
    return upper.replace("_", " ")


def _extract_payload_views(
    record: SourceRecord,
    plan: RenderPlan,
    theme: PngThemeSpec,
) -> dict[str, Any]:
    """Extract clean human-readable fields, KPIs, metadata, and table rows without harness noise."""
    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}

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
        sys_title = record.system.split(".", 1)[-1].replace("_", " ").title()
        subtitle = f"{sys_title} · Version {record.version}"

    has_exceptions = payload.get("epistemic_state") in {"CONFLICT", "RECORDED_WITH_OPEN_ITEMS"}
    for container in (payload, detail):
        ex = container.get("exceptions")
        if isinstance(ex, list) and ex:
            has_exceptions = True
            break

    raw_status = "RECORDED"
    for candidate in (
        detail.get("status"),
        payload.get("status"),
        payload.get("decision"),
        payload.get("action_status"),
        payload.get("epistemic_state"),
    ):
        if isinstance(candidate, str) and candidate.strip():
            raw_status = candidate
            break
    if "approved" in payload and isinstance(payload["approved"], bool):
        raw_status = "APPROVED" if payload["approved"] else "NOT APPROVED"
    status_label = _normalize_status_label(raw_status, plan.canon.state, has_exceptions)

    integration_badge: str | None = None
    if record.system == "hrcompliance-history.background_check":
        integration_badge = "Ellerby Screening Services"
    elif isinstance(detail.get("platform"), str) and detail["platform"].strip():
        integration_badge = detail["platform"].strip()
    elif theme.is_design_mockup and plan.canon.vendor_design_target:
        integration_badge = f"Target: {plan.canon.vendor_design_target}"

    kpis = _build_kpis(record, plan, payload, detail, status_label, has_exceptions)

    meta_pairs: list[tuple[str, str]] = [
        ("Record ID", record.record),
        ("System", f"{record.system} (v{record.version})"),
        ("Control", ", ".join(plan.control.ccf_controls[:3]) or plan.control.control_code),
        (
            "Owner / Actor",
            str(payload.get("actor") or payload.get("actor_id") or record.system_owner),
        ),
    ]
    preferred_keys = (
        "display_name",
        "holder_id",
        "holder_title",
        "holder_kind",
        "employer_entity",
        "badge_number",
        "credential_type",
        "valid_until",
        "zones",
        "site",
        "site_id",
        "zone",
        "entry_rule",
        "entity",
        "company_code",
        "employee_id",
        "person_id",
        "subject_id",
        "sponsor_person_id",
        "vendor_id",
        "customer_id",
        "contract_id",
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
        "category",
        "priority",
        "channel",
        "assigned_to",
        "due_date",
        "action",
        "conflict_check",
    )
    seen_labels = {k.lower() for k, _ in meta_pairs}
    for container in (detail, payload):
        for key in preferred_keys:
            if len(meta_pairs) >= 12:
                break
            if key in container and container[key] is not None and str(container[key]).strip():
                label = _human_label(key)
                if label.lower() not in seen_labels:
                    meta_pairs.append((label, _format_scalar(container[key])))
                    seen_labels.add(label.lower())

    table_title, table_headers, table_rows = _build_table_rows(record, plan, payload, detail)

    return {
        "payload": payload,
        "detail": detail,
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
            ("SEPT 2026 TARGET", target, "Design reference only"),
            (
                "BOUNDARY",
                str(payload.get("boundary_id") or "corporate").upper(),
                "Local exercise scope",
            ),
            ("DEPLOYMENT", "NOT DEPLOYED", "2027 runtime unaffected"),
            (
                "REVIEW CHECK",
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
            ("ENROLLED FLEET", str(enrolled), "Keystave UEM managed"),
            ("COMPLIANT", str(compliant), "Meeting OS patch policy"),
            (
                "OUT OF PATCH",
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
            ("SUBJECT", emp, record.system.split(".", 1)[-1].replace("_", " ").title()),
            ("CASE STATUS", status_label, f"Control {plan.control.control_code}"),
            (
                "CHECKLIST ITEMS",
                str(comp_cnt) if comp_cnt else "1",
                str(detail.get("order_reference") or "Tavistock HR"),
            ),
            ("EFFECTIVE DATE", planned, f"Owner: {payload.get('actor') or 'HR'}"),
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
        ("STATUS", status_label, f"Recorded {record.event_at[:10]}"),
        ("EXCEPTIONS", str(ex_count), "Action required" if has_exceptions else "Clean record"),
        ("LINKED REFS", str(up_count), f"Version {record.version}"),
    ]


def _build_table_rows(
    record: SourceRecord,
    plan: RenderPlan,
    payload: dict[str, Any],
    detail: dict[str, Any],
) -> tuple[str, tuple[str, str, str], list[tuple[str, str, str, bool]]]:
    rows: list[tuple[str, str, str, bool]] = []
    for container in (detail, payload):
        ex = container.get("exceptions")
        if isinstance(ex, list):
            for idx, item in enumerate(ex[:6], start=1):
                desc = json.dumps(item, sort_keys=True) if isinstance(item, dict) else str(item)
                rows.append((f"Exception #{idx}", desc, "ALERT", True))

    if plan.template_family == "png_vendor_design_mockup":
        vd = payload.get("vendor_direction")
        if isinstance(vd, dict):
            for k in sorted(vd):
                rows.append((_human_label(k), _format_scalar(vd[k]), "DESIGN ONLY", True))
        for idx, lim in enumerate(payload.get("limits") or [], start=1):
            rows.append((f"Scope Boundary {idx}", str(lim), "LIMIT", False))
        for idx, ev in enumerate(payload.get("previous_events") or [], start=1):
            if isinstance(ev, dict):
                rows.append(
                    (
                        f"Prior Reference {idx}",
                        (
                            f"{ev.get('system', '')} / {ev.get('record', '')} "
                            f"({str(ev.get('sha256', ''))[:12]}…)"
                        ),
                        "PINNED",
                        False,
                    )
                )
        return (
            "Architecture Target & Scope Boundaries",
            ("SPECIFICATION ITEM", "RECORDED VALUE / CONSTRAINT", "STATE"),
            rows[:12],
        )

    if isinstance(detail.get("tasks"), list) and detail["tasks"]:
        for idx, task in enumerate(detail["tasks"][:8], start=1):
            rows.append(
                (f"Task {idx:02d}", str(task), str(detail.get("status") or "OPEN").upper(), False)
            )
    if isinstance(detail.get("components"), list) and detail["components"]:
        for idx, comp in enumerate(detail["components"][:8], start=1):
            rows.append(
                (
                    f"Check {idx:02d}",
                    str(comp),
                    str(detail.get("status") or "ORDERED").upper(),
                    False,
                )
            )
    if isinstance(detail.get("enrolled_tags_tracked_individually"), list):
        for tag in detail["enrolled_tags_tracked_individually"][:8]:
            rows.append((str(tag), "Managed corporate endpoint", "ENROLLED", False))
    if isinstance(detail.get("enrolled_by_type"), dict):
        for k in sorted(detail["enrolled_by_type"]):
            rows.append(
                (
                    f"Fleet · {_human_label(k)}",
                    f"{detail['enrolled_by_type'][k]} devices",
                    "COUNT",
                    False,
                )
            )
    if isinstance(detail.get("lines"), list) and detail["lines"]:
        for idx, line in enumerate(detail["lines"][:8], start=1):
            rows.append((f"Line {idx:02d}", _format_scalar(line), "ITEM", False))

    skip_keys = _INTERNAL_NOISE_KEYS | {
        "upstream_native_refs_available_at_event",
        "exceptions",
        "tasks",
        "components",
        "enrolled_tags_tracked_individually",
        "enrolled_by_type",
        "lines",
        "detail",
        "event_at",
        "available_at",
        "system",
        "record",
    }
    seen_field_names: set[str] = {r[0].lower() for r in rows}
    for src in (detail, payload):
        for k in sorted(src):
            if len(rows) >= 12:
                break
            if k in skip_keys or k.startswith(("actual_", "fictional_", "synthetic_")):
                continue
            val = src[k]
            if val is None or (isinstance(val, (dict, list)) and not val):
                continue
            label = _human_label(k)
            if label.lower() in seen_field_names:
                continue
            seen_field_names.add(label.lower())
            val_str = _format_scalar(val)
            is_alert = ("noncompliant" in k and val not in (0, [], False, None)) or (
                val is False
                and any(tok in k for tok in ("accepted", "deployed", "compliant", "verified"))
            )
            tag = (
                "ALERT" if is_alert else ("ACTIVE" if str(val).upper() == "ACTIVE" else "VERIFIED")
            )
            rows.append((label, val_str, tag, is_alert))

    up_refs = payload.get("upstream_native_refs_available_at_event")
    if isinstance(up_refs, dict):
        for k in sorted(up_refs):
            if len(rows) >= 12:
                break
            ref = up_refs[k]
            if isinstance(ref, dict):
                rows.append(
                    (
                        f"Ref · {_human_label(k)}",
                        (
                            f"{ref.get('system', '')} / {ref.get('record', '')} "
                            f"({str(ref.get('sha256', ''))[:12]}…)"
                        ),
                        "LINKED",
                        False,
                    )
                )

    return ("Record Attributes & Audit Trail", ("ATTRIBUTE", "VALUE", "STATUS"), rows[:12])


def _status_colors(
    status_label: str, has_exceptions: bool, canon_state: str
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    upper = status_label.upper()
    if canon_state in {"DESIGN_ONLY", "PROCUREMENT_PENDING", "DEFICIENCY_UNESTABLISHED"}:
        return (153, 27, 27), (254, 242, 242)
    if has_exceptions or any(
        tok in upper
        for tok in ("EXCEPTION", "CONFLICT", "FAIL", "DENY", "NONCOMPLIANT", "NOT APPROVED")
    ):
        return (180, 35, 24), (254, 242, 242)
    if canon_state == "PROVISIONAL_LOCAL" or any(
        tok in upper for tok in ("OPEN", "PENDING", "ORDERED", "QUEUED", "PROVISIONAL", "PLANNED")
    ):
        return (180, 83, 9), (254, 243, 199)
    return (21, 128, 61), (236, 253, 245)


def _draw_nav_vectors(
    draw: ImageDraw.ImageDraw, x: int, y: int, color: tuple[int, int, int]
) -> None:
    """Draw minimal geometric back/forward/refresh icons instead of ASCII '< > @'."""
    # Back chevron
    draw.line([(x + 10, y), (x + 2, y + 8), (x + 10, y + 16)], fill=color, width=2)
    # Forward chevron
    draw.line([(x + 26, y), (x + 34, y + 8), (x + 26, y + 16)], fill=color, width=2)
    # Refresh arc
    draw.arc([x + 48, y + 1, x + 64, y + 17], start=40, end=330, fill=color, width=2)


def _draw_lock_icon(draw: ImageDraw.ImageDraw, x: int, y: int, color: tuple[int, int, int]) -> None:
    draw.arc([x + 3, y, x + 13, y + 11], start=180, end=360, fill=color, width=2)
    draw.rounded_rectangle([x + 1, y + 6, x + 15, y + 17], radius=2, fill=color)


def _draw_canon_banner_band(
    draw: ImageDraw.ImageDraw,
    left_x: int,
    right_x: int,
    plan: RenderPlan,
    *,
    is_design_mockup: bool = False,
) -> int:
    """Draw mandatory canon banner inside y=95..145 when DESIGN_ONLY or PROVISIONAL_LOCAL."""
    f_banner = _load_font("sans_bold", 19)
    usable_w = right_x - left_x
    if is_design_mockup or plan.canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        draw.rounded_rectangle(
            [left_x, 96, right_x, 148],
            radius=6,
            fill=(153, 27, 27),
            outline=(245, 158, 11),
            width=2,
        )
        msg = "DESIGN_ONLY / PROCUREMENT_PENDING — SEPT 2026 VENDOR TARGET — NOT DEPLOYED"
        if plan.canon.vendor_design_target:
            msg = f"{msg}  |  Target: {plan.canon.vendor_design_target}"
        draw_clipped_text(draw, (left_x + 20, 110), msg, f_banner, (254, 242, 242), usable_w - 40)
        return 166
    if plan.canon.state == "PROVISIONAL_LOCAL":
        draw.rounded_rectangle(
            [left_x, 96, right_x, 146],
            radius=6,
            fill=(254, 243, 199),
            outline=(217, 119, 6),
            width=2,
        )
        draw_clipped_text(
            draw,
            (left_x + 20, 109),
            "PROVISIONAL / LOCAL EXERCISE ONLY — NOT ENTERPRISE OPERATING EFFECTIVENESS",
            f_banner,
            (146, 64, 14),
            usable_w - 40,
        )
        return 164
    return 106


def _apply_watermark_and_footer(
    img: Image.Image,
    record: SourceRecord,
    plan: RenderPlan,
    *,
    footer_bg: tuple[int, int, int],
    footer_text_col: tuple[int, int, int],
    is_design_mockup: bool = False,
) -> Image.Image:
    if is_design_mockup or plan.canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        wm = _build_diagonal_watermark("DESIGN ONLY — NOT DEPLOYED", (185, 28, 28, 22))
        rgba = img.convert("RGBA")
        rgba.alpha_composite(wm, (0, 0))
        img = rgba.convert("RGB")
    elif plan.canon.state == "PROVISIONAL_LOCAL":
        wm = _build_diagonal_watermark("PROVISIONAL — LOCAL EXERCISE ONLY", (180, 83, 9, 18))
        rgba = img.convert("RGBA")
        rgba.alpha_composite(wm, (0, 0))
        img = rgba.convert("RGB")

    draw = ImageDraw.Draw(img)
    f_footer = _load_font("mono", 15)
    draw.rectangle([0, CONTENT_BOTTOM, CANVAS_WIDTH, CANVAS_HEIGHT], fill=footer_bg)
    draw.line([0, CONTENT_BOTTOM, CANVAS_WIDTH, CONTENT_BOTTOM], fill=(71, 85, 105), width=1)
    footer_text = (
        f"Captured: {record.available_at}  |  Event: {record.event_at}  |  "
        f"Control: {plan.control.control_code}  |  Source: {record.source_sha256[:16]}…  |  "
        f"{record.history_id}/{record.system}"
    )
    draw_clipped_text(
        draw, (24, CONTENT_BOTTOM + 15), footer_text, f_footer, footer_text_col, CANVAS_WIDTH - 48
    )
    return img


def _build_diagonal_watermark(text: str, color_rgba: tuple[int, int, int, int]) -> Image.Image:
    overlay = Image.new("RGBA", (CANVAS_WIDTH, CONTENT_BOTTOM), (0, 0, 0, 0))
    tile = Image.new("RGBA", (920, 140), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tile)
    tdraw.text((20, 40), sanitize_text(text), font=_load_font("sans_bold", 28), fill=color_rgba)
    rotated = tile.rotate(24, expand=True, resample=Image.Resampling.BICUBIC)
    rw, rh = rotated.size
    for yy in range(-60, CONTENT_BOTTOM + 60, rh + 100):
        for xx in range(-80, CANVAS_WIDTH + 80, rw + 140):
            overlay.alpha_composite(rotated, (xx, yy))
    return overlay


def _draw_barcode_strip(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    width: int,
    height: int,
    seed: str,
    color: tuple[int, int, int],
) -> None:
    """Draw a deterministic Code-128-style barcode graphic from a record SHA/ID."""
    cur_x = x
    for idx, ch in enumerate(seed * 3):
        if cur_x >= x + width - 4:
            break
        code = ord(ch) + idx * 7
        bar_w = 2 + (code % 4)
        gap_w = 2 + ((code // 3) % 3)
        if cur_x + bar_w <= x + width:
            draw.rectangle([cur_x, y, cur_x + bar_w, y + height], fill=color)
        cur_x += bar_w + gap_w


# ---------------------------------------------------------------------------
# Track 1: Photorealistic Nano Banana Physical Template Compositor
# ---------------------------------------------------------------------------
def _render_physical_template(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    template_file: str,
    kind: str,
) -> Image.Image:
    theme = get_theme_for_plan(plan)
    views = _extract_payload_views(record, plan, theme)
    detail = views["detail"]
    payload = views["payload"]

    img = _load_template_base(template_file).copy()
    draw = ImageDraw.Draw(img)

    ink = (22, 34, 43)
    muted = (86, 99, 110)
    rust = (168, 61, 24)
    rule = (198, 204, 207)

    f_lbl = _load_font("sans_bold", 15)
    f_val = _load_font("sans_bold", 26)
    f_val_md = _load_font("sans_medium", 21)
    f_mono = _load_font("mono", 18)
    f_mono_sm = _load_font("mono", 15)
    f_h1 = _load_font("sans_bold", 34)
    f_badge = _load_font("sans_bold", 16)

    if plan.canon.state != "OPERATING_RECORDED":
        _draw_canon_banner_band(draw, 360, 2040, plan)

    status_fg, status_bg = _status_colors(
        views["status_label"], views["has_exceptions"], plan.canon.state
    )

    if kind == "badge":
        # Blank card area right of silhouette: x=[975..1850], y=[635..1190]
        holder = str(
            detail.get("holder_name")
            or detail.get("display_name")
            or detail.get("holder_id")
            or detail.get("person_id")
            or record.record
        )
        title = str(detail.get("holder_title") or detail.get("holder_kind") or brand.display_name)
        badge_no = str(detail.get("badge_number") or detail.get("credential_id") or record.record)
        employer = str(detail.get("employer_entity") or brand.display_name)
        zones = _format_scalar(
            detail.get("zones")
            or detail.get("access_zones")
            or detail.get("site_id")
            or "Authorized Perimeter"
        )
        valid_until = str(
            detail.get("valid_until") or detail.get("expires_at") or "Per Active Assignment"
        )[:24]
        schedule = str(
            detail.get("access_schedule")
            or detail.get("credential_type")
            or "13.56 MHz RFID Smart Card"
        )

        draw_clipped_text(draw, (980, 645), "CREDENTIAL HOLDER", f_lbl, muted, 540)
        draw_clipped_text(draw, (980, 670), holder, f_h1, ink, 620)
        draw_clipped_text(draw, (980, 718), title, f_val_md, muted, 620)

        # Status stamp pill top-right inside card
        st_w = min(230, max(140, measure_text(f_badge, views["status_label"])[0] + 34))
        draw.rounded_rectangle(
            [1850 - st_w, 648, 1850, 688], radius=4, fill=status_bg, outline=status_fg, width=2
        )
        draw_clipped_text(
            draw,
            (1850 - st_w + 10, 658),
            views["status_label"],
            f_badge,
            status_fg,
            st_w - 20,
            align="center",
        )

        draw.line([980, 762, 1850, 762], fill=rule, width=2)

        fields = [
            ("BADGE / CREDENTIAL NO.", badge_no, "EMPLOYER / UNIT", employer),
            ("AUTHORIZED ZONES", zones, "VALID THROUGH", valid_until),
            (
                "SCHEDULE / MEDIA",
                schedule,
                "CONTROL / RECORD",
                f"{plan.control.control_code} · {record.record}",
            ),
        ]
        y = 782
        for l1, v1, l2, v2 in fields:
            draw_clipped_text(draw, (980, y), l1, f_lbl, muted, 420)
            draw_clipped_text(draw, (980, y + 24), v1, f_mono, ink, 420)
            draw_clipped_text(draw, (1430, y), l2, f_lbl, muted, 420)
            draw_clipped_text(draw, (1430, y + 24), v2, f_mono, ink, 420)
            y += 96

        # Barcode bottom right of card
        draw.line([980, 1085, 1850, 1085], fill=rule, width=1)
        _draw_barcode_strip(draw, 980, 1102, 500, 62, f"{badge_no}{record.source_sha256[:12]}", ink)
        draw_clipped_text(
            draw,
            (1500, 1110),
            f"ACS: {detail.get('access_control_server', 'SH-ACS-01')}",
            f_mono_sm,
            muted,
            350,
            align="right",
        )
        draw_clipped_text(
            draw,
            (1500, 1138),
            f"ISSUED: {record.event_at[:10]}",
            f_mono_sm,
            muted,
            350,
            align="right",
        )

    elif kind == "visitor":
        # Blank off-white pass interior: x=[330..2060], y=[495..1170]
        visitor = str(
            detail.get("visitor_name")
            or detail.get("visitor_id")
            or detail.get("company")
            or record.record
        )
        host = str(
            detail.get("host_person_id")
            or detail.get("escort_person_id")
            or payload.get("actor")
            or record.system_owner
        )
        site = str(detail.get("site") or detail.get("site_id") or "Sable Harbor Facility")
        purpose = str(detail.get("purpose") or detail.get("reason") or views["subtitle"])
        checkin = str(detail.get("checked_in_at") or detail.get("arrival_at") or record.event_at)[
            :19
        ]
        checkout = str(
            detail.get("checked_out_at") or detail.get("departure_at") or "Same-Day Return"
        )[:19]

        draw_clipped_text(draw, (350, 515), "VISITOR / EXTERNAL PARTY", f_lbl, rust, 1100)
        draw_clipped_text(draw, (350, 545), visitor, _load_font("sans_bold", 42), ink, 1300)
        st_w = min(280, max(160, measure_text(f_badge, views["status_label"])[0] + 40))
        draw.rounded_rectangle(
            [2040 - st_w, 525, 2040, 572], radius=4, fill=status_bg, outline=status_fg, width=2
        )
        draw_clipped_text(
            draw,
            (2040 - st_w + 10, 539),
            views["status_label"],
            f_badge,
            status_fg,
            st_w - 20,
            align="center",
        )
        draw.line([350, 618, 2040, 618], fill=rule, width=2)

        grid = [
            ("SITE / CHECKPOINT", site, "ESCORT / HOST", host),
            ("CHECK-IN (UTC)", checkin, "CHECK-OUT / EXPIRY", checkout),
            (
                "PURPOSE OF VISIT",
                purpose,
                "PASS / RECORD ID",
                f"{record.record} (v{record.version})",
            ),
        ]
        y = 650
        for l1, v1, l2, v2 in grid:
            draw_clipped_text(draw, (350, y), l1, f_lbl, muted, 800)
            draw_clipped_text(draw, (350, y + 28), v1, f_val, ink, 800)
            draw_clipped_text(draw, (1210, y), l2, f_lbl, muted, 830)
            draw_clipped_text(draw, (1210, y + 28), v2, f_val, ink, 830)
            y += 126

        draw.line([350, 1045, 2040, 1045], fill=rule, width=2)
        _draw_barcode_strip(draw, 350, 1068, 620, 74, record.source_sha256[:24], ink)
        draw_clipped_text(
            draw,
            (1040, 1076),
            f"CONTROL: {plan.control.control_code}  ·  BRAND: {brand.display_name}",
            f_mono,
            ink,
            1000,
            align="right",
        )
        draw_clipped_text(
            draw,
            (1040, 1112),
            "Return pass to reception prior to departure.",
            f_mono_sm,
            muted,
            1000,
            align="right",
        )

    elif kind == "placard":
        # Blank matte plate: x=[525..1875], y=[555..1105]
        zone = str(detail.get("zone") or detail.get("zone_id") or record.record)
        site = str(detail.get("site") or detail.get("site_id") or "Data Center Infrastructure")
        entry_rule = str(detail.get("entry_rule") or detail.get("policy") or views["subtitle"])
        perimeter = str(
            detail.get("provider_perimeter")
            or detail.get("boundary")
            or "Controlled Cage Perimeter"
        )

        draw_clipped_text(draw, (550, 578), f"SITE: {site.upper()}", f_lbl, rust, 800)
        draw_clipped_text(draw, (550, 608), zone, _load_font("sans_bold", 44), ink, 980)
        st_w = min(260, max(160, measure_text(f_badge, views["status_label"])[0] + 36))
        draw.rounded_rectangle(
            [1850 - st_w, 590, 1850, 636], radius=4, fill=status_bg, outline=status_fg, width=2
        )
        draw_clipped_text(
            draw,
            (1850 - st_w + 10, 603),
            views["status_label"],
            f_badge,
            status_fg,
            st_w - 20,
            align="center",
        )
        draw.line([550, 682, 1850, 682], fill=rule, width=2)

        draw_clipped_text(draw, (550, 706), "ENTRY & ESCORT REQUIREMENT", f_lbl, muted, 1300)
        for idx, line in enumerate(wrap_text_lines(entry_rule, f_val, 1300, max_lines=2)):
            draw_clipped_text(draw, (550, 734 + idx * 34), line, f_val, ink, 1300)

        draw_clipped_text(draw, (550, 824), "PERIMETER / PROVIDER SCOPE", f_lbl, muted, 640)
        draw_clipped_text(draw, (550, 852), perimeter, f_val_md, ink, 640)
        draw_clipped_text(draw, (1230, 824), "CUSTODIAN / OWNER", f_lbl, muted, 620)
        draw_clipped_text(
            draw, (1230, 852), str(payload.get("actor") or record.system_owner), f_val_md, ink, 620
        )

        draw.line([550, 916, 1850, 916], fill=rule, width=1)
        extra_rows = views["table_rows"][:4]
        y = 934
        for col1, col2, col3, is_alert in extra_rows:
            fg = (180, 35, 24) if is_alert else ink
            draw_clipped_text(draw, (550, y), col1, f_lbl, muted, 340)
            draw_clipped_text(draw, (900, y), col2, f_mono_sm, fg, 760)
            draw_clipped_text(draw, (1680, y), col3, f_lbl, fg, 170, align="right")
            y += 38

    else:
        # Clipboard work order / scale ticket: x=[415..1985], y=[455..1185]
        box_left, box_right, box_top = (420, 1980, 465) if kind == "clipboard" else (430, 1970, 470)
        usable = box_right - box_left
        draw_clipped_text(
            draw,
            (box_left, box_top),
            f"{brand.display_name.upper()}  ·  {record.system.upper()}",
            f_lbl,
            rust,
            usable - 300,
        )
        draw_clipped_text(draw, (box_left, box_top + 28), record.record, f_h1, ink, usable - 320)
        st_w = min(280, max(160, measure_text(f_badge, views["status_label"])[0] + 36))
        draw.rounded_rectangle(
            [box_right - st_w, box_top + 12, box_right, box_top + 56],
            radius=4,
            fill=status_bg,
            outline=status_fg,
            width=2,
        )
        draw_clipped_text(
            draw,
            (box_right - st_w + 10, box_top + 24),
            views["status_label"],
            f_badge,
            status_fg,
            st_w - 20,
            align="center",
        )
        draw.line([box_left, box_top + 86, box_right, box_top + 86], fill=rule, width=2)

        # Two-column form header grid
        my = box_top + 106
        col_w = usable // 2 - 20
        for idx, (mk, mv) in enumerate(views["meta_pairs"][:8]):
            cx = box_left if idx % 2 == 0 else box_left + col_w + 40
            cy = my + (idx // 2) * 64
            draw_clipped_text(draw, (cx, cy), mk.upper(), f_lbl, muted, col_w)
            draw_clipped_text(draw, (cx, cy + 22), mv, f_mono, ink, col_w)

        ty = my + 275
        draw.line([box_left, ty - 12, box_right, ty - 12], fill=rule, width=2)
        draw_clipped_text(draw, (box_left, ty), "FIELD DETAILS & DISPOSITION", f_lbl, rust, usable)
        ty += 34
        for col1, col2, col3, is_alert in views["table_rows"][:7]:
            fg = (180, 35, 24) if is_alert else ink
            draw_clipped_text(draw, (box_left, ty), col1, f_lbl, muted, 360)
            draw_clipped_text(draw, (box_left + 380, ty), col2, f_mono_sm, fg, usable - 540)
            draw_clipped_text(draw, (box_right - 140, ty), col3, f_lbl, fg, 140, align="right")
            draw.line([box_left, ty + 32, box_right, ty + 32], fill=(224, 226, 224), width=1)
            ty += 42

    return _apply_watermark_and_footer(
        img,
        record,
        plan,
        footer_bg=(24, 30, 34),
        footer_text_col=(226, 232, 240),
    )


# ---------------------------------------------------------------------------
# Track 2: Distinct Vendor-Native Web Console Renderers
# ---------------------------------------------------------------------------
def _draw_browser_top_bar(
    draw: ImageDraw.ImageDraw,
    theme: PngThemeSpec,
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
) -> None:
    f_tab = _load_font("sans_medium", 16)
    f_url = _load_font("mono", 15)
    f_badge = _load_font("sans_bold", 14)

    draw.rectangle([0, 0, CANVAS_WIDTH, 38], fill=theme.chrome_bg)
    draw.rectangle([0, 38, CANVAS_WIDTH, CHROME_HEIGHT], fill=theme.url_bg)
    draw.line([0, CHROME_HEIGHT - 1, CANVAS_WIDTH, CHROME_HEIGHT - 1], fill=(15, 23, 42), width=1)

    for idx, dot_col in enumerate(((239, 68, 68), (245, 158, 11), (16, 185, 129))):
        cx = 26 + idx * 24
        draw.ellipse([cx - 6, 13, cx + 6, 25], fill=dot_col)

    draw.rounded_rectangle([104, 6, 820, 42], radius=6, fill=theme.url_bg)
    draw_clipped_text(
        draw, (124, 11), f"{theme.platform_title} — {record.record}", f_tab, theme.chrome_text, 676
    )

    branch_w = 240
    branch_x = CANVAS_WIDTH - branch_w - 20
    draw.rounded_rectangle(
        [branch_x, 7, branch_x + branch_w, 31], radius=4, fill=(38, 49, 71), outline=(86, 104, 138)
    )
    draw_clipped_text(
        draw,
        (branch_x + 8, 11),
        record.branch,
        f_badge,
        (226, 232, 240),
        branch_w - 16,
        align="center",
    )

    brand_w = 260
    brand_x = branch_x - brand_w - 12
    draw.rounded_rectangle(
        [brand_x, 7, brand_x + brand_w, 31], radius=4, fill=(30, 41, 59), outline=(71, 85, 105)
    )
    draw_clipped_text(
        draw,
        (brand_x + 8, 11),
        brand.display_name,
        f_badge,
        (203, 213, 225),
        brand_w - 16,
        align="center",
    )

    _draw_nav_vectors(draw, 22, 53, (148, 163, 184))
    url_left, url_right = 110, 1820
    draw.rounded_rectangle(
        [url_left, 46, url_right, 78], radius=6, fill=(15, 23, 42), outline=(71, 85, 105)
    )
    lock_col = (
        (248, 113, 113)
        if theme.is_design_mockup
        else ((251, 191, 36) if plan.canon.state == "PROVISIONAL_LOCAL" else (52, 211, 153))
    )
    _draw_lock_icon(draw, url_left + 14, 53, lock_col)
    draw_clipped_text(
        draw,
        (url_left + 40, 53),
        build_internal_url(theme, record, plan),
        f_url,
        (226, 232, 240),
        url_right - url_left - 56,
    )

    draw.rounded_rectangle([1836, 47, 2068, 77], radius=4, fill=(30, 41, 59), outline=(71, 85, 105))
    draw_clipped_text(
        draw,
        (1844, 54),
        f"CTRL: {plan.control.control_code}",
        f_badge,
        (226, 232, 240),
        216,
        align="center",
    )

    c_fg, c_bg = _status_colors(plan.canon.state, False, plan.canon.state)
    draw.rounded_rectangle([2082, 47, 2380, 77], radius=4, fill=c_bg, outline=c_fg)
    draw_clipped_text(
        draw, (2090, 54), f"CANON: {plan.canon.state}", f_badge, c_fg, 282, align="center"
    )


def _draw_attribute_table(
    draw: ImageDraw.ImageDraw,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    views: dict[str, Any],
    *,
    card_bg: tuple[int, int, int],
    header_bg: tuple[int, int, int],
    stripe_bg: tuple[int, int, int],
    border_col: tuple[int, int, int],
    text_primary: tuple[int, int, int],
    text_muted: tuple[int, int, int],
    accent: tuple[int, int, int],
    accent_soft: tuple[int, int, int],
    dark_mode: bool = False,
) -> None:
    f_sec = _load_font("sans_bold", 18)
    f_hdr = _load_font("sans_bold", 13)
    f_cell = _load_font("mono", 15)
    f_badge = _load_font("sans_bold", 13)

    draw.rounded_rectangle([x1, y1, x2, y2], radius=6, fill=card_bg, outline=border_col, width=1)
    draw.rectangle([x1 + 1, y1 + 1, x2 - 1, y1 + 44], fill=header_bg)
    draw.line([x1, y1 + 44, x2, y1 + 44], fill=border_col, width=1)
    draw_clipped_text(
        draw, (x1 + 20, y1 + 12), views["table_title"], f_sec, text_primary, x2 - x1 - 40
    )

    c1_x, c1_w = x1 + 20, 380
    c3_w = 160
    c3_x = x2 - c3_w - 20
    c2_x = c1_x + c1_w + 20
    c2_w = c3_x - c2_x - 20

    hdr_y = y1 + 54
    h1, h2, h3 = views["table_headers"]
    draw_clipped_text(draw, (c1_x, hdr_y), h1, f_hdr, text_muted, c1_w)
    draw_clipped_text(draw, (c2_x, hdr_y), h2, f_hdr, text_muted, c2_w)
    draw_clipped_text(draw, (c3_x, hdr_y), h3, f_hdr, text_muted, c3_w, align="right")
    draw.line([x1 + 12, hdr_y + 22, x2 - 12, hdr_y + 22], fill=border_col, width=1)

    row_y = hdr_y + 28
    row_h = 38
    max_rows = max(1, (y2 - 12 - row_y) // row_h)
    for idx, (col1, col2, col3, is_alert) in enumerate(views["table_rows"][:max_rows]):
        if is_alert:
            row_bg = (64, 24, 28) if dark_mode else (254, 242, 242)
        elif idx % 2 == 1:
            row_bg = stripe_bg
        else:
            row_bg = card_bg
        draw.rectangle([x1 + 2, row_y, x2 - 2, row_y + row_h], fill=row_bg)
        draw_clipped_text(draw, (c1_x, row_y + 9), col1, f_cell, text_primary, c1_w)
        draw_clipped_text(draw, (c2_x, row_y + 9), col2, f_cell, text_primary, c2_w)

        pill_fg = (
            (248, 113, 113) if (is_alert and dark_mode) else ((180, 35, 24) if is_alert else accent)
        )
        pill_bg = (
            (88, 28, 34)
            if (is_alert and dark_mode)
            else ((254, 226, 226) if is_alert else accent_soft)
        )
        draw.rounded_rectangle(
            [c3_x + 20, row_y + 6, x2 - 20, row_y + row_h - 6],
            radius=4,
            fill=pill_bg,
            outline=pill_fg,
            width=1,
        )
        draw_clipped_text(
            draw, (c3_x + 24, row_y + 10), col3, f_badge, pill_fg, c3_w - 28, align="center"
        )
        row_y += row_h


def _render_top_nav_console(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: PngThemeSpec,
    views: dict[str, Any],
    *,
    show_compliance_bar: bool = False,
) -> Image.Image:
    """Horizontal top-nav SaaS layout used by Keystave Identity & Keystave UEM."""
    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), theme.canvas_bg)
    draw = ImageDraw.Draw(img)
    _draw_browser_top_bar(draw, theme, record, plan, brand)

    # Canon banner inside y=95..145 when needed; otherwise top app bar starts below y=150 or at y=86
    if plan.canon.state != "OPERATING_RECORDED":
        cursor_y = _draw_canon_banner_band(draw, 40, CANVAS_WIDTH - 40, plan)
    else:
        cursor_y = CHROME_HEIGHT

    # App header strip (full width, clean horizontal nav tabs — no left sidebar!)
    bar_h = 74
    draw.rectangle([0, cursor_y, CANVAS_WIDTH, cursor_y + bar_h], fill=theme.sidebar_bg)
    logo_img = _load_resized_logo(brand.logo_dark_path, 190, 46)
    img.paste(logo_img, (32, cursor_y + (bar_h - logo_img.height) // 2), logo_img)
    draw.line([244, cursor_y + 16, 244, cursor_y + bar_h - 16], fill=(80, 96, 124), width=1)
    draw_clipped_text(
        draw,
        (264, cursor_y + 24),
        theme.platform_title,
        _load_font("sans_bold", 20),
        theme.sidebar_text,
        340,
    )

    active_idx = select_active_nav_index(theme, record)
    f_nav = _load_font("sans_medium", 15)
    f_nav_b = _load_font("sans_bold", 15)
    tab_x = 630
    for idx, label in enumerate(theme.nav_items):
        tw = min(220, measure_text(f_nav_b, label)[0] + 34)
        if tab_x + tw > CANVAS_WIDTH - 32:
            break
        if idx == active_idx:
            draw.rounded_rectangle(
                [tab_x, cursor_y + 16, tab_x + tw, cursor_y + bar_h - 16],
                radius=6,
                fill=theme.sidebar_active_bg,
            )
            draw_clipped_text(
                draw,
                (tab_x + 12, cursor_y + 27),
                label,
                f_nav_b,
                (255, 255, 255),
                tw - 24,
                align="center",
            )
        else:
            draw_clipped_text(
                draw,
                (tab_x + 12, cursor_y + 27),
                label,
                f_nav,
                theme.sidebar_muted,
                tw - 24,
                align="center",
            )
        tab_x += tw + 10

    cursor_y += bar_h + 26
    left_x, right_x = 48, CANVAS_WIDTH - 48
    usable_w = right_x - left_x

    # Header + Status Pill
    st_fg, st_bg = _status_colors(views["status_label"], views["has_exceptions"], plan.canon.state)
    st_w = min(
        360, max(180, measure_text(_load_font("sans_bold", 15), views["status_label"])[0] + 40)
    )
    draw.rounded_rectangle(
        [right_x - st_w, cursor_y, right_x, cursor_y + 40],
        radius=6,
        fill=st_bg,
        outline=st_fg,
        width=2,
    )
    draw_clipped_text(
        draw,
        (right_x - st_w + 12, cursor_y + 11),
        views["status_label"],
        _load_font("sans_bold", 15),
        st_fg,
        st_w - 24,
        align="center",
    )

    draw_clipped_text(
        draw,
        (left_x, cursor_y),
        record.record,
        _load_font("sans_bold", 32),
        theme.text_primary,
        usable_w - st_w - 30,
    )
    draw_clipped_text(
        draw,
        (left_x, cursor_y + 42),
        views["subtitle"],
        _load_font("sans", 18),
        theme.text_muted,
        usable_w - 30,
    )
    cursor_y += 82

    # Optional Fleet Compliance stacked bar for UEM exports
    detail = views["detail"]
    if (
        show_compliance_bar
        and isinstance(detail.get("enrolled_total"), int)
        and detail["enrolled_total"] > 0
    ):
        total = max(1, int(detail["enrolled_total"]))
        noncomp = int(detail.get("noncompliant_os_patch") or 0)
        stale = len(detail.get("not_checked_in_14_days") or [])
        comp = max(0, total - noncomp - stale)
        bar_box_h = 84
        draw.rounded_rectangle(
            [left_x, cursor_y, right_x, cursor_y + bar_box_h],
            radius=6,
            fill=theme.card_bg,
            outline=theme.card_border,
        )
        fleet_hdr = (
            f"FLEET PATCH & CHECK-IN POSTURE   ·   {comp}/{total} Compliant   ·   "
            f"{noncomp} Non-Compliant   ·   {stale} Stale >14d"
        )
        draw_clipped_text(
            draw,
            (left_x + 20, cursor_y + 14),
            fleet_hdr,
            _load_font("sans_bold", 15),
            theme.text_primary,
            usable_w - 40,
        )
        bx1, bx2, by1, by2 = left_x + 20, right_x - 20, cursor_y + 44, cursor_y + 68
        bw = bx2 - bx1
        w_comp = int(bw * comp / total)
        w_non = int(bw * noncomp / total)
        draw.rectangle([bx1, by1, bx2, by2], fill=(226, 232, 240))
        if w_comp > 0:
            draw.rectangle([bx1, by1, bx1 + w_comp, by2], fill=(21, 128, 61))
        if w_non > 0:
            draw.rectangle([bx1 + w_comp, by1, bx1 + w_comp + w_non, by2], fill=(185, 28, 28))
        if bx1 + w_comp + w_non < bx2:
            draw.rectangle([bx1 + w_comp + w_non, by1, bx2, by2], fill=(217, 119, 6))
        cursor_y += bar_box_h + 20

    # Two-column body: Left Summary Inspector (620px) + Right Attribute Table
    split_x = left_x + 620
    bottom_y = CONTENT_BOTTOM - 22

    draw.rounded_rectangle(
        [left_x, cursor_y, split_x, bottom_y],
        radius=6,
        fill=theme.card_bg,
        outline=theme.card_border,
    )
    draw.rectangle(
        [left_x + 1, cursor_y + 1, split_x - 1, cursor_y + 44], fill=theme.table_header_bg
    )
    draw.line([left_x, cursor_y + 44, split_x, cursor_y + 44], fill=theme.card_border)
    draw_clipped_text(
        draw,
        (left_x + 20, cursor_y + 12),
        "Identity & Control Summary",
        _load_font("sans_bold", 18),
        theme.text_primary,
        580,
    )

    iy = cursor_y + 62
    for k_lbl, k_val, k_sub in views["kpis"][:4]:
        draw.rounded_rectangle(
            [left_x + 20, iy, split_x - 20, iy + 76],
            radius=5,
            fill=theme.canvas_bg,
            outline=theme.card_border,
        )
        draw.rectangle([left_x + 20, iy + 10, left_x + 25, iy + 66], fill=theme.accent_rgb)
        draw_clipped_text(
            draw, (left_x + 38, iy + 10), k_lbl, _load_font("sans_bold", 12), theme.text_muted, 530
        )
        draw_clipped_text(
            draw,
            (left_x + 38, iy + 30),
            k_val,
            _load_font("sans_bold", 20),
            theme.text_primary,
            320,
        )
        draw_clipped_text(
            draw,
            (left_x + 360, iy + 34),
            k_sub,
            _load_font("sans", 14),
            theme.text_muted,
            220,
            align="right",
        )
        iy += 88

    iy += 10
    draw.line([left_x + 20, iy, split_x - 20, iy], fill=theme.card_border)
    iy += 16
    for mk, mv in views["meta_pairs"][:8]:
        if iy + 48 > bottom_y:
            break
        draw_clipped_text(
            draw, (left_x + 20, iy), mk.upper(), _load_font("sans_bold", 12), theme.text_muted, 560
        )
        draw_clipped_text(
            draw, (left_x + 20, iy + 18), mv, _load_font("mono", 15), theme.text_primary, 560
        )
        iy += 50

    _draw_attribute_table(
        draw,
        split_x + 24,
        cursor_y,
        right_x,
        bottom_y,
        views,
        card_bg=theme.card_bg,
        header_bg=theme.table_header_bg,
        stripe_bg=theme.table_stripe_bg,
        border_col=theme.card_border,
        text_primary=theme.text_primary,
        text_muted=theme.text_muted,
        accent=theme.accent_rgb,
        accent_soft=theme.accent_soft_rgb,
    )
    return _apply_watermark_and_footer(
        img, record, plan, footer_bg=theme.chrome_bg, footer_text_col=theme.chrome_text
    )


def _render_dark_soc_console(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: PngThemeSpec,
    views: dict[str, Any],
) -> Image.Image:
    """Dark-mode SOC / RecoveryOps telemetry dashboard."""
    bg = (15, 19, 26)
    card = (24, 30, 41)
    card_hdr = (31, 39, 54)
    stripe = (28, 35, 48)
    border = (51, 65, 85)
    fg = (236, 242, 248)
    muted = (148, 163, 184)
    accent = (56, 189, 248) if theme.ui_vendor == "secops_telemetry" else (251, 146, 60)
    accent_soft = (20, 48, 68) if theme.ui_vendor == "secops_telemetry" else (62, 38, 18)

    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), bg)
    draw = ImageDraw.Draw(img)
    _draw_browser_top_bar(draw, theme, record, plan, brand)

    # Compact dark rail
    draw.rectangle([0, CHROME_HEIGHT, SIDEBAR_WIDTH, CONTENT_BOTTOM], fill=(19, 24, 33))
    draw.line([SIDEBAR_WIDTH, CHROME_HEIGHT, SIDEBAR_WIDTH, CONTENT_BOTTOM], fill=border)
    logo_img = _load_resized_logo(brand.logo_dark_path, 260, 74)
    img.paste(logo_img, (30, 108), logo_img)
    draw_clipped_text(
        draw, (28, 200), theme.platform_title.upper(), _load_font("sans_bold", 13), accent, 264
    )
    draw.line([24, 228, 296, 228], fill=border)

    active_idx = select_active_nav_index(theme, record)
    ny = 248
    for idx, nav_label in enumerate(theme.nav_items):
        if idx == active_idx:
            draw.rounded_rectangle(
                [18, ny, 302, ny + 44], radius=5, fill=accent_soft, outline=accent
            )
            draw_clipped_text(draw, (34, ny + 12), nav_label, _load_font("sans_bold", 16), fg, 256)
        else:
            draw_clipped_text(
                draw, (34, ny + 12), nav_label, _load_font("sans_medium", 16), muted, 256
            )
        ny += 54

    left_x, right_x = SIDEBAR_WIDTH + 34, CANVAS_WIDTH - 34
    usable_w = right_x - left_x
    cursor_y = _draw_canon_banner_band(draw, left_x, right_x, plan)

    st_fg, st_bg = _status_colors(views["status_label"], views["has_exceptions"], plan.canon.state)
    st_w = min(
        360, max(180, measure_text(_load_font("sans_bold", 15), views["status_label"])[0] + 40)
    )
    draw.rounded_rectangle(
        [right_x - st_w, cursor_y, right_x, cursor_y + 38],
        radius=5,
        fill=st_bg,
        outline=st_fg,
        width=2,
    )
    draw_clipped_text(
        draw,
        (right_x - st_w + 10, cursor_y + 10),
        views["status_label"],
        _load_font("sans_bold", 15),
        st_fg,
        st_w - 20,
        align="center",
    )

    draw_clipped_text(
        draw,
        (left_x, cursor_y - 2),
        f"{record.record}  //  {record.system}",
        _load_font("mono_bold", 26),
        fg,
        usable_w - st_w - 24,
    )
    draw_clipped_text(
        draw, (left_x, cursor_y + 36), views["subtitle"], _load_font("sans", 17), muted, usable_w
    )
    cursor_y += 76

    # 4 dark KPI telemetry tiles
    gap = 18
    kw = (usable_w - 3 * gap) // 4
    for idx, (kl, kv, ks) in enumerate(views["kpis"][:4]):
        kx = left_x + idx * (kw + gap)
        draw.rounded_rectangle(
            [kx, cursor_y, kx + kw, cursor_y + 104], radius=6, fill=card, outline=border
        )
        draw.rectangle([kx + 1, cursor_y + 1, kx + kw - 1, cursor_y + 5], fill=accent)
        draw_clipped_text(
            draw, (kx + 18, cursor_y + 16), kl, _load_font("sans_bold", 12), muted, kw - 36
        )
        draw_clipped_text(
            draw, (kx + 18, cursor_y + 38), kv, _load_font("mono_bold", 22), fg, kw - 36
        )
        draw_clipped_text(
            draw, (kx + 18, cursor_y + 72), ks, _load_font("sans", 14), muted, kw - 36
        )
    cursor_y += 124

    # Compact metadata strip
    draw.rounded_rectangle(
        [left_x, cursor_y, right_x, cursor_y + 150], radius=6, fill=card, outline=border
    )
    cw = (usable_w - 40) // 4
    for idx, (mk, mv) in enumerate(views["meta_pairs"][:8]):
        cx = left_x + 20 + (idx % 4) * cw
        cy = cursor_y + 18 + (idx // 4) * 62
        draw_clipped_text(draw, (cx, cy), mk.upper(), _load_font("sans_bold", 12), accent, cw - 16)
        draw_clipped_text(draw, (cx, cy + 20), mv, _load_font("mono", 15), fg, cw - 16)
    cursor_y += 170

    _draw_attribute_table(
        draw,
        left_x,
        cursor_y,
        right_x,
        CONTENT_BOTTOM - 20,
        views,
        card_bg=card,
        header_bg=card_hdr,
        stripe_bg=stripe,
        border_col=border,
        text_primary=fg,
        text_muted=muted,
        accent=accent,
        accent_soft=accent_soft,
        dark_mode=True,
    )
    return _apply_watermark_and_footer(
        img, record, plan, footer_bg=(11, 15, 22), footer_text_col=muted
    )


def _render_sidebar_workspace(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    theme: PngThemeSpec,
    views: dict[str, Any],
) -> Image.Image:
    """Editorial workspace for Tavistock HR, Ledgerline ERP, Brightquill, and Design Mockup."""
    img = Image.new("RGB", (CANVAS_WIDTH, CANVAS_HEIGHT), theme.canvas_bg)
    draw = ImageDraw.Draw(img)
    _draw_browser_top_bar(draw, theme, record, plan, brand)

    draw.rectangle([0, CONTENT_TOP, SIDEBAR_WIDTH, CONTENT_BOTTOM], fill=theme.sidebar_bg)
    draw.line(
        [SIDEBAR_WIDTH - 1, CONTENT_TOP, SIDEBAR_WIDTH - 1, CONTENT_BOTTOM], fill=theme.card_border
    )

    is_j2 = brand.slug == "j2"
    logo_bg = (253, 254, 255) if is_j2 else (16, 20, 25)
    draw.rounded_rectangle(
        [18, 106, SIDEBAR_WIDTH - 18, 206], radius=8, fill=logo_bg, outline=(60, 72, 92)
    )
    logo_img = _load_resized_logo(brand.logo_dark_path, 256, 78)
    img.paste(
        logo_img,
        (18 + (SIDEBAR_WIDTH - 36 - logo_img.width) // 2, 106 + (100 - logo_img.height) // 2),
        logo_img,
    )

    draw_clipped_text(
        draw, (22, 224), "WORKSPACE", _load_font("sans_bold", 12), theme.sidebar_muted, 276
    )
    draw_clipped_text(
        draw, (22, 242), theme.platform_title, _load_font("sans_bold", 16), theme.sidebar_text, 276
    )
    draw.line([20, 276, SIDEBAR_WIDTH - 20, 276], fill=(64, 75, 96))

    active_idx = select_active_nav_index(theme, record)
    ny = 294
    for idx, label in enumerate(theme.nav_items):
        if idx == active_idx:
            draw.rounded_rectangle(
                [14, ny, SIDEBAR_WIDTH - 14, ny + 44], radius=6, fill=theme.sidebar_active_bg
            )
            draw.rectangle([14, ny + 8, 19, ny + 36], fill=(255, 255, 255))
            draw_clipped_text(
                draw, (32, ny + 12), label, _load_font("sans_bold", 16), (255, 255, 255), 266
            )
        else:
            draw_clipped_text(
                draw, (32, ny + 12), label, _load_font("sans_medium", 16), theme.sidebar_muted, 266
            )
        ny += 52

    left_x, right_x = CONTENT_LEFT + 36, CANVAS_WIDTH - 36
    usable_w = right_x - left_x
    cursor_y = _draw_canon_banner_band(
        draw, left_x, right_x, plan, is_design_mockup=theme.is_design_mockup
    )

    st_fg, st_bg = _status_colors(views["status_label"], views["has_exceptions"], plan.canon.state)
    st_w = min(
        380, max(180, measure_text(_load_font("sans_bold", 14), views["status_label"])[0] + 38)
    )
    st_x = right_x - st_w
    draw.rounded_rectangle(
        [st_x, cursor_y, right_x, cursor_y + 38], radius=6, fill=st_bg, outline=st_fg, width=2
    )
    draw_clipped_text(
        draw,
        (st_x + 10, cursor_y + 10),
        views["status_label"],
        _load_font("sans_bold", 14),
        st_fg,
        st_w - 20,
        align="center",
    )

    title_max_w = st_x - left_x - 24
    if views["integration_badge"]:
        int_txt = sanitize_text(views["integration_badge"])
        int_w = min(460, max(180, measure_text(_load_font("sans_bold", 14), int_txt)[0] + 30))
        int_x = st_x - int_w - 14
        title_max_w = int_x - left_x - 20
        draw.rounded_rectangle(
            [int_x, cursor_y, int_x + int_w, cursor_y + 38],
            radius=6,
            fill=theme.accent_soft_rgb,
            outline=theme.accent_rgb,
        )
        draw_clipped_text(
            draw,
            (int_x + 10, cursor_y + 10),
            int_txt,
            _load_font("sans_bold", 14),
            theme.accent_rgb,
            int_w - 20,
            align="center",
        )

    draw_clipped_text(
        draw,
        (left_x, cursor_y - 2),
        record.record,
        _load_font("sans_bold", 30),
        theme.text_primary,
        title_max_w,
    )
    draw_clipped_text(
        draw,
        (left_x, cursor_y + 38),
        views["subtitle"],
        _load_font("sans", 17),
        theme.text_muted,
        usable_w,
    )
    cursor_y += 78

    # KPI Row
    gap = 18
    kw = (usable_w - 3 * gap) // 4
    for idx, (kl, kv, ks) in enumerate(views["kpis"][:4]):
        kx = left_x + idx * (kw + gap)
        draw.rounded_rectangle(
            [kx, cursor_y, kx + kw, cursor_y + 104],
            radius=6,
            fill=theme.card_bg,
            outline=theme.card_border,
        )
        draw.rectangle([kx + 1, cursor_y + 14, kx + 5, cursor_y + 90], fill=theme.accent_rgb)
        draw_clipped_text(
            draw,
            (kx + 18, cursor_y + 12),
            kl,
            _load_font("sans_bold", 12),
            theme.text_muted,
            kw - 32,
        )
        draw_clipped_text(
            draw,
            (kx + 18, cursor_y + 34),
            kv,
            _load_font("sans_bold", 22),
            theme.text_primary,
            kw - 32,
        )
        draw_clipped_text(
            draw, (kx + 18, cursor_y + 70), ks, _load_font("sans", 14), theme.text_muted, kw - 32
        )
    cursor_y += 124

    # Metadata Grid
    meta_pairs = views["meta_pairs"]
    meta_rows = max(1, (len(meta_pairs) + 2) // 3)
    meta_h = 48 + meta_rows * 48 + 14
    draw.rounded_rectangle(
        [left_x, cursor_y, right_x, cursor_y + meta_h],
        radius=6,
        fill=theme.card_bg,
        outline=theme.card_border,
    )
    draw.rectangle(
        [left_x + 1, cursor_y + 1, right_x - 1, cursor_y + 42], fill=theme.table_header_bg
    )
    draw.line([left_x, cursor_y + 42, right_x, cursor_y + 42], fill=theme.card_border)
    draw_clipped_text(
        draw,
        (left_x + 20, cursor_y + 11),
        "Control & Record Details",
        _load_font("sans_bold", 17),
        theme.text_primary,
        usable_w - 40,
    )
    col_w = (usable_w - 40) // 3
    for idx, (mk, mv) in enumerate(meta_pairs):
        cx = left_x + 20 + (idx % 3) * col_w
        cy = cursor_y + 52 + (idx // 3) * 48
        draw_clipped_text(
            draw, (cx, cy), mk.upper(), _load_font("sans_bold", 12), theme.text_muted, col_w - 18
        )
        draw_clipped_text(
            draw, (cx, cy + 18), mv, _load_font("mono", 15), theme.text_primary, col_w - 18
        )
    cursor_y += meta_h + 20

    _draw_attribute_table(
        draw,
        left_x,
        cursor_y,
        right_x,
        CONTENT_BOTTOM - 18,
        views,
        card_bg=theme.card_bg,
        header_bg=theme.table_header_bg,
        stripe_bg=theme.table_stripe_bg,
        border_col=theme.card_border,
        text_primary=theme.text_primary,
        text_muted=theme.text_muted,
        accent=theme.accent_rgb,
        accent_soft=theme.accent_soft_rgb,
    )
    return _apply_watermark_and_footer(
        img,
        record,
        plan,
        footer_bg=theme.chrome_bg,
        footer_text_col=theme.chrome_text,
        is_design_mockup=theme.is_design_mockup,
    )


def render_png(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Render a deterministic 2400x1500 RGB PNG using physical templates or vendor UI layouts."""
    theme = get_theme_for_plan(plan)

    physical = _PHYSICAL_TEMPLATE_MAP.get(record.system)
    if (
        physical is not None
        and not theme.is_design_mockup
        and (TEMPLATES_DIR / physical[0]).is_file()
    ):
        img = _render_physical_template(record, plan, brand, physical[0], physical[1])
    else:
        views = _extract_payload_views(record, plan, theme)
        if theme.ui_vendor == "keystave_endpoint":
            img = _render_top_nav_console(
                record, plan, brand, theme, views, show_compliance_bar=True
            )
        elif theme.ui_vendor == "keystave_identity":
            img = _render_top_nav_console(
                record, plan, brand, theme, views, show_compliance_bar=False
            )
        elif theme.ui_vendor in {"secops_telemetry", "recovery_ops"}:
            img = _render_dark_soc_console(record, plan, brand, theme, views)
        else:
            img = _render_sidebar_workspace(record, plan, brand, theme, views)

    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=6, optimize=False)
    atomic_write_bytes(output_path, buf.getvalue())
