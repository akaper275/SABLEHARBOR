"""Black-box tests for canon-state classification, zero fabrication, and summon CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.evidence_universe.conftest import (
    REQUIRED_MANIFEST_FIELDS,
    build_mini_source_root,
    build_source_record,
    call_route_record,
    find_entry,
    run_cli,
)

LIVE_OPERATING_CONSOLE_TEMPLATES = frozenset(
    {
        "png_keystave_identity",
        "png_keystave_endpoint",
        "png_tavistock_hr",
        "png_ledgerline_erp",
        "png_brightquill_admin",
        "png_recovery_ops",
        "png_facility_acs",
        "png_secops_telemetry",
    }
)


def _classify(record: Any) -> Any:
    from tools.evidence_universe.canon import classify_canon_state

    return classify_canon_state(record)


def test_classify_canon_state_deficiency_and_non_deployed_records(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Verify DEFICIENCY_UNESTABLISHED, DESIGN_ONLY, PROCUREMENT_PENDING, and PROVISIONAL_LOCAL."""
    # bcm.business_impact -> DEFICIENCY_UNESTABLISHED
    bcm_entry = find_entry(
        source_manifest, history_id="history-01", system="bcm.business_impact"
    )
    bcm_canon = _classify(build_source_record(bcm_entry, source_manifest, provenance_index))
    assert bcm_canon.state == "DEFICIENCY_UNESTABLISHED"
    assert bcm_canon.watermark_text

    # provider-history with diligence_support_obtained: 0 -> DEFICIENCY_UNESTABLISHED
    prov_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="provider-history.coverage_reconciliation",
    )
    prov_canon = _classify(build_source_record(prov_entry, source_manifest, provenance_index))
    assert prov_canon.state == "DEFICIENCY_UNESTABLISHED"

    # sec003vuln with NOT_ESTABLISHED -> DEFICIENCY_UNESTABLISHED
    vuln_entry = find_entry(
        source_manifest, history_id="history-01", system_prefix="sec003vuln."
    )
    vuln_canon = _classify(build_source_record(vuln_entry, source_manifest, provenance_index))
    assert vuln_canon.state == "DEFICIENCY_UNESTABLISHED"

    # sec001component -> DESIGN_ONLY
    sec001_entry = find_entry(
        source_manifest, history_id="history-01", system="sec001component.challenge"
    )
    sec001_canon = _classify(
        build_source_record(sec001_entry, source_manifest, provenance_index)
    )
    assert sec001_canon.state == "DESIGN_ONLY"
    assert sec001_canon.watermark_text

    # baseline-logging.collector_configuration has both DESIGN_REFERENCE_NOT_DEPLOYMENT
    # (DESIGN_ONLY) and PROVIDER_SELECTED_PROCUREMENT_PENDING (PROCUREMENT_PENDING);
    # DESIGN_ONLY precedes PROCUREMENT_PENDING.
    col_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="baseline-logging.collector_configuration",
    )
    col_canon = _classify(build_source_record(col_entry, source_manifest, provenance_index))
    assert col_canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}
    assert col_canon.watermark_text

    # common-service-input.inventory -> strict PROCUREMENT_PENDING
    proc_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="common-service-input.inventory",
    )
    proc_canon = _classify(build_source_record(proc_entry, source_manifest, provenance_index))
    assert proc_canon.state == "PROCUREMENT_PENDING"
    assert proc_canon.watermark_text

    # baseline-logging.ingestion_journal carries both DESIGN_REFERENCE_NOT_DEPLOYMENT
    # and LOCAL_SECURITY_LOG_COLLECTION_EXERCISE_* markers.
    ing_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="baseline-logging.ingestion_journal",
    )
    ing_canon = _classify(build_source_record(ing_entry, source_manifest, provenance_index))
    assert ing_canon.state in {"DESIGN_ONLY", "PROVISIONAL_LOCAL"}
    assert ing_canon.watermark_text

    # baseline-lifecycle -> non-operating (PROVISIONAL_LOCAL / DESIGN_ONLY / PROCUREMENT_PENDING)
    life_entry = find_entry(
        source_manifest,
        history_id="history-01",
        system="baseline-lifecycle.identity_events",
    )
    life_canon = _classify(build_source_record(life_entry, source_manifest, provenance_index))
    assert life_canon.state in {"PROVISIONAL_LOCAL", "DESIGN_ONLY", "PROCUREMENT_PENDING"}
    assert life_canon.watermark_text

    # PROVISIONAL journal entry -> PROVISIONAL_LOCAL
    prov_je_entry = find_entry(
        source_manifest,
        history_id="history-02",
        system="finance-history.journal_entry",
        record="JE-ALS-DEP-ARU-2027-06",
    )
    prov_je_canon = _classify(
        build_source_record(prov_je_entry, source_manifest, provenance_index)
    )
    assert prov_je_canon.state == "PROVISIONAL_LOCAL"


