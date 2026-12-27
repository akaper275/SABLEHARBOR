"""Subsidiary brand palette and official ``assets/brand/`` PNG registry."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from tools.evidence_universe.models import BrandSpec, SourceRecord

BRAND_SPECS: dict[str, BrandSpec] = {
    "sable-harbor": BrandSpec(
        slug="sable-harbor",
        display_name="Sable Harbor (Master)",
        primary_hex="#1E3A5F",
        accent_hex="#C45124",
        paper_hex="#F7F5F0",
        dark_hex="#101E2E",
        logo_light_path="assets/brand/logos/sable-harbor__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/sable-harbor__reverse-horizontal.png",
        mark_path="assets/brand/logos/sable-harbor__mark.png",
    ),
    "pale-sun": BrandSpec(
        slug="pale-sun",
        display_name="Pale Sun",
        primary_hex="#6B4C11",
        accent_hex="#C38B1F",
        paper_hex="#FAF7EF",
        dark_hex="#231A09",
        logo_light_path="assets/brand/logos/pale_sun__canonical.png",
        logo_dark_path="assets/brand/logos/pale-sun__reverse-horizontal.png",
        mark_path="assets/brand/logos/pale-sun__mark.png",
    ),
    "red-wash-pale-sun": BrandSpec(
        slug="red-wash-pale-sun",
        display_name="Red Wash / Pale Sun",
        primary_hex="#6E2B19",
        accent_hex="#B94C2C",
        paper_hex="#FAF4F1",
        dark_hex="#28110B",
        logo_light_path="assets/brand/logos/red_wash__canonical.png",
        logo_dark_path="assets/brand/logos/red-wash-pale-sun__reverse-horizontal.png",
        mark_path="assets/brand/logos/red-wash-pale-sun__mark.png",
    ),
    "american-resource-utility": BrandSpec(
        slug="american-resource-utility",
        display_name="American Resource Utility",
        primary_hex="#1F4236",
        accent_hex="#315F4D",
        paper_hex="#F3F7F5",
        dark_hex="#0F231C",
        logo_light_path="assets/brand/industrial_sources/aru/aru_primary_centered_chat_asset.png",
        logo_dark_path="assets/brand/logos/american-resource-utility__reverse-horizontal.png",
        mark_path="assets/brand/logos/american-resource-utility__mark.png",
    ),
    "blood-sweat-and-tears-railway": BrandSpec(
        slug="blood-sweat-and-tears-railway",
        display_name="Blood, Sweat & Tears Railway",
        primary_hex="#5A1311",
        accent_hex="#7B1B18",
        paper_hex="#FAF3F3",
        dark_hex="#240807",
        logo_light_path="assets/brand/industrial_sources/bst/bst_railway_primary_chat_asset.png",
        logo_dark_path="assets/brand/logos/blood-sweat-and-tears-railway__reverse-horizontal.png",
        mark_path="assets/brand/logos/blood-sweat-and-tears-railway__mark.png",
    ),
    "atlas-meridian": BrandSpec(
        slug="atlas-meridian",
        display_name="Atlas Meridian",
        primary_hex="#1D4B68",
        accent_hex="#2E6F96",
        paper_hex="#F2F7FA",
        dark_hex="#0E2636",
        logo_light_path="assets/brand/logos/atlas-meridian__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/atlas-meridian__reverse-horizontal.png",
        mark_path="assets/brand/logos/atlas-meridian__mark.png",
    ),
    "foundry-field": BrandSpec(
        slug="foundry-field",
        display_name="Foundry Field",
        primary_hex="#1F4236",
        accent_hex="#315F4D",
        paper_hex="#F3F7F5",
        dark_hex="#10241D",
        logo_light_path="assets/brand/logos/foundry-field__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/foundry-field__reverse-horizontal.png",
        mark_path="assets/brand/logos/foundry-field__mark.png",
    ),
    "project-cradle": BrandSpec(
        slug="project-cradle",
        display_name="Project Cradle",
        primary_hex="#7B3114",
        accent_hex="#C45124",
        paper_hex="#FAF4F1",
        dark_hex="#2B1208",
        logo_light_path="assets/brand/logos/project-cradle__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/project-cradle__reverse-horizontal.png",
        mark_path="assets/brand/logos/project-cradle__mark.png",
    ),
    "willow": BrandSpec(
        slug="willow",
        display_name="Willow",
        primary_hex="#23483A",
        accent_hex="#315F4D",
        paper_hex="#F4F8F6",
        dark_hex="#11241D",
        logo_light_path="assets/brand/logos/willow__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/willow__reverse-horizontal.png",
        mark_path="assets/brand/logos/willow__mark.png",
    ),
    "advisory": BrandSpec(
        slug="advisory",
        display_name="Sable Harbor Advisory",
        primary_hex="#2C4A6B",
        accent_hex="#456C98",
        paper_hex="#F3F6FA",
        dark_hex="#142334",
        logo_light_path="assets/brand/logos/advisory__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/advisory__reverse-horizontal.png",
        mark_path="assets/brand/logos/advisory__mark.png",
    ),
    "j2": BrandSpec(
        slug="j2",
        display_name="J2 — Judgment & Junction",
        primary_hex="#7A0B0A",
        accent_hex="#BE0E0C",
        paper_hex="#FAF4F4",
        dark_hex="#240707",
        logo_light_path="assets/brand/logos/j2__primary-horizontal.png",
        logo_dark_path="assets/brand/logos/j2__primary-horizontal.png",
        mark_path="assets/brand/logos/j2__mark.png",
    ),
}

COUNTERPARTY_LOGOS: dict[str, str] = {
    "northstar-minerals": "assets/brand/logos/northstar-minerals__primary-horizontal.png",
    "demotte-reclamation-services": (
        "assets/brand/logos/demotte-reclamation-services__primary-horizontal.png"
    ),
    "kelly-gang-mining": "assets/brand/logos/kelly-gang-mining__stacked.png",
}


def verify_brand_assets(repo_root: Path = Path(".")) -> list[str]:
    """Return missing asset paths if any BrandSpec or counterparty logo does not exist on disk."""
    missing: list[str] = []
    for spec in BRAND_SPECS.values():
        for rel in (spec.logo_light_path, spec.logo_dark_path, spec.mark_path):
            if not (repo_root / rel).is_file():
                missing.append(rel)
    for rel in COUNTERPARTY_LOGOS.values():
        if not (repo_root / rel).is_file():
            missing.append(rel)
    return sorted(set(missing))


def _extract_field_values(payload: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if not isinstance(payload, dict):
        return out
    containers: list[dict[str, Any]] = [payload]
    detail = payload.get("detail")
    if isinstance(detail, dict):
        containers.append(detail)
    for container in containers:
        for key in (
            "entity",
            "entity_id",
            "contracting_entity",
            "operating_entity",
            "company_code",
            "segment",
            "business_line",
            "site_id",
            "facility_id",
            "subject",
            "description",
            "cost_center",
            "file_name",
        ):
            val = container.get(key)
            if isinstance(val, str) and val.strip() and key not in out:
                out[key] = val.strip()
    return out


def _serialized_context(record: SourceRecord) -> str:
    if isinstance(record.payload, (dict, list)):
        return json.dumps(record.payload, sort_keys=True)
    if isinstance(record.payload, str):
        return record.payload
    return ""


def resolve_brand(record: SourceRecord) -> BrandSpec:
    """Resolve official Sable Harbor or subsidiary BrandSpec for a source record."""
    sys_lower = record.system.lower()
    rec_upper = record.record.upper()
    fields = _extract_field_values(record.payload)
    entity = (
        fields.get("entity")
        or fields.get("entity_id")
        or fields.get("contracting_entity")
        or fields.get("operating_entity")
        or fields.get("company_code")
        or ""
    ).upper()
    segment = (fields.get("segment") or fields.get("business_line") or "").upper()
    site_id = (fields.get("site_id") or fields.get("facility_id") or "").upper()
    subject_desc = f"{fields.get('subject', '')} {fields.get('description', '')}".upper()
    file_name = fields.get("file_name", "").upper()
    cost_center = fields.get("cost_center", "").upper()

    # pbc-history* MUST resolve by entity/content and NEVER use J2 (assets/brand/README.md).
    if sys_lower.startswith("pbc-history"):
        pbc_text = f"{subject_desc} {file_name}"
        if (
            entity == "RWH"
            or "RED WASH" in pbc_text
            or "RED_WASH" in pbc_text
            or re.search(r"(?<![A-Z0-9])RWH(?![A-Z0-9])", file_name)
        ):
            return BRAND_SPECS["red-wash-pale-sun"]
        if (
            entity == "PS"
            or "PALE SUN" in pbc_text
            or "PALE_SUN" in pbc_text
            or re.search(r"(?<![A-Z0-9])PS(?![A-Z0-9])", file_name)
        ):
            return BRAND_SPECS["pale-sun"]
        if (
            entity == "BST"
            or "BS&T" in pbc_text
            or "RAIL" in subject_desc
            or file_name.startswith(("BST_", "BST-"))
            or re.search(r"(?<![A-Z0-9])BST(?![A-Z0-9])", file_name)
        ):
            return BRAND_SPECS["blood-sweat-and-tears-railway"]
        if (
            entity == "ARU"
            or "ARU" in pbc_text
            or file_name.startswith(("ARU_", "ARU-"))
            or re.search(r"(?<![A-Z0-9])ARU(?![A-Z0-9])", file_name)
        ):
            return BRAND_SPECS["american-resource-utility"]
        return BRAND_SPECS["sable-harbor"]

    # 1. Strict J2 / Alexandria / internal assurance oversight scoping
    if (
        any(
            tok in sys_lower
            for tok in ("j2", "alexandria", "assuranceops", "ass001002", "assurance.")
        )
        or "J2" in rec_upper
        or "ALEXANDRIA" in subject_desc
    ):
        return BRAND_SPECS["j2"]

    # 2. Red Wash / Pale Sun (check Red Wash before generic Pale Sun)
    if (
        entity == "RWH"
        or "RED_WASH" in site_id
        or "RED-WASH" in site_id
        or site_id.startswith("RW-")
        or site_id == "RW"
        or "RED_WASH" in rec_upper
        or "RED-WASH" in rec_upper
        or "RW-" in rec_upper
        or "RED WASH" in subject_desc
    ):
        return BRAND_SPECS["red-wash-pale-sun"]

    # 3. Pale Sun
    if (
        entity == "PS"
        or segment == "PALE_SUN"
        or "SH-PS-" in rec_upper
        or "PALE SUN" in subject_desc
    ):
        return BRAND_SPECS["pale-sun"]

    # 4. Blood, Sweat & Tears Railway (check before generic ARU)
    if (
        entity == "BST"
        or segment == "BST"
        or "rail_waybill" in sys_lower
        or "fra_" in sys_lower
        or "BST-" in rec_upper
        or "HALLORANN" in subject_desc
        or "BRANNOCK" in subject_desc
    ):
        return BRAND_SPECS["blood-sweat-and-tears-railway"]

    # 5. American Resource Utility
    if (
        entity == "ARU"
        or segment in {"ARU", "ARU_BST", "TRUCKING", "TERMINALS", "WAREHOUSE", "DELIVERY"}
        or "SH-IND-FAC-ARU" in rec_upper
        or "SH-IND-FAC-ARU" in site_id
        or "SH-IND-FAC-TAY" in rec_upper
        or "SH-IND-FAC-TAY" in site_id
        or "SH-IND-FAC-RAW" in rec_upper
        or "SH-IND-FAC-RAW" in site_id
        or "ARU-" in rec_upper
        or "ARU" in subject_desc
    ):
        return BRAND_SPECS["american-resource-utility"]

    # 6. Atlas Meridian
    if (
        segment == "ATLAS"
        or "CC-ATLAS" in cost_center
        or "ATLAS" in rec_upper
        or "ATLAS" in subject_desc
    ):
        return BRAND_SPECS["atlas-meridian"]

    # 7. Foundry Field
    if (
        segment in {"FOUNDRY", "FOUNDRY_FIELD"}
        or "FND" in rec_upper
        or sys_lower.startswith(("prd.", "prdconcern.", "stagegate."))
        or "FOUNDRY" in subject_desc
    ):
        return BRAND_SPECS["foundry-field"]

    # 8. Project Cradle
    ctx_upper: str | None = None
    if (
        segment == "CRADLE"
        or "CRADLE" in rec_upper
        or "CRD" in rec_upper
        or "BED-" in rec_upper
        or "SH-IND-FAC-WAM" in rec_upper
    ):
        return BRAND_SPECS["project-cradle"]
    if any(
        tok in sys_lower
        for tok in ("environmental-history", "permitting-history", "cultural-history", "contract")
    ):
        ctx_upper = _serialized_context(record).upper()
        if any(
            tok in ctx_upper for tok in ("DEMOTTE", "KELLY-GANG", "KELLY GANG", "PROJECT CRADLE")
        ):
            return BRAND_SPECS["project-cradle"]

    # 9. Willow
    if (
        segment == "WILLOW"
        or "WILLOW" in rec_upper
        or "RND" in rec_upper
        or "KLEIN" in rec_upper
        or "WILLOW" in subject_desc
    ):
        return BRAND_SPECS["willow"]

    # 10. Sable Harbor Advisory (business line, not external audit pbc-history)
    if segment == "ADVISORY" or "ADV-" in rec_upper or "ADVISORY" in subject_desc:
        return BRAND_SPECS["advisory"]

    return BRAND_SPECS["sable-harbor"]
