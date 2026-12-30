"""Comprehensive test suite for Release 3: Procedural WorldGen ('Enterprise MJCF') & SDK."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from sable_harbor_env.sociotechnical.state import CANON_ROSTER, SocialLayer, SocialTrustGraph
from sable_harbor_env.strategic import engine as E
from sable_harbor_env.strategic.counterparty_tprm import (
    CANON_COUNTERPARTIES,
    counterparty_risk_snapshot,
    telemetry_visible_at,
)
from sable_harbor_env.strategic.example import example
from sable_harbor_env.strategic.procedural import generate_strategic_scenario
from sable_harbor_env.strategic.schema import Event, Scenario
from sable_harbor_env.worldgen import (
    ARCHETYPE_CATALOG,
    ARCHETYPE_IDS,
    WORLDPACK_SCHEMA_VERSION,
    ProceduralWorldCompiler,
    WorldPackError,
    WorldPackSpec,
    build_archetype_worldpack,
    check_brand_trademark_safety,
    generate_brand_spec,
    load_worldpack,
    sable_harbor_reference_worldpack,
    save_worldpack,
    validate_worldpack_invariants,
)
from sable_harbor_env.worldgen.cli import main as worldgen_cli_main


def test_worldpack_json_schema_export_and_version():
    schema = WorldPackSpec.export_json_schema()
    assert schema["x-schema-version"] == WORLDPACK_SCHEMA_VERSION == "worldpack-mjcf-1"
    assert schema["$id"].endswith("worldpack-mjcf-1.json")
    for required_prop in (
        "world_id",
        "company_name",
        "archetype",
        "master_brand",
        "jurisdictions",
        "entities",
        "cap_table",
        "sites",
        "business_lines",
        "staff",
        "social_edges",
        "counterparties",
        "governance",
    ):
        assert required_prop in schema["properties"]


@pytest.mark.parametrize("archetype", ARCHETYPE_IDS)
def test_all_five_archetypes_compile_and_execute_end_to_end(archetype):
    compiler = ProceduralWorldCompiler()
    bundle = compiler.compile(
        archetype,
        seed=2027,
        split="ood",
        periods=12,
        primary_tprm_trajectory="SILENT_SOLVENCY_COLLAPSE",
    )

    # 1. All 5 invariant families pass
    assert bundle.invariants["passed"] is True, bundle.invariants["violations"]
    assert all(bundle.invariants["checks"].values())
    assert bundle.strategic_run_summary["invariants_passed"] is True
    assert bundle.strategic_run_summary["periods"] == 12

    # 2. Strategic v3 fork executes cleanly with balanced ledger
    scen = Scenario.model_validate(bundle.strategic_payload["scenario"])
    base_res = E.run(scen)
    assert E.invariants(base_res.final, base_res.final.month) == []
    fork_events = [
        Event.model_validate(ev)
        for ev in bundle.strategic_payload["forks"]["BUFFER_BACKFILL_FREEZE"]
    ]
    fork_res = E.fork(base_res, fork_events, "PATH-BUFFER")
    assert E.invariants(fork_res.final, fork_res.final.month) == []

    # 3. Living TPRM world works seamlessly with counterparty_tprm observers
    snap_early = counterparty_risk_snapshot(
        bundle.counterparty_world, as_of="2026-09-30", circle="LINE_MGMT"
    )
    snap_late = counterparty_risk_snapshot(
        bundle.counterparty_world, as_of="2027-06-30", circle="BOARD_EXEC"
    )
    assert len(snap_early["counterparties"]) == len(bundle.spec.counterparties)
    assert len(snap_late["visible_signals"]) > len(snap_early["visible_signals"])
    vis = telemetry_visible_at(bundle.counterparty_world, as_of="2027-06-30", circle="BOARD_EXEC")
    assert len(vis) == len(snap_late["visible_signals"])

    # 4. SocioTechnicalGM-compatible 4-layer SocialTrustGraph + ActorEpistemicState
    graph = bundle.sociotechnical_bundle["social_graph"]
    actors = bundle.sociotechnical_bundle["actors"]
    assert isinstance(graph, SocialTrustGraph)
    assert 40 <= len(actors) <= 100
    layer_counts = bundle.sociotechnical_bundle["summary"]["layer_counts"]
    for layer in SocialLayer:
        assert layer_counts[layer.value] > 0

    # 5. Brand registry compatibility & PNG/SVG integrity
    assert len(bundle.brand_registry) == 1 + len(bundle.spec.entities) + len(
        bundle.spec.business_lines
    )
    required_brand_keys = {
        "slug",
        "display_name",
        "primary_hex",
        "accent_hex",
        "paper_hex",
        "dark_hex",
        "logo_light_path",
        "logo_dark_path",
        "mark_path",
    }
    for bdict in bundle.brand_registry.values():
        assert set(bdict.keys()) == required_brand_keys
    png_bytes = base64.b64decode(bundle.spec.master_brand.mark_png_base64)
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert bundle.spec.master_brand.mark_svg.startswith("<svg ")
    assert bundle.spec.master_brand.wordmark_svg.startswith("<svg ")

    # 6. Procedural staff names are strictly disjoint from Sable Harbor's 67 canon roster
    canon_names = {p.name.lower() for p in CANON_ROSTER}
    proc_names = {p.name.lower() for p in bundle.spec.staff}
    assert canon_names.isdisjoint(proc_names)

    # 7. UI preview payload is 100% JSON serializable
    preview = bundle.preview_payload()
    dumped = json.dumps(preview)
    assert bundle.spec.world_id in dumped
    assert preview["invariants"]["passed"] is True


def test_determinism_and_split_disjointness():
    p1 = build_archetype_worldpack("enterprise_b2b_saas", seed=101, split="ood")
    p2 = build_archetype_worldpack("enterprise_b2b_saas", seed=101, split="ood")
    p_other_split = build_archetype_worldpack("enterprise_b2b_saas", seed=101, split="train")
    p_other_seed = build_archetype_worldpack("enterprise_b2b_saas", seed=102, split="ood")

    assert p1.fingerprint() == p2.fingerprint()
    assert p1.canonical_bytes() == p2.canonical_bytes()
    assert p1.fingerprint() != p_other_split.fingerprint()
    assert p1.fingerprint() != p_other_seed.fingerprint()


def test_all_four_cap_structures_compile_cleanly():
    compiler = ProceduralWorldCompiler()
    for cap in ("ESOP_UNLEVERAGED", "ESOP_LEVERAGED", "SPONSOR_PRIVATE", "PUBLIC_FLOAT"):
        bundle = compiler.compile(
            "industrial_logistics",
            seed=77,
            split="stress",
            periods=6,
            cap_structure=cap,  # type: ignore[arg-type]
        )
        assert bundle.invariants["passed"] is True, f"{cap}: {bundle.invariants['violations']}"
        scen = bundle.strategic_payload["scenario"]
        if cap == "ESOP_LEVERAGED":
            assert scen["esop"]["mode"] == "LEVERAGED"
            assert scen["esop"]["unallocated_suspense_units"] > 0
            assert scen["esop"]["leveraged_loan_instrument_id"] == "DEBT_ESOP_EXTERNAL"
        elif cap == "ESOP_UNLEVERAGED":
            assert scen["esop"]["mode"] == "UNLEVERAGED"
            assert scen["esop"]["unallocated_suspense_units"] == 0
        else:
            assert scen["esop"] is None


def test_sable_harbor_reference_worldpack_parity():
    ref = sable_harbor_reference_worldpack()
    assert ref.classification == "CANON_REFERENCE_WORLD_PACK"
    assert ref.world_id == "sable_harbor_ref_v1"
    assert ref.company_name == "Sable Harbor, LLC"
    assert len(ref.staff) == 67
    assert {p.person_id for p in ref.staff} == {p.person_id for p in CANON_ROSTER}
    assert {e.entity_id for e in ref.entities} == {"SHI", "SHIH", "PS", "RWH", "ARU", "BST"}
    assert len(ref.business_lines) == 7
    assert len(ref.counterparties) == len(CANON_COUNTERPARTIES) == 10
    assert len(ref.governance.directors) == 9
    assert {j.code for j in ref.jurisdictions} == {"CA", "WY", "DE"}

    compiler = ProceduralWorldCompiler()
    bundle = compiler.compile_spec(ref, periods=12)
    assert bundle.invariants["passed"] is True, bundle.invariants["violations"]
    assert bundle.strategic_run_summary["invariants_passed"] is True
    assert bundle.sociotechnical_bundle["summary"]["staff_count"] == 67


def test_worldpack_save_load_roundtrip_and_cli(tmp_path: Path, capsys):
    pack_path = tmp_path / "saas_ood.worldpack.json"
    preview_path = tmp_path / "saas_ood.preview.json"
    schema_path = tmp_path / "schema.json"
    ref_path = tmp_path / "ref.worldpack.json"

    assert worldgen_cli_main(["archetypes"]) == 0
    out_arch = json.loads(capsys.readouterr().out)
    assert set(out_arch.keys()) == set(ARCHETYPE_CATALOG.keys()) == set(ARCHETYPE_IDS)

    assert worldgen_cli_main(["schema", "--out", str(schema_path)]) == 0
    capsys.readouterr()
    assert (
        json.loads(schema_path.read_text(encoding="utf-8"))["x-schema-version"]
        == "worldpack-mjcf-1"
    )

    assert (
        worldgen_cli_main(
            [
                "compile",
                "--archetype",
                "enterprise_b2b_saas",
                "--seed",
                "314",
                "--split",
                "ood",
                "--periods",
                "6",
                "--out",
                str(pack_path),
                "--preview-out",
                str(preview_path),
            ]
        )
        == 0
    )
    comp_out = json.loads(capsys.readouterr().out)
    assert comp_out["invariants_passed"] is True
    assert pack_path.exists() and preview_path.exists()

    loaded = load_worldpack(pack_path)
    assert loaded.fingerprint() == comp_out["fingerprint"]
    resaved = save_worldpack(loaded, tmp_path / "resaved.json")
    assert load_worldpack(resaved).fingerprint() == loaded.fingerprint()

    assert worldgen_cli_main(["validate", str(pack_path), "--periods", "6"]) == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["passed"] is True

    assert worldgen_cli_main(["reference-pack", "--validate", "--out", str(ref_path)]) == 0
    ref_out = json.loads(capsys.readouterr().out)
    assert ref_out["staff_count"] == 67
    assert ref_out["invariants"]["passed"] is True


def test_negative_invariants_trademark_and_schema_rejections():
    assert check_brand_trademark_safety("Acme Slack Corp", "acme-slack")
    with pytest.raises(WorldPackError, match="trademark"):
        generate_brand_spec(
            slug="bad-salesforce",
            display_name="Salesforce Clone Inc.",
            seed=1,
            archetype="enterprise_b2b_saas",
        )

    pack = build_archetype_worldpack("regional_financial_services", seed=9, split="ood")
    raw = pack.model_dump(mode="json")

    # Reject unbalanced cap table
    bad_cap = json.loads(json.dumps(raw))
    bad_cap["cap_table"]["holders"][0]["units"] += 1
    with pytest.raises(ValueError, match="total_units"):
        WorldPackSpec.model_validate(bad_cap)

    # Reject self-loop social edge
    bad_edge = json.loads(json.dumps(raw))
    bad_edge["social_edges"][0]["target_id"] = bad_edge["social_edges"][0]["source_id"]
    with pytest.raises(ValueError, match="self-loop"):
        WorldPackSpec.model_validate(bad_edge)

    # Reject extra unknown field (strict schema)
    bad_extra = json.loads(json.dumps(raw))
    bad_extra["ground_" + "truth"] = {"leak": True}
    with pytest.raises(ValueError):
        WorldPackSpec.model_validate(bad_extra)

    # Public safety invariant catches trademark leakage injected into company_name
    bad_tm = json.loads(json.dumps(raw))
    bad_tm["company_name"] = "Oracle Holdings, Inc."
    tm_spec = WorldPackSpec.model_validate(bad_tm)
    rep = validate_worldpack_invariants(tm_spec, run_strategic_check=False)
    assert rep["passed"] is False
    assert rep["checks"]["public_safety_clean"] is False
    assert any("TRADEMARK_LEAK:oracle" in v for v in rep["violations"])


def test_legacy_strategic_hash_parity_intact():
    ex = example()
    ex_res = E.run(Scenario.model_validate(ex["scenario"]))
    assert ex_res.head == "d5a1ec6487919dd3f8bd2dc831092ede091c1ccb589b077505616c958f60aef5"

    proc = generate_strategic_scenario(42, "train", periods=4, difficulty="standard")
    assert (
        proc["procedural_meta"]["scenario_sha256"]
        == "ea6de5fce6caddd0206128867bbd7ba96a81bf8acfde754a5f1f046a739f8694"
    )