def test_classify_canon_state_operating_and_messy_exceptions(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Normal operating records and history-02 accounting exceptions stay OPERATING_RECORDED."""
    clean_je = find_entry(
        source_manifest,
        history_id="history-01",
        system="finance-history.journal_entry",
        record="JE-ACPA-AGT-2027-Q2",
    )
    assert (
        _classify(build_source_record(clean_je, source_manifest, provenance_index)).state
        == "OPERATING_RECORDED"
    )

    # history-02 accounting exceptions MUST stay OPERATING_RECORDED (never hidden as deficiency)
    for system_name, record_id, version in (
        ("close-history.account_reconciliation", "ARC-FTC-ARU-2000-202712", 2),
        ("treasury-history.bank_reconciliation", "BREC-FTC-ARU-1000-202707", 2),
        ("close-history.cutoff_population", "CUT-CLE-2027Q1", 2),
    ):
        entry = find_entry(
            source_manifest,
            history_id="history-02",
            system=system_name,
            record=record_id,
            version=version,
        )
        rec = build_source_record(entry, source_manifest, provenance_index)
        canon = _classify(rec)
        assert canon.state == "OPERATING_RECORDED", (
            f"history-02 operational exception {system_name}/{record_id} misclassified as "
            f"{canon.state}"
        )


def _verify_supersedes_acyclic_manifest(
    entries: list[dict[str, Any]], history_id: str
) -> list[str]:
    from tools.evidence_universe.manifest import _verify_supersedes_acyclic

    return _verify_supersedes_acyclic(entries, history_id)


def test_zero_fabricated_operating_evidence_for_canon_restricted_systems(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> None:
    """Restricted canon records never route to live operating consoles or fake operating logs."""
    for system_prefix, allowed_templates in (
        ("sec001component.", {"pdf_design_procurement_spec", "pdf_pbc_deficiency_letter"}),
        (
            "baseline-logging.collector_configuration",
            {"pdf_design_procurement_spec", "pdf_pbc_deficiency_letter"},
        ),
        (
            "baseline-lifecycle.",
            {"png_vendor_design_mockup", "pdf_design_procurement_spec"},
        ),
        (
            "lifecycle-history.",
            {"png_vendor_design_mockup", "pdf_design_procurement_spec"},
        ),
        ("eng005operating.", {"pdf_design_procurement_spec"}),
        ("bcm.business_impact", {"pdf_pbc_deficiency_letter"}),
        ("provider-history.", {"pdf_pbc_deficiency_letter", "pdf_design_procurement_spec"}),
        ("provider.review_register", {"pdf_pbc_deficiency_letter"}),
        ("provider.obligation_calendar", {"pdf_design_procurement_spec"}),
        ("sec003vuln.", {"pdf_pbc_deficiency_letter"}),
    ):
        matching = [
            e for e in source_manifest["records"] if e["system"].startswith(system_prefix)
        ]
        assert matching, f"Expected records for {system_prefix}"
        for entry in matching[:12]:
            rec = build_source_record(entry, source_manifest, provenance_index)
            plans = call_route_record(rec)
            for plan in plans:
                assert plan.template_family not in LIVE_OPERATING_CONSOLE_TEMPLATES, (
                    f"{entry['system']}/{entry['record']} must not emit live UI console "
                    f"{plan.template_family}"
                )
                assert plan.template_family != "log_structured_audit", (
                    f"{entry['system']}/{entry['record']} must not emit fake operating log"
                )
                assert plan.template_family in allowed_templates


@pytest.mark.parametrize(
    ("system", "record_id", "expected_state", "expected_template"),
    [
        (
            "lifecycle-history.access_approvals",
            "APPROVAL",
            "DESIGN_ONLY",
            "png_vendor_design_mockup",
        ),
        (
            "lifecycle-history.identity_events",
            "CREATE",
            "DESIGN_ONLY",
            "png_vendor_design_mockup",
        ),
        (
            "lifecycle-history.worker_requests",
            "REQUEST",
            "DESIGN_ONLY",
            "pdf_design_procurement_spec",
        ),
        (
            "eng005operating.change_application",
            "ORD-APPLY-APPROVED",
            "PROCUREMENT_PENDING",
            "pdf_design_procurement_spec",
        ),
        (
            "eng005operating.change_approval",
            "EMG-AUTHORITY-GATE",
            "PROCUREMENT_PENDING",
            "pdf_design_procurement_spec",
        ),
        (
            "masterdata-history.vendor_onboarding_request",
            "VOR-CP-IDACORE",
            "PROCUREMENT_PENDING",
            "pdf_design_procurement_spec",
        ),
        (
            "masterdata-history.vendor_onboarding_request",
            "VOR-CP-SWITCH",
            "PROCUREMENT_PENDING",
            "pdf_design_procurement_spec",
        ),
        (
            "provider.review_register",
            "RV-BOISE-Q4",
            "DEFICIENCY_UNESTABLISHED",
            "pdf_pbc_deficiency_letter",
        ),
        (
            "provider.obligation_calendar",
            "CAL-BOISE",
            "PROCUREMENT_PENDING",
            "pdf_design_procurement_spec",
        ),
    ],
)
def test_canon_and_routing_for_lifecycle_eng005_colo_vor_and_provider(
    source_manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
    system: str,
    record_id: str,
    expected_state: str,
    expected_template: str,
) -> None:
    """Verify Gate 2 canon & template regressions across lifecycle, eng005, VOR-CP, provider."""
    for history_id in ("history-01", "history-02"):
        entry = find_entry(
            source_manifest,
            history_id=history_id,
            system=system,
            record=record_id,
        )
        rec = build_source_record(entry, source_manifest, provenance_index)
        canon = _classify(rec)
        assert canon.state == expected_state
        assert canon.watermark_text

        plans = call_route_record(rec)
        assert len(plans) == 1
        assert plans[0].template_family == expected_template
        assert plans[0].template_family != "png_keystave_identity"
        assert plans[0].template_family not in LIVE_OPERATING_CONSOLE_TEMPLATES


def test_summon_invalid_args_and_missing_no_compile_exit_codes(tmp_path: Path) -> None:
    """summon exits 2 on invalid args and 3 when --no-compile lacks a compiled archive."""
    bad_ctrl = run_cli(
        "summon",
        "--control",
        "SH-NOPE-999",
        "--history",
        "history-01",
        "--out",
        str(tmp_path / "bad_ctrl"),
    )
    assert bad_ctrl.returncode == 2

    bad_period = run_cli(
        "summon",
        "--control",
        "SH-IAM-001",
        "--history",
        "history-01",
        "--period",
        "2026-Q4",
        "--out",
        str(tmp_path / "bad_period"),
    )
    assert bad_period.returncode == 2

    missing_compiled = run_cli(
        "summon",
        "--control",
        "SH-IAM-001",
        "--history",
        "history-01",
        "--compiled-root",
        str(tmp_path / "does-not-exist"),
        "--no-compile",
        "--out",
        str(tmp_path / "missing_compiled"),
    )
    assert missing_compiled.returncode == 3


@pytest.mark.parametrize("period,start_iso,end_iso", [
    ("2027-Q1", "2027-01-01T00:00:00", "2027-04-01T00:00:00"),
    ("2027-Q2", "2027-04-01T00:00:00", "2027-07-01T00:00:00"),
])
def test_summon_single_control_period_filtering_and_nailex_manifest(
    tmp_path: Path,
    period: str,
    start_iso: str,
    end_iso: str,
) -> None:
    """summon filters by UTC period bounds and produces valid NAILEX manifest.json."""
    out_dir = tmp_path / f"summon-{period}"
    proc = run_cli(
        "summon",
        "--control",
        "SH-AST-001",
        "--history",
        "history-01",
        "--period",
        period,
        "--out",
        str(out_dir),
    )
    assert proc.returncode == 0, proc.stderr

    manifest_path = out_dir / "manifest.json"
    assert manifest_path.is_file()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert data["schema"] == "nailex-evidence-universe-v1"
    assert data["history_id"] == "history-01"
    assert len(data["artifacts"]) >= 1

    for art in data["artifacts"]:
        for field in REQUIRED_MANIFEST_FIELDS:
            assert field in art
        assert (out_dir / art["path"]).is_file()
        if art["canon_state"] != "DEFICIENCY_UNESTABLISHED":
            assert start_iso <= art["event_at"][:19] < end_iso


def test_summon_all_166_controls_and_deficiency_letters(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    catalog_controls: list[str],
) -> None:
    """summon --control ALL covers all 166 SH-* controls and emits honest PBC deficiency PDFs."""
    assert len(catalog_controls) == 166

    # Build a small compiled root so --control ALL tests full 166-control coverage quickly.
    subset_entries = [
        find_entry(
            source_manifest, history_id="history-01", system="finance-history.journal_entry"
        ),
        find_entry(
            source_manifest, history_id="history-01", system="treasury-history.bank_reconciliation"
        ),
        find_entry(source_manifest, history_id="history-01", system="bcm.business_impact"),
    ]
    mini_src = build_mini_source_root(tmp_path / "mini_src", source_manifest, subset_entries)
    compiled_root = tmp_path / "mini_compiled"
    comp = run_cli(
        "compile",
        "--history",
        "history-01",
        "--workers",
        "1",
        "--source-root",
        str(mini_src),
        "--skip-source-verify",
        "--output-root",
        str(compiled_root),
    )
    assert comp.returncode == 0, comp.stderr

    out_all = tmp_path / "summon_all"
    proc = run_cli(
        "summon",
        "--control",
        "ALL",
        "--history",
        "history-01",
        "--period",
        "FY2027",
        "--compiled-root",
        str(compiled_root),
        "--source-root",
        str(mini_src),
        "--no-compile",
        "--out",
        str(out_all),
    )
    assert proc.returncode == 0, proc.stderr

    master = json.loads((out_all / "manifest.json").read_text(encoding="utf-8"))
    assert master["schema"] == "nailex-evidence-universe-v1"
    assert set(master["control_coverage"].keys()) == set(catalog_controls)

    # Every control has its own per-control manifest.json; unpopulated controls have deficiency PDF.
    deficiency_count = 0
    for ctrl in catalog_controls:
        ctrl_manifest_path = out_all / "controls" / ctrl / "manifest.json"
        assert ctrl_manifest_path.is_file(), f"Missing per-control manifest for {ctrl}"
        ctrl_manifest = json.loads(ctrl_manifest_path.read_text(encoding="utf-8"))
        assert len(ctrl_manifest["artifacts"]) >= 1
        for art in ctrl_manifest["artifacts"]:
            for field in REQUIRED_MANIFEST_FIELDS:
                assert field in art
            art_file = out_all / art["path"]
            assert art_file.is_file(), f"Missing summoned artifact {art['path']}"
            if art["canon_state"] == "DEFICIENCY_UNESTABLISHED":
                deficiency_count += 1
                assert art_file.read_bytes().startswith(b"%PDF-")

    assert deficiency_count >= 150


@pytest.mark.parametrize("period", ["2027-Q1", "2027-Q4"])
def test_summon_subannual_multiversion_acyclic_supersedes_and_consistent_counts(
    tmp_path: Path,
    source_manifest: dict[str, Any],
    period: str,
) -> None:
    """Sub-annual summon on multi-version records is acyclic with matching system counts."""
    subset_entries = [
        e
        for e in source_manifest["records"]
        if e["history_id"] == "history-01"
        and (
            (
                e["system"] == "hrcompliance-history.credential_register"
                and e["record"] == "PHR-CRED-2027"
            )
            or e["system"] == "hrcompliance-history.license_expiration_monitor"
            or (
                e["system"] == "backup-runtime-history.backup_job"
                and e["record"] == "B2"
            )
            or (e["system"] == "source_dataset" and e["record"] == "CONFIG-BYTES")
        )
    ]
    assert len(subset_entries) >= 12
    mini_src = build_mini_source_root(tmp_path / "mini_src", source_manifest, subset_entries)
    compiled_root = tmp_path / "compiled"
    comp = run_cli(
        "compile",
        "--history",
        "history-01",
        "--workers",
        "1",
        "--source-root",
        str(mini_src),
        "--skip-source-verify",
        "--output-root",
        str(compiled_root),
    )
    assert comp.returncode == 0, comp.stderr

    for control_code in ("SH-TRN-003", "SH-BCM-002"):
        out_compiled = tmp_path / f"compiled-{control_code}-{period}"
        out_ondemand = tmp_path / f"ondemand-{control_code}-{period}"

        res_compiled = run_cli(
            "summon",
            "--control",
            control_code,
            "--history",
            "history-01",
            "--period",
            period,
            "--compiled-root",
            str(compiled_root),
            "--source-root",
            str(mini_src),
            "--no-compile",
            "--skip-source-verify",
            "--out",
            str(out_compiled),
        )
        assert res_compiled.returncode == 0, res_compiled.stderr

        res_ondemand = run_cli(
            "summon",
            "--control",
            control_code,
            "--history",
            "history-01",
            "--period",
            period,
            "--compiled-root",
            str(tmp_path / "missing-compiled"),
            "--source-root",
            str(mini_src),
            "--skip-source-verify",
            "--out",
            str(out_ondemand),
        )
        assert res_ondemand.returncode == 0, res_ondemand.stderr

        man_compiled = json.loads((out_compiled / "manifest.json").read_text(encoding="utf-8"))
        man_ondemand = json.loads((out_ondemand / "manifest.json").read_text(encoding="utf-8"))

        assert _verify_supersedes_acyclic_manifest(man_compiled["artifacts"], "history-01") == []
        assert _verify_supersedes_acyclic_manifest(man_ondemand["artifacts"], "history-01") == []
        assert man_compiled["source_system_count"] == man_ondemand["source_system_count"]
        assert man_compiled["source_version_count"] == man_ondemand["source_version_count"]
        assert man_compiled["artifact_count"] == man_ondemand["artifact_count"]

        compiled_sups = {
            a["artifact_id"]: a["supersedes"] for a in man_compiled["artifacts"]
        }
        ondemand_sups = {
            a["artifact_id"]: a["supersedes"] for a in man_ondemand["artifacts"]
        }
        assert compiled_sups == ondemand_sups

        # Verify multi-version chain within the period links v2 -> v1 when both are present.
        if control_code == "SH-TRN-003" and period == "2027-Q1":
            by_ver = {
                a["version"]: a
                for a in man_compiled["artifacts"]
                if a["record"] == "PHR-CRED-2027"
            }
            assert set(by_ver) == {1, 2}
            assert by_ver[2]["supersedes"] == by_ver[1]["artifact_id"]
        if control_code == "SH-TRN-003" and period == "2027-Q4":
            by_ver = {
                a["version"]: a
                for a in man_compiled["artifacts"]
                if a["record"] == "PHR-CRED-2027"
            }
            assert set(by_ver) == {9}
            assert by_ver[9]["supersedes"] is None
        if control_code == "SH-BCM-002" and period == "2027-Q4":
            by_ver = {
                a["version"]: a
                for a in man_compiled["artifacts"]
                if a["system"] == "source_dataset" and a["record"] == "CONFIG-BYTES"
            }
            assert set(by_ver) == {1, 2}
            assert by_ver[2]["supersedes"] == by_ver[1]["artifact_id"]
