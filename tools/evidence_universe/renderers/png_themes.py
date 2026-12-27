"""Theme definitions and platform URL/navigation helpers for 2x Retina PNG UI screenshots."""

from __future__ import annotations

import re
from dataclasses import dataclass

from tools.evidence_universe.models import RenderPlan, SourceRecord


@dataclass(frozen=True)
class PngThemeSpec:
    ui_vendor: str
    template_family: str
    platform_title: str
    host: str
    base_path: str
    chrome_bg: tuple[int, int, int]
    chrome_text: tuple[int, int, int]
    url_bg: tuple[int, int, int]
    sidebar_bg: tuple[int, int, int]
    sidebar_text: tuple[int, int, int]
    sidebar_muted: tuple[int, int, int]
    sidebar_active_bg: tuple[int, int, int]
    canvas_bg: tuple[int, int, int]
    card_bg: tuple[int, int, int]
    card_border: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    accent_soft_rgb: tuple[int, int, int]
    text_primary: tuple[int, int, int]
    text_muted: tuple[int, int, int]
    table_header_bg: tuple[int, int, int]
    table_stripe_bg: tuple[int, int, int]
    nav_items: tuple[str, ...]
    is_design_mockup: bool = False


PNG_THEMES: dict[str, PngThemeSpec] = {
    "keystave_identity": PngThemeSpec(
        ui_vendor="keystave_identity",
        template_family="png_keystave_identity",
        platform_title="Keystave Identity Console",
        host="iam.keystave.sableharbor.invalid",
        base_path="/admin",
        chrome_bg=(20, 27, 45),
        chrome_text=(235, 240, 248),
        url_bg=(32, 42, 68),
        sidebar_bg=(24, 32, 54),
        sidebar_text=(236, 241, 249),
        sidebar_muted=(156, 170, 196),
        sidebar_active_bg=(48, 66, 112),
        canvas_bg=(243, 246, 251),
        card_bg=(255, 255, 255),
        card_border=(214, 222, 235),
        accent_rgb=(51, 86, 178),
        accent_soft_rgb=(233, 239, 252),
        text_primary=(19, 27, 46),
        text_muted=(86, 99, 122),
        table_header_bg=(236, 241, 249),
        table_stripe_bg=(249, 251, 254),
        nav_items=(
            "Account Directory",
            "Applications & SSO",
            "Sessions & API Tokens",
            "Access Requests",
            "Periodic Reviews",
            "Service Identities",
            "Role & Duty Policies",
        ),
    ),
    "keystave_endpoint": PngThemeSpec(
        ui_vendor="keystave_endpoint",
        template_family="png_keystave_endpoint",
        platform_title="Keystave Endpoint Management",
        host="uem.keystave.sableharbor.invalid",
        base_path="/console",
        chrome_bg=(16, 36, 44),
        chrome_text=(232, 245, 247),
        url_bg=(25, 54, 66),
        sidebar_bg=(19, 44, 54),
        sidebar_text=(234, 245, 247),
        sidebar_muted=(148, 182, 192),
        sidebar_active_bg=(27, 86, 102),
        canvas_bg=(242, 247, 248),
        card_bg=(255, 255, 255),
        card_border=(209, 224, 228),
        accent_rgb=(13, 124, 140),
        accent_soft_rgb=(225, 246, 248),
        text_primary=(17, 34, 41),
        text_muted=(82, 105, 114),
        table_header_bg=(233, 243, 245),
        table_stripe_bg=(248, 252, 253),
        nav_items=(
            "Fleet Compliance",
            "MDM Enrollments",
            "OS Patch Posture",
            "Remote Actions",
            "Device Inventory",
            "Policy Profiles",
        ),
    ),
    "tavistock_hr": PngThemeSpec(
        ui_vendor="tavistock_hr",
        template_family="png_tavistock_hr",
        platform_title="Tavistock Payroll & HR Portal",
        host="hr.tavistock.sableharbor.invalid",
        base_path="/portal",
        chrome_bg=(44, 24, 38),
        chrome_text=(248, 239, 244),
        url_bg=(66, 36, 56),
        sidebar_bg=(52, 28, 44),
        sidebar_text=(247, 239, 244),
        sidebar_muted=(194, 165, 182),
        sidebar_active_bg=(110, 48, 82),
        canvas_bg=(249, 246, 247),
        card_bg=(255, 255, 255),
        card_border=(229, 217, 223),
        accent_rgb=(140, 49, 91),
        accent_soft_rgb=(249, 233, 240),
        text_primary=(38, 20, 31),
        text_muted=(107, 84, 97),
        table_header_bg=(245, 236, 241),
        table_stripe_bg=(252, 249, 251),
        nav_items=(
            "New Hire Onboarding",
            "Separations & Offboarding",
            "Compensation Cycles",
            "Background Screening",
            "Credentials & Licenses",
            "Leave & Accommodations",
        ),
    ),
    "secops_telemetry": PngThemeSpec(
        ui_vendor="secops_telemetry",
        template_family="png_secops_telemetry",
        platform_title="Sable Harbor SecOps & Config Console",
        host="secops.internal.sableharbor.invalid",
        base_path="/console",
        chrome_bg=(17, 21, 28),
        chrome_text=(228, 235, 245),
        url_bg=(28, 35, 48),
        sidebar_bg=(22, 27, 37),
        sidebar_text=(229, 236, 245),
        sidebar_muted=(143, 158, 179),
        sidebar_active_bg=(37, 68, 96),
        canvas_bg=(241, 244, 249),
        card_bg=(255, 255, 255),
        card_border=(210, 218, 229),
        accent_rgb=(23, 105, 170),
        accent_soft_rgb=(227, 240, 252),
        text_primary=(17, 24, 39),
        text_muted=(84, 97, 117),
        table_header_bg=(233, 239, 246),
        table_stripe_bg=(248, 250, 253),
        nav_items=(
            "Telemetry & Coverage",
            "Vulnerability Scans",
            "Configuration Baselines",
            "Boundary Decisions",
            "Security Incidents",
            "Transfer & Component Audits",
        ),
    ),
    "ledgerline_erp": PngThemeSpec(
        ui_vendor="ledgerline_erp",
        template_family="png_ledgerline_erp",
        platform_title="Ledgerline Cloud ERP",
        host="erp.ledgerline.sableharbor.invalid",
        base_path="/app",
        chrome_bg=(20, 42, 34),
        chrome_text=(235, 245, 240),
        url_bg=(31, 61, 50),
        sidebar_bg=(24, 50, 40),
        sidebar_text=(236, 246, 241),
        sidebar_muted=(154, 184, 171),
        sidebar_active_bg=(41, 92, 72),
        canvas_bg=(243, 247, 245),
        card_bg=(255, 255, 255),
        card_border=(212, 225, 219),
        accent_rgb=(35, 110, 79),
        accent_soft_rgb=(227, 244, 236),
        text_primary=(18, 36, 29),
        text_muted=(83, 107, 97),
        table_header_bg=(234, 242, 238),
        table_stripe_bg=(249, 252, 250),
        nav_items=(
            "Vendor Master",
            "Carrier Master",
            "Customer Master",
            "CRM Opportunities",
            "Support & Case Queue",
            "MDM Change Control",
        ),
    ),
    "brightquill_admin": PngThemeSpec(
        ui_vendor="brightquill_admin",
        template_family="png_brightquill_admin",
        platform_title="Brightquill Workspace Admin",
        host="admin.brightquill.sableharbor.invalid",
        base_path="/workspace",
        chrome_bg=(22, 37, 66),
        chrome_text=(236, 243, 252),
        url_bg=(34, 56, 98),
        sidebar_bg=(27, 45, 79),
        sidebar_text=(238, 244, 252),
        sidebar_muted=(161, 181, 214),
        sidebar_active_bg=(45, 84, 150),
        canvas_bg=(244, 247, 252),
        card_bg=(255, 255, 255),
        card_border=(214, 223, 239),
        accent_rgb=(37, 99, 205),
        accent_soft_rgb=(229, 239, 254),
        text_primary=(18, 31, 56),
        text_muted=(87, 102, 130),
        table_header_bg=(235, 241, 250),
        table_stripe_bg=(249, 251, 255),
        nav_items=(
            "Tenant Configuration",
            "Mailbox Register",
            "Calendar Series",
            "Coverage & Delegates",
            "Legal Hold & Productions",
        ),
    ),
    "recovery_ops": PngThemeSpec(
        ui_vendor="recovery_ops",
        template_family="png_recovery_ops",
        platform_title="RecoveryOps & Change Control",
        host="recovery.ops.sableharbor.invalid",
        base_path="/console",
        chrome_bg=(34, 38, 46),
        chrome_text=(241, 243, 247),
        url_bg=(50, 56, 68),
        sidebar_bg=(40, 45, 55),
        sidebar_text=(240, 242, 246),
        sidebar_muted=(169, 176, 189),
        sidebar_active_bg=(130, 82, 24),
        canvas_bg=(246, 246, 248),
        card_bg=(255, 255, 255),
        card_border=(220, 222, 228),
        accent_rgb=(180, 95, 16),
        accent_soft_rgb=(253, 242, 226),
        text_primary=(28, 31, 38),
        text_muted=(96, 101, 112),
        table_header_bg=(239, 240, 244),
        table_stripe_bg=(250, 250, 252),
        nav_items=(
            "Runtime Definitions",
            "Backup & Monitor Health",
            "Failure Tickets",
            "Change Orders (ENG-005)",
            "DR Test Plans & Results",
        ),
    ),
    "facility_acs": PngThemeSpec(
        ui_vendor="facility_acs",
        template_family="png_facility_acs",
        platform_title="Physical Security & Facility ACS",
        host="acs.facilities.sableharbor.invalid",
        base_path="/portal",
        chrome_bg=(30, 34, 32),
        chrome_text=(238, 243, 240),
        url_bg=(45, 52, 48),
        sidebar_bg=(35, 41, 38),
        sidebar_text=(238, 243, 240),
        sidebar_muted=(165, 176, 170),
        sidebar_active_bg=(49, 95, 77),
        canvas_bg=(244, 246, 245),
        card_bg=(255, 255, 255),
        card_border=(216, 223, 219),
        accent_rgb=(49, 95, 77),
        accent_soft_rgb=(229, 241, 236),
        text_primary=(24, 30, 27),
        text_muted=(90, 102, 96),
        table_header_bg=(235, 240, 238),
        table_stripe_bg=(249, 251, 250),
        nav_items=(
            "Badge Requests",
            "Active Credentials",
            "Badge Access Reviews",
            "Deactivations",
            "After-Hours Exceptions",
            "Facilities Work Tickets",
        ),
    ),
    "vendor_design_mockup": PngThemeSpec(
        ui_vendor="vendor_design_mockup",
        template_family="png_vendor_design_mockup",
        platform_title="Sept 2026 Architecture Mockup (DESIGN_ONLY)",
        host="design-ref.target.sableharbor.invalid",
        base_path="/mockup",
        chrome_bg=(69, 18, 18),
        chrome_text=(254, 242, 242),
        url_bg=(102, 27, 27),
        sidebar_bg=(56, 22, 22),
        sidebar_text=(253, 236, 236),
        sidebar_muted=(218, 175, 175),
        sidebar_active_bg=(153, 27, 27),
        canvas_bg=(253, 248, 247),
        card_bg=(255, 255, 255),
        card_border=(235, 204, 204),
        accent_rgb=(185, 28, 28),
        accent_soft_rgb=(254, 226, 226),
        text_primary=(48, 16, 16),
        text_muted=(125, 74, 74),
        table_header_bg=(251, 235, 235),
        table_stripe_bg=(254, 249, 249),
        nav_items=(
            "Target Vendor Matrix",
            "Identity Lifecycle Spec",
            "Access Approval Flow",
            "Procurement Status",
            "2027 Runtime Divergence",
        ),
        is_design_mockup=True,
    ),
}

