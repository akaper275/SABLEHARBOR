"""Black-box tests for read-only intake, 948-system routing, and brand resolution."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest

from tests.evidence_universe.conftest import (
    REPO_ROOT,
    SOURCE_ROOT,
    build_source_record,
    call_all_brands,
    call_intake_loader,
    call_resolve_brand,
    call_route_record,
    find_entry,
    sha256_file,
)

# Prefixes that MUST map to explicit domain templates (never generic fallback).
DOMAIN_PREFIX_FAMILIES: dict[str, tuple[str, ...]] = {
    "legaloriginals.": ("pdf_legal_compliance_dossier", "eml_rfc5322_verbatim"),
    "leg001docket.": ("pdf_legal_compliance_dossier", "pdf_design_procurement_spec"),
    "legint.": ("pdf_legal_compliance_dossier",),
    "legprovision.": ("pdf_legal_compliance_dossier",),
    "addressabledocket.": ("pdf_legal_compliance_dossier",),
    "legalhold-history.": ("pdf_legal_compliance_dossier",),
    "contract-integrity-history.": ("pdf_legal_compliance_dossier", "pdf_lease_contract_abstract"),
    "phi_ba.": ("pdf_legal_compliance_dossier",),
    "privacyops.": ("pdf_privacy_data_governance",),
    "processing.": ("pdf_privacy_data_governance",),
    "dat002rights.": ("pdf_privacy_data_governance",),
    "dataset.": ("pdf_privacy_data_governance",),
    "common-dq.": ("pdf_privacy_data_governance",),
    "extraction.": ("pdf_privacy_data_governance",),
    "integrity.": ("pdf_privacy_data_governance",),
    "controlled_record.": ("pdf_privacy_data_governance",),
    "rec003.": ("pdf_privacy_data_governance",),
    "retention.": ("pdf_privacy_data_governance",),
    "assuranceops.": ("pdf_assurance_workpaper", "pdf_pbc_deficiency_letter"),
    "ass001002.": ("pdf_assurance_workpaper", "pdf_pbc_deficiency_letter"),
    "assurance.": ("pdf_assurance_workpaper", "pdf_pbc_deficiency_letter"),
    "prd.": ("pdf_product_stagegate_memo",),
    "prdconcern.": ("pdf_product_stagegate_memo",),
    "stagegate.": ("pdf_product_stagegate_memo",),
    "productsafety-history.": ("pdf_product_stagegate_memo",),
    "eth001conduct.": ("pdf_governance_memo", "pdf_policy_standard"),
    "eth003.": ("pdf_governance_memo", "pdf_policy_standard"),
    "eth004.": ("pdf_governance_memo", "pdf_policy_standard"),
    "ethics-history.": ("pdf_governance_memo", "pdf_policy_standard", "pdf_invoice_statement"),
    "govapp.": ("pdf_governance_memo",),
    "govoversight.": ("pdf_governance_memo",),
    "risk-history.": ("pdf_governance_memo",),
    "baseline-risk.": ("pdf_governance_memo", "pdf_pbc_deficiency_letter"),
}


def test_source_manifest_counts_and_invariants(source_manifest: dict[str, Any]) -> None:
    """Verify locked source delivery baseline counts prior to compiler execution."""
    records = source_manifest["records"]
    assert len(records) == 16689
    by_history = Counter(r["history_id"] for r in records)
    assert by_history == {"history-01": 8294, "history-02": 8395}

    by_media = Counter(r["media_type"] for r in records)
    assert by_media["application/json"] == 16671
    assert by_media["application/octet-stream"] == 12
    assert by_media["text/plain; charset=utf-8"] == 6

    unique_system_names = {r["system"] for r in records}
    unique_history_systems = {(r["history_id"], r["system"]) for r in records}
    assert len(unique_system_names) == 948
    assert len(unique_history_systems) == 1800
    assert len(source_manifest["snapshot"]["authored_extensions"]) == 24


def test_intake_loads_all_versions_and_preserves_source_immutability(
    source_manifest: dict[str, Any],
) -> None:
    """Read-only intake loads all 16,689 versions, 1,800 systems, and 24 extensions + base."""
    manifest_path = SOURCE_ROOT / "manifest.json"
    before_sha = sha256_file(manifest_path)

    loaded = call_intake_loader(SOURCE_ROOT, verify_source=True)
    assert len(loaded) == 16689

    by_history = Counter(rec.history_id for rec in loaded)
    assert by_history == {"history-01": 8294, "history-02": 8395}

    unique_systems = {(rec.history_id, rec.system) for rec in loaded}
    assert len(unique_systems) == 1800

    extensions = {rec.extension_id for rec in loaded}
    expected_extensions = {
        ext.get("id") or ext["extension_id"]
        for ext in source_manifest["snapshot"]["authored_extensions"]
    } | {"BASE-SNAPSHOT"}
    assert extensions == expected_extensions
    assert len(extensions) == 25

    # Source manifest and sample payloads remain byte-identical.
    assert sha256_file(manifest_path) == before_sha


def test_all_948_unique_systems_route_deterministically_without_catchall(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Every unique system name routes deterministically to an explicit domain template family."""
    first_by_system: dict[str, dict[str, Any]] = {}
    for entry in source_manifest["records"]:
        first_by_system.setdefault(entry["system"], entry)
    assert len(first_by_system) == 948

    for system_name in sorted(first_by_system):
        entry = first_by_system[system_name]
        rec = build_source_record(entry, source_manifest, provenance_index)
        plans_a = call_route_record(rec)
        plans_b = call_route_record(rec)
        assert plans_a == plans_b, f"Non-deterministic routing for {system_name}"
        assert len(plans_a) >= 1
        primary = plans_a[0]
        assert primary.fmt in {"pdf", "xlsx", "png", "eml", "log"}
        assert primary.template_family
        assert primary.brand_slug
        assert primary.control.control_code

        for prefix, allowed_families in DOMAIN_PREFIX_FAMILIES.items():
            if system_name.startswith(prefix):
                assert primary.template_family != "pdf_evidence_record_sheet", (
                    f"{system_name} fell through to generic catch-all pdf_evidence_record_sheet"
                )
                assert (
                    primary.template_family in allowed_families
                    or primary.template_family == "pdf_design_procurement_spec"
                    or primary.template_family == "pdf_pbc_deficiency_letter"
                ), f"{system_name} routed to unexpected family {primary.template_family}"


