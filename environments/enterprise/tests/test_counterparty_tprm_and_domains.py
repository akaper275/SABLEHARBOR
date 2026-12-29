"""Tests for Living Third-Party / Counterparty Risk Engine (TPRM/BEC) & 5-Domain Twin Worlds."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sable_harbor_env.strategic import counterparty_tprm as TPRM
from sable_harbor_env.strategic import engine as E
from sable_harbor_env.strategic import ledger as L
from sable_harbor_env.strategic import procedural as P
from sable_harbor_env.strategic import rl as R
from sable_harbor_env.strategic.example import example
from sable_harbor_env.strategic.schema import Event, Scenario

# --- 1. Canon Counterparty Catalog & All 7 Trajectories ----------------------


def test_canon_counterparty_catalog_and_determinism():
    ids = {cp.counterparty_id for cp in TPRM.CANON_COUNTERPARTIES}
    assert {
        "SYN-V-2027-TRK-01",
        "SYN-V-2027-SCR-01",
        "SYN-V-2027-PAY-01",
        "CP-KGM",
        "CP-DEMOTTE",
        "CP-NORTHSTAR",
        "SYN-V-2027-RAIL-02",
        "CUST-ATLAS-01",
        "CUST-ATLAS-02",
        "CUST-ADV-01",
    } <= ids

    w1 = TPRM.simulate_counterparty_world(
        42, "train", primary_trajectory="SILENT_SOLVENCY_COLLAPSE"
    )
    w2 = TPRM.simulate_counterparty_world(
        42, "train", primary_trajectory="SILENT_SOLVENCY_COLLAPSE"
    )
    w_test = TPRM.simulate_counterparty_world(
        42, "test", primary_trajectory="SILENT_SOLVENCY_COLLAPSE"
    )
    assert w1.state_sha256 == w2.state_sha256
    assert w1.state_sha256 != w_test.state_sha256
    assert w1.primary_counterparty_id == "SYN-V-2027-TRK-01"


@pytest.mark.parametrize("trajectory", TPRM.COUNTERPARTY_TRAJECTORIES)
def test_all_seven_counterparty_trajectories_emit_expected_telemetry_and_impacts(trajectory: str):
    world = TPRM.simulate_counterparty_world(
        108, "validation", periods=12, primary_trajectory=trajectory
    )
    pid = world.primary_counterparty_id
    impact = world.impacts[pid]
    kinds = {t.kind for t in world.telemetry if t.counterparty_id == pid}

    if trajectory == "HEALTHY":
        assert not kinds
        assert impact.onset_month is None
        assert Decimal(impact.total_projected_exposure_usd) == Decimal("0.00")
    elif trajectory == "GROWING_PAINS_BENIGN":
        assert {
            "SOC2_BRIDGE_DELAY",
            "CONTRACTOR_HANDOFF_CHURN",
            "SUPPORT_SLA_DECAY",
            "ACH_BANK_ROUTING_CHANGE",
        } <= kinds
        ach = next(t for t in world.telemetry if t.kind == "ACH_BANK_ROUTING_CHANGE")
        assert ach.metrics["callback_verified"] is True
        assert impact.onset_month is None
        assert Decimal(impact.total_projected_exposure_usd) == Decimal("0.00")
    elif trajectory == "SILENT_SOLVENCY_COLLAPSE":
        assert {
            "SOC2_BRIDGE_DELAY",
            "EARLY_PAY_DISCOUNT_BEGGING",
            "COI_EXPIRED",
            "ACH_BANK_ROUTING_CHANGE",
            "WYOMING_FIELD_GOSSIP",
            "PUBLIC_UCC1_LIEN",
        } <= kinds
        ep = next(t for t in world.telemetry if t.kind == "EARLY_PAY_DISCOUNT_BEGGING")
        assert ep.metrics["discount_pct"] == "0.02"
        gossip = next(t for t in world.telemetry if t.kind == "WYOMING_FIELD_GOSSIP")
        assert gossip.metrics["channel_name"] == "#aru-dispatch"
        assert Decimal(impact.freight_disruption_cost_usd) > Decimal("0")
        assert impact.recommended_strategic_events
    elif trajectory == "BEC_IMPERSONATION_ACTIVE":
        assert {"BEC_INVOICE_IMPERSONATION", "ACH_BANK_ROUTING_CHANGE"} <= kinds
        bec = next(t for t in world.telemetry if t.kind == "BEC_INVOICE_IMPERSONATION")
        assert bec.metrics["spoofed_domain"] == "ostrander-billing.invalid"
        assert bec.metrics["legitimate_domain"] == "ostrander.invalid"
        assert bec.metrics["close_workday"] == 5
        assert bec.metrics["open_po_number"] == world.profiles[pid].open_po_number
        assert bec.metrics["spf_result"] == "softfail" and bec.metrics["dkim_result"] == "fail"
        assert Decimal(impact.bec_fraud_loss_exposure_usd) > Decimal("0")
    elif trajectory == "UNDISCLOSED_BREACH":
        assert {
            "UNSCHEDULED_MAINTENANCE_WINDOW",
            "SOC2_BRIDGE_DELAY",
            "KEY_ENGINEER_DEPARTURE",
        } <= kinds
        assert Decimal(impact.privacy_incident_accrual_usd) == Decimal("680000.00")
    elif trajectory == "SAFETY_REGULATORY_DECAY":
        assert {"PUBLIC_SAFETY_CITATION", "WYOMING_FIELD_GOSSIP"} <= kinds
        assert Decimal(impact.safety_stop_work_cost_usd) > Decimal("0")
    elif trajectory == "COVERT_DISTRESSED_ROLLUP":
        assert {"OWNERSHIP_ROLLUP_RUMOR", "KEY_ENGINEER_DEPARTURE", "PUBLIC_UCC1_LIEN"} <= kinds
        assert Decimal(impact.freight_disruption_cost_usd) > Decimal("0")


def test_customer_collapse_emits_ar_slippage_and_revenue_loss():
    world = TPRM.simulate_counterparty_world(
        55,
        "test",
        primary_counterparty_id="CUST-ATLAS-01",
        primary_trajectory="SILENT_SOLVENCY_COLLAPSE",
    )
    kinds = {t.kind for t in world.telemetry if t.counterparty_id == "CUST-ATLAS-01"}
    assert "CUSTOMER_PAYMENT_SLIPPAGE" in kinds
    impact = world.impacts["CUST-ATLAS-01"]
    assert Decimal(impact.revenue_disruption_factor) < Decimal("1.00")
    assert impact.recommended_strategic_events[0]["kind"] == "SHOCK_CLIENT_CONTRACT_LOSS"


def test_bitemporal_telemetry_filtering_and_observer_safe_snapshot():
    world = TPRM.simulate_counterparty_world(
        73, "test", primary_trajectory="SILENT_SOLVENCY_COLLAPSE", fork_month_index=4
    )
    # Before October 2026, post-fork November+ early-pay/UCC-1 signals cannot leak
    early_mgr = TPRM.telemetry_visible_at(world, as_of="2026-10-31", circle="LINE_MGMT")
    early_pub = TPRM.telemetry_visible_at(world, as_of="2026-10-31", circle="PUBLIC")
    assert early_mgr and all(s["known_at"] <= "2026-10-31" for s in early_mgr)
    assert not any(
        s["kind"] in ("EARLY_PAY_DISCOUNT_BEGGING", "PUBLIC_UCC1_LIEN") for s in early_mgr
    )
    # SOC 2 bridge delay is LINE_MGMT/NDA only, never PUBLIC
    assert not early_pub

    # After full horizon, observer snapshot contains observable metrics and ZERO hidden trajectory
    # keys
    snap = TPRM.counterparty_risk_snapshot(world, as_of="2027-06-30", circle="LINE_MGMT")
    ost = next(r for r in snap["counterparties"] if r["counterparty_id"] == "SYN-V-2027-TRK-01")
    assert ost["coi_expired_observed"] is True
    assert ost["unverified_ach_change_observed"] is True
    assert ost["public_ucc1_observed"] is True
    assert "trajectory" not in ost


# --- 2. TPRM Twin-World Pre-Fork Parity --------------------------------------


@pytest.mark.parametrize(
    "crisis_trajectory",
    (
        "SILENT_SOLVENCY_COLLAPSE",
        "BEC_IMPERSONATION_ACTIVE",
        "UNDISCLOSED_BREACH",
        "SAFETY_REGULATORY_DECAY",
        "COVERT_DISTRESSED_ROLLUP",
    ),
)
def test_tprm_twin_worlds_share_exact_prefork_telemetry(crisis_trajectory: str):
    pair = TPRM.generate_tprm_twin_worlds(
        19, "test", periods=12, fork_month=4, crisis_trajectory=crisis_trajectory
    )
    anc_end = L.month_end(pair["common_ancestor_month"]).isoformat()
    b_pre = TPRM.telemetry_visible_at(pair["benign_world"], as_of=anc_end, circle="BOARD_EXEC")
    c_pre = TPRM.telemetry_visible_at(pair["crisis_world"], as_of=anc_end, circle="BOARD_EXEC")
    assert b_pre == c_pre and len(b_pre) >= 3

    b_post = TPRM.telemetry_visible_at(
        pair["benign_world"], as_of="2027-06-30", circle="BOARD_EXEC"
    )
    c_post = TPRM.telemetry_visible_at(
        pair["crisis_world"], as_of="2027-06-30", circle="BOARD_EXEC"
    )
    assert b_post != c_post


# --- 3. Comprehensive 5-Domain Enterprise Scenario Generator -----------------


@pytest.mark.parametrize(
    "domain_lens,regime",
    [(lens, reg) for lens in P.ENTERPRISE_DOMAIN_LENSES for reg in P.DOMAIN_REGIMES[lens]],
)
def test_comprehensive_enterprise_all_five_domains_and_regimes_run_cleanly(
    domain_lens: str, regime: str
):
    body = P.generate_comprehensive_enterprise_scenario(
        31, "validation", domain_lens=domain_lens, regime=regime, periods=12
    )
    assert body["enterprise_meta"]["domain_lens"] == domain_lens
    assert body["enterprise_meta"]["regime"] == regime
    assert body["domain_signals"]["domain_lens"] == domain_lens
    assert body["counterparty_world"]["version"] == TPRM.TPRM_ENGINE_VERSION

    sc, _ = R.validate_input(body)
    res = E.run(sc)
    assert not E.invariants(res.final, res.final.month)


# --- 4. 5-Domain Counterfactual Twin-World Generator -------------------------


@pytest.mark.parametrize("domain_lens", P.ENTERPRISE_DOMAIN_LENSES)
@pytest.mark.parametrize("seed", (40, 41))
def test_domain_twin_pairs_exact_common_ancestor_and_divergence_across_all_5_domains(
    domain_lens: str, seed: int
):
    pair = P.generate_domain_twin_pair(
        seed, "test", domain_lens=domain_lens, fork_month=4, periods=12
    )
    assert pair["domain_lens"] == domain_lens
    anc = pair["common_ancestor_month"]
    anc_end = L.month_end(anc).isoformat()

    base_res = E.run(Scenario.model_validate(pair["base_scenario"]["scenario"]))
    benign_fork = [Event.model_validate(e) for e in pair["fork_events"]["TW-BENIGN"]]
    crisis_fork = [Event.model_validate(e) for e in pair["fork_events"]["TW-CRISIS"]]

    fork_b = E.fork(base_res, benign_fork, "TW-BENIGN")
    fork_c = E.fork(base_res, crisis_fork, "TW-CRISIS")
    direct_b = E.run(Scenario.model_validate(pair["benign_twin"]["scenario"]), path_id="TW-BENIGN")
    direct_c = E.run(Scenario.model_validate(pair["crisis_twin"]["scenario"]), path_id="TW-CRISIS")

    assert fork_b.head == direct_b.head
    assert fork_c.head == direct_c.head
    assert not E.invariants(fork_b.final, fork_b.final.month)
    assert not E.invariants(fork_c.final, fork_c.final.month)

    for m in sorted(fork_b.snapshots):
        if m <= anc:
            assert fork_b.snapshots[m] == fork_c.snapshots[m] == base_res.snapshots[m]
    assert fork_b.head != fork_c.head

    # Pre-fork counterparty telemetry is identical across benign and crisis twins
    b_cw_pre = TPRM.telemetry_visible_at(
        pair["benign_twin"]["counterparty_world"], as_of=anc_end, circle="BOARD_EXEC"
    )
    c_cw_pre = TPRM.telemetry_visible_at(
        pair["crisis_twin"]["counterparty_world"], as_of=anc_end, circle="BOARD_EXEC"
    )
    assert b_cw_pre == c_cw_pre


# --- 5. Legacy v2/v3 Backward-Compatibility Hash Parity ----------------------


def test_legacy_v2_and_v3_hashes_strictly_preserved():
    ex = example()
    assert E.run(Scenario.model_validate(ex["scenario"])).head == (
        "d5a1ec6487919dd3f8bd2dc831092ede091c1ccb589b077505616c958f60aef5"
    )
    proc = P.generate_strategic_scenario(42, "train", periods=4, difficulty="standard")
    assert proc["procedural_meta"]["scenario_sha256"] == (
        "ea6de5fce6caddd0206128867bbd7ba96a81bf8acfde754a5f1f046a739f8694"
    )
    # Phase-1 workforce mosaic & twin pair remain deterministic
    m1 = P.generate_workforce_mosaic_scenario(101, "train", regime="esop_covenant_squeeze")
    m2 = P.generate_workforce_mosaic_scenario(101, "train", regime="esop_covenant_squeeze")
    assert m1["mosaic_meta"]["scenario_sha256"] == m2["mosaic_meta"]["scenario_sha256"]