_SAFE_URL_SEG = re.compile(r"[^a-z0-9._-]+")


def get_theme_for_plan(plan: RenderPlan) -> PngThemeSpec:
    """Resolve the PngThemeSpec for a RenderPlan."""
    if plan.ui_vendor and plan.ui_vendor in PNG_THEMES:
        return PNG_THEMES[plan.ui_vendor]
    for theme in PNG_THEMES.values():
        if theme.template_family == plan.template_family:
            return theme
    return PNG_THEMES["secops_telemetry"]


def _vendor_host_slug(plan: RenderPlan, record: SourceRecord) -> str:
    target = (plan.canon.vendor_design_target or "").lower()
    if "okta" in target:
        return "okta"
    if "ibm security verify" in target:
        return "ibm-security-verify"
    if "successfactors" in target:
        return "sap-successfactors"
    if "maas360" in target:
        return "ibm-maas360"
    if "palo alto" in target or "cortex" in target or "prisma" in target:
        return "palo-alto-cortex"
    if isinstance(record.payload, dict):
        vd = record.payload.get("vendor_direction")
        if isinstance(vd, dict) and vd:
            first_val = " ".join(str(v).lower() for v in vd.values())
            if "okta" in first_val:
                return "okta"
            if "verify" in first_val:
                return "ibm-security-verify"
            if "successfactors" in first_val:
                return "sap-successfactors"
    return "sept2026-vendor"