def test_binary_and_text_fixtures_route_safely_to_pdf_sheets(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """All 12 .bin and 6 .txt records route to PDF sheets and never crash or route to PNG."""
    bin_entries = [
        e for e in source_manifest["records"] if e["media_type"] == "application/octet-stream"
    ]
    txt_entries = [
        e for e in source_manifest["records"] if e["media_type"] == "text/plain; charset=utf-8"
    ]
    assert len(bin_entries) == 12
    assert len(txt_entries) == 6

    for entry in bin_entries:
        rec = build_source_record(entry, source_manifest, provenance_index)
        plans = call_route_record(rec)
        assert len(plans) == 1
        assert plans[0].fmt == "pdf"
        assert plans[0].template_family == "pdf_binary_object_sheet"

    for entry in txt_entries:
        rec = build_source_record(entry, source_manifest, provenance_index)
        plans = call_route_record(rec)
        assert len(plans) == 1
        assert plans[0].fmt == "pdf"
        assert plans[0].template_family == "pdf_text_fixture_sheet"


def test_journal_entry_and_produced_message_routing(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Verify journal_entry -> pdf_journal_voucher and produced_message -> dual .eml + .pdf."""
    je_entry = find_entry(
        source_manifest, history_id="history-01", system="finance-history.journal_entry"
    )
    je_rec = build_source_record(je_entry, source_manifest, provenance_index)
    je_plans = call_route_record(je_rec)
    assert len(je_plans) == 1
    assert je_plans[0].fmt == "pdf"
    assert je_plans[0].template_family == "pdf_journal_voucher"

    msg_entry = find_entry(
        source_manifest, history_id="history-01", system="collab-history.produced_message"
    )
    msg_rec = build_source_record(msg_entry, source_manifest, provenance_index)
    msg_plans = call_route_record(msg_rec)
    assert len(msg_plans) == 2
    by_fmt = {p.fmt: p for p in msg_plans}
    assert set(by_fmt.keys()) == {"eml", "pdf"}
    assert by_fmt["eml"].template_family == "eml_rfc5322_verbatim"
    assert by_fmt["pdf"].template_family == "pdf_email_production_printout"
    assert by_fmt["eml"].artifact_id != by_fmt["pdf"].artifact_id
    assert by_fmt["eml"].slot_key != by_fmt["pdf"].slot_key


def test_brand_logo_assets_exist_and_pbc_history_never_defaults_to_j2(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Verify all registered brand PNG paths exist on disk and pbc-history avoids j2."""
    registry = call_all_brands()
    brands = list(registry.values()) if isinstance(registry, dict) else list(registry)
    assert len(brands) >= 11

    for brand in brands:
        for attr in ("logo_light_path", "logo_dark_path", "mark_path"):
            rel_or_abs = getattr(brand, attr, "")
            if not rel_or_abs:
                continue
            path = (REPO_ROOT / rel_or_abs) if not str(rel_or_abs).startswith("/") else None
            assert path is not None, f"Absolute path forbidden in BrandSpec.{attr}: {rel_or_abs}"
            assert path.is_file(), f"Missing brand asset for {brand.slug}.{attr}: {rel_or_abs}"
            assert path.suffix.lower() == ".png"

    pbc_entries = [
        e for e in source_manifest["records"] if e["system"].startswith("pbc-history.")
    ]
    assert len(pbc_entries) > 0
    for entry in pbc_entries:
        rec = build_source_record(entry, source_manifest, provenance_index)
        brand = call_resolve_brand(rec)
        assert brand.slug != "j2", (
            f"pbc-history record {entry['system']}/{entry['record']} must never map to j2"
        )

    # Confirm engagement letter resolves to an operating subsidiary (not j2).
    eng_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="pbc-history.engagement_letter",
        record="ENG-CLE-2027Q2",
    )
    eng_brand = call_resolve_brand(
        build_source_record(eng_entry, source_manifest, provenance_index)
    )
    assert eng_brand.slug in {"sable-harbor", "american-resource-utility"}
    assert eng_brand.slug != "j2"

    # Confirm internal assurance systems map to j2.
    ass_entry = find_entry(source_manifest, history_id="history-01", system_prefix="assuranceops.")
    ass_brand = call_resolve_brand(
        build_source_record(ass_entry, source_manifest, provenance_index)
    )
    assert ass_brand.slug == "j2"


@pytest.mark.parametrize(
    ("system_prefix", "expected_slug"),
    [
        ("assuranceops.", "j2"),
        ("logistics-history.rail_waybill", "blood-sweat-and-tears-railway"),
    ],
)
def test_representative_subsidiary_brand_routing(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
    system_prefix: str,
    expected_slug: str,
) -> None:
    """Spot-check subsidiary brand selection on domain-specific records."""
    entry = find_entry(source_manifest, history_id="history-01", system_prefix=system_prefix)
    rec = build_source_record(entry, source_manifest, provenance_index)
    assert call_resolve_brand(rec).slug == expected_slug


def test_tightened_control_mappings_and_semantic_slot_keys(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Verify exact control routing avoids cross-spray and assigns semantic slot_keys."""
    checks = [
        ("person-access-history.account_directory", ("SH-IAM-001",), "console_capture"),
        ("person-access-history.periodic_review_decisions", ("SH-IAM-007",), "console_capture"),
        ("payroll-history.payroll_funding", ("SH-PAY-003",), "transaction_record"),
        ("treasury-history.cash_forecast", ("SH-TRY-004",), "reconciliation_workbook"),
        ("treasury-history.bank_reconciliation", ("SH-TRY-003",), "reconciliation_workbook"),
        ("tradecompliance-history.third_party_invoice", ("SH-PRC-003",), "transaction_record"),
        ("environmental-history.consultant_work_order", ("SH-PRC-003",), "contract_permit"),
        ("masterdata-history.vendor_master", ("SH-PRC-001",), "console_capture"),
    ]
    for sys_name, expected_ccf, expected_slot in checks:
        entry = find_entry(source_manifest, history_id="history-01", system=sys_name)
        rec = build_source_record(entry, source_manifest, provenance_index)
        plans = call_route_record(rec)
        assert len(plans) == 1
        assert plans[0].control.ccf_controls == expected_ccf, (
            f"{sys_name} -> {plans[0].control.ccf_controls}"
        )
        assert plans[0].slot_key == expected_slot, f"{sys_name} slot={plans[0].slot_key}"
        assert plans[0].slot_key != "primary"