def build_internal_url(theme: PngThemeSpec, record: SourceRecord, plan: RenderPlan) -> str:
    """Build deterministic internal ``.invalid`` HTTPS URL for the browser chrome."""
    host = theme.host
    if theme.is_design_mockup:
        vendor_slug = _vendor_host_slug(plan, record)
        host = f"design-ref.{vendor_slug}.sableharbor.invalid"
    sys_slug = _SAFE_URL_SEG.sub("-", record.system.lower()).strip("-") or "records"
    rec_slug = _SAFE_URL_SEG.sub("-", record.record.lower()).strip("-") or "item"
    return f"https://{host}{theme.base_path}/{sys_slug}/{rec_slug}?v={record.version}"


def select_active_nav_index(theme: PngThemeSpec, record: SourceRecord) -> int:
    """Select the active left-sidebar navigation index matching the source system."""
    sys_lower = record.system.lower()
    if theme.ui_vendor == "keystave_identity":
        if "application" in sys_lower:
            return 1
        if "session" in sys_lower or "token" in sys_lower:
            return 2
        if "request" in sys_lower or "approval" in sys_lower:
            return 3
        if "review" in sys_lower:
            return 4
        if "service" in sys_lower or "nonhuman" in sys_lower:
            return 5
        if "duty" in sys_lower or "critical_role" in sys_lower:
            return 6
        return 0
    if theme.ui_vendor == "keystave_endpoint":
        if "enrollment" in sys_lower:
            return 1
        if "patch" in sys_lower:
            return 2
        if "remote_action" in sys_lower:
            return 3
        if "inventory" in sys_lower:
            return 4
        return 0
    if theme.ui_vendor == "tavistock_hr":
        if "separation" in sys_lower:
            return 1
        if "compensation" in sys_lower:
            return 2
        if "background" in sys_lower:
            return 3
        if "credential" in sys_lower or "license" in sys_lower or "driver" in sys_lower:
            return 4
        if "leave" in sys_lower or "accommodation" in sys_lower:
            return 5
        return 0
    if theme.ui_vendor == "secops_telemetry":
        if "vuln" in sys_lower or "sec003" in sys_lower:
            return 1
        if "configuration" in sys_lower:
            return 2
        if "sec005" in sys_lower:
            return 3
        if "incident" in sys_lower:
            return 4
        if "sec001" in sys_lower:
            return 5
        return 0
    if theme.ui_vendor == "ledgerline_erp":
        if "carrier" in sys_lower:
            return 1
        if "customer" in sys_lower:
            return 2
        if "crm" in sys_lower or "opportunity" in sys_lower:
            return 3
        if "support" in sys_lower:
            return 4
        if "mdm" in sys_lower or "identity-resolution" in sys_lower:
            return 5
        return 0
    if theme.ui_vendor == "brightquill_admin":
        if "mailbox" in sys_lower:
            return 1
        if "calendar" in sys_lower:
            return 2
        if "coverage" in sys_lower:
            return 3
        return 0
    if theme.ui_vendor == "recovery_ops":
        if "monitor" in sys_lower:
            return 1
        if "failure" in sys_lower:
            return 2
        if "change" in sys_lower or "eng005" in sys_lower:
            return 3
        if "dr_test" in sys_lower or "resilience" in sys_lower:
            return 4
        return 0
    if theme.ui_vendor == "facility_acs":
        if "credential" in sys_lower or "reissue" in sys_lower or "badge_lifecycle" in sys_lower:
            return 1
        if "review" in sys_lower:
            return 2
        if "deactivation" in sys_lower or "removal" in sys_lower:
            return 3
        if "after_hours" in sys_lower:
            return 4
        if "facilities-history" in sys_lower or "visitor" in sys_lower:
            return 5
        return 0
    if theme.ui_vendor == "vendor_design_mockup":
        if "identity_events" in sys_lower:
            return 1
        if "access_approvals" in sys_lower:
            return 2
        return 0
    return 0
