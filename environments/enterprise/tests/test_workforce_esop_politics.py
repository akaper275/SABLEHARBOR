"""Tests for Strategic v3: Workforce Cohorts, ESOP Trust, Trapped Cash & Board Politics."""

from __future__ import annotations

import copy
from datetime import date, timedelta
from decimal import Decimal

import pytest

from sable_harbor_env.strategic import engine as E
from sable_harbor_env.strategic import ledger as L
from sable_harbor_env.strategic import procedural as P
from sable_harbor_env.strategic import rl as R
from sable_harbor_env.strategic.example import example
from sable_harbor_env.strategic.schema import Event, Scenario, ScenarioError


# --- 1. Legacy backward compatibility & abuse guards -------------------------


def test_legacy_snapshot_hashes_and_abuse_guards_unchanged():
    ex = example()
    res = E.run(Scenario.model_validate(ex["scenario"]))
    assert res.head == "d5a1ec6487919dd3f8bd2dc831092ede091c1ccb589b077505616c958f60aef5"
    assert not res.final.v3_active
    assert "workforce_cohorts" not in E.state_view(res.final)

    proc = P.generate_strategic_scenario(42, "train", periods=4, difficulty="standard")
    assert (
        proc["procedural_meta"]["scenario_sha256"]
        == "ea6de5fce6caddd0206128867bbd7ba96a81bf8acfde754a5f1f046a739f8694"
    )

    # Hotdog test (NON_CAUSAL_INPUT)
    bad_hotdog = copy.deepcopy(ex["scenario"])
    bad_hotdog["events"] = [
        {
            "event_id": "HOTDOG-V3",
            "kind": "SHOCK_OPERATIONAL_DISRUPTION",
            "effective_at": "2026-08-01",
            "rationale": "SCENARIO abuse guard regression check",
            "payload": {
                "line_id": "EXAMPLE_SERVICE",
                "from": "2026-08",
                "to": "2026-08",
                "revenue_factor": "1",
                "rule": {
                    "sentence": "Free hotdogs raise retention in 2031.",
                    "inputs": ["flavor.breakroom.free_hotdogs"],
                    "target": "person.EMP-4817.joins_2031",
                    "horizon_months": 60,
                    "sensitivity": "0-1",
                },
            },
        }
    ]
    with pytest.raises(Exception, match="NON_CAUSAL_INPUT"):
        Scenario.model_validate(bad_hotdog)

    # Individual horizon > 12m (MICRO_CAUSAL_HORIZON)
    bad_horizon = copy.deepcopy(ex["scenario"])
    bad_horizon["events"] = [
        {
            "event_id": "HORIZON-V3",
            "kind": "SHOCK_OPERATIONAL_DISRUPTION",
            "effective_at": "2026-08-01",
            "rationale": "SCENARIO micro causal horizon regression check",
            "payload": {
                "line_id": "EXAMPLE_SERVICE",
                "from": "2026-08",
                "to": "2026-08",
                "revenue_factor": "1",
                "rule": {
                    "sentence": "Onboarding score predicts later CEO appointment.",
                    "inputs": ["employee.EMP-4817.onboarding"],
                    "target": "person.EMP-4817.becomes_ceo",
                    "horizon_months": 36,
                    "sensitivity": "0-1",
                },
            },
        }
    ]
    with pytest.raises(Exception, match="MICRO_CAUSAL_HORIZON"):
        Scenario.model_validate(bad_horizon)


# --- 2. Workforce Cohorts, GL Decomposition, SUB_01 & Attrition Shortfall ----


def test_workforce_cohorts_gl_postings_and_bonus_stall():
    body = P.generate_workforce_mosaic_scenario(
        11, "train", regime="quiet_expansion", periods=10, esop_mode="UNLEVERAGED"
    )
    sc = Scenario.model_validate(body["scenario"])
    res = E.run(sc)
    st = res.final
    assert not E.invariants(st, st.month)

    bal_shi = st.ledger.balances(entity="SHI")
    assert bal_shi["OPEX:PAYROLL"] > Decimal("0")
    assert bal_shi["OPEX:BONUS_ACCRUAL"] > Decimal("0")
    assert bal_shi["OPEX:CONTRACTORS"] > Decimal("0")
    # March bonus payout ran in 2027-03 (month 9 of path starting 2026-06)
    march_payouts = [
        j for j in st.ledger.journals if j.event_id.startswith("WF-BONUS-PAY-")
    ]
    assert march_payouts and all(j.period == "2027-03" for j in march_payouts)

    # Compare with 60-day comp-cycle stall: payout shifts from March (03) to May (05)
    stalled_body = copy.deepcopy(body)
    stalled_body["scenario"]["events"].append(
        {
            "event_id": "A11-STALL-60D",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": "2026-11-15",
            "sponsor": "DIR-DANIEL",
            "rationale": "SCENARIO 60-day merit and bonus cycle stall",
            "payload": {"comp_cycle_stall_days": 60, "bonus_accrual_markdown_pct": "0.50"},
        }
    )
    res_stalled = E.run(Scenario.model_validate(stalled_body["scenario"]))
    st_stalled = res_stalled.final
    assert not E.invariants(st_stalled, st_stalled.month)
    # Retroactive GL 2030 markdown credit posted in 2026-11
    md_journals = [
        j for j in st_stalled.ledger.journals if j.event_id == "A11-STALL-60D"
    ]
    assert md_journals
    assert any(
        ln.account == "ACCRUED_BONUS" and ln.debit > 0
        for j in md_journals
        for ln in j.lines
    )
    # Annual bonus payout shifted by 60 days from March (2027-03) to May (2027-05)
    stalled_payouts = [
        j for j in st_stalled.ledger.journals if j.event_id.startswith("WF-BONUS-PAY-")
    ]
    assert stalled_payouts and all(j.period == "2027-05" for j in stalled_payouts)


def test_failed_silent_attrition_and_reviewer_overload_bottleneck():
    # Failed silent attrition under FROZEN labor market drives attrition shortfall -> meso RIF
    fsa = P.generate_workforce_mosaic_scenario(
        21, "train", regime="failed_silent_attrition", periods=12
    )
    st_fsa = E.run(Scenario.model_validate(fsa["scenario"])).final
    assert not E.invariants(st_fsa, st_fsa.month)
    wm_fsa = st_fsa.workforce_state["monthly_metrics"][st_fsa.month]
    assert Decimal(wm_fsa["attrition_shortfall_usd"]) > Decimal("1500000")
    assert "DOCTRINAL_DRIFT_SH_PNC_001" in st_fsa.flags
    assert len(st_fsa.workforce_state["reductions"]) == 1
    assert st_fsa.workforce_state["reductions"][0]["kind"] == "A13_PROGRAM_RESTRUCTURING"

    # Strategic substitution over-cuts REVIEWERs -> SUB_01 reviewer overload & deficiency
    sub = P.generate_workforce_mosaic_scenario(
        21, "train", regime="strategic_profitable_substitution", periods=12
    )
    st_sub = E.run(Scenario.model_validate(sub["scenario"])).final
    assert not E.invariants(st_sub, st_sub.month)
    wm_sub = st_sub.workforce_state["monthly_metrics"][st_sub.month]
    assert Decimal(wm_sub["reviewer_overload_ratio"]) > Decimal("1.30")
    assert "REVIEWER_OVERLOAD:ATLAS_MERIDIAN" in st_sub.flags
    assert any("SUB_01" in d["control"] for d in st_sub.deficiencies)
    assert len(st_sub.workforce_state["lifeboat_transfers"]) == 1
    assert st_sub.workforce_state["lifeboat_transfers"][0]["staff_label"] == "Jun Park"


# --- 3. ESOP Trust: Unleveraged & Leveraged, 409A Valuation & 5-Yr Put Notes -


def test_unleveraged_and_leveraged_esop_409a_and_put_installment_switch():
    # Schema guards on ESOP mode mismatches
    bad_unlev = P.generate_workforce_mosaic_scenario(
        33, "train", regime="quiet_expansion", esop_mode="UNLEVERAGED"
    )
    bad_unlev["scenario"]["esop"]["unallocated_suspense_units"] = 100
    with pytest.raises(Exception, match="unallocated_suspense_units"):
        Scenario.model_validate(bad_unlev["scenario"])

    # Leveraged ESOP releases suspense shares without mirror-loan debt double counting
    lev = P.generate_workforce_mosaic_scenario(
        33, "train", regime="esop_covenant_squeeze", periods=12, esop_mode="LEVERAGED"
    )
    sc_lev = Scenario.model_validate(lev["scenario"])
    res_lev = E.run(sc_lev)
    st = res_lev.final
    assert not E.invariants(st, st.month)

    # Gross debt has only SHI_TERM_LOAN + ARU_FACILITY + SHI_ESOP_LOAN (no mirror loan!)
    assert set(st.instruments) == {"SHI_TERM_LOAN", "ARU_FACILITY", "SHI_ESOP_LOAN"}
    assert st.esop_state["mode"] == "LEVERAGED"
    assert st.esop_state["suspense_releases"]
    assert st.esop_state["unallocated_suspense_units"] < 6_000_000
    assert st.esop_state["allocated_vested_units"] > 5_000_000

    # Annual December 409A valuation ran and computed unit price from ledger TTM state
    dec_vals = [v for v in st.esop_state["valuations"] if v["period"] == "2026-12"]
    assert len(dec_vals) == 1
    assert Decimal(dec_vals[0]["unit_price"]) >= Decimal("0.25")

    # ERISA §401(a)(28) diversification + retiring puts switched to 5-year installment notes
    assert st.esop_state["distribution_mode"] == "INSTALLMENT_5YR"
    assert st.esop_state["installment_notes"]
    esop_liab = -st.ledger.balances().get("ESOP_REPURCHASE_LIABILITY", Decimal("0"))
    assert esop_liab > Decimal("0")
    scheduled_esop = sum(
        ln.debit
        for x in st.scheduled
        for ln in x["lines"]
        if ln.account == "ESOP_REPURCHASE_LIABILITY"
    )
    assert esop_liab == scheduled_esop


# --- 4. Trapped Cash, Continuity Reserve & Days 24..31 Window-Dressing -------


def test_trapped_cash_ringfence_window_dressing_and_continuity_reserve():
    sq = P.generate_workforce_mosaic_scenario(
        44, "train", regime="esop_covenant_squeeze", periods=12, esop_mode="UNLEVERAGED"
    )
    res = E.run(Scenario.model_validate(sq["scenario"]))
    st = res.final
    assert not E.invariants(st, st.month)

    # Unconsented ARU upstream in Month 2 was BLOCKED due to ring-fencing
    blocked_evs = [
        ev
        for ev in st.events
        if ev["kind"] == "BLOCKED" and "TRAPPED_ENTITY_CASH" in ev["text"]
    ]
    assert len(blocked_evs) == 1

    # Days 24..31 window-dressing AP check-run holds activated and scheduled day-5 releases
    holds = st.liquidity_state["window_dressing_holds"]
    assert holds
    first_hold = next(iter(holds.values()))
    assert first_hold["held_days"] == "24..31"
    assert Decimal(first_hold["total_held_usd"]) > Decimal("0")

    # Continuity Reserve draw in buffer_absorbed_stress + overflow block check
    buf = P.generate_workforce_mosaic_scenario(
        44, "train", regime="buffer_absorbed_stress", periods=12
    )
    st_buf = E.run(Scenario.model_validate(buf["scenario"])).final
    assert not E.invariants(st_buf, st_buf.month)
    assert Decimal(st_buf.liquidity_state["continuity_reserve_remaining_usd"]) == Decimal(
        "2100000.00"
    )
    assert -st_buf.ledger.balances().get("CONTINUITY_RESERVE") == Decimal("2100000.00")

    # Drawing more than remaining Continuity Reserve is BLOCKED
    overdraw = copy.deepcopy(buf)
    overdraw["scenario"]["events"].append(
        {
            "event_id": "A11-OVERDRAW",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": "2026-10-15",
            "sponsor": "DIR-KINCAID",
            "rationale": "SCENARIO excessive reserve draw check",
            "payload": {"continuity_reserve_draw_usd": "9000000"},
        }
    )
    st_over = E.run(Scenario.model_validate(overdraw["scenario"])).final
    assert any(
        ev["kind"] == "BLOCKED" and "Continuity Reserve" in ev["text"]
        for ev in st_over.events
    )


# --- 5. Board Politics, Jurisdictional Labor Law & Circle Compartmentalization


def test_board_quid_pro_quo_reopening_jurisdictions_and_information_circles():
    # Quid-pro-quo in esop_covenant_squeeze: waiver FAILS 4-5-0 before RIF, PASSES 9-0-0 after RIF
    sq = P.generate_workforce_mosaic_scenario(
        55, "train", regime="esop_covenant_squeeze", periods=12
    )
    st = E.run(Scenario.model_validate(sq["scenario"])).final
    by_id = {b["matter_id"]: b for b in st.board}
    assert by_id["A6-FAILED-WAIVER-NO-CUT-55"]["result"] == "FAILED"
    assert (
        by_id["A6-FAILED-WAIVER-NO-CUT-55"]["yes"],
        by_id["A6-FAILED-WAIVER-NO-CUT-55"]["no"],
    ) == (4, 5)
    assert by_id["A6-PASSED-WAIVER-QUID-PRO-QUO-55"]["result"] == "PASSED"
    assert by_id["A6-PASSED-WAIVER-QUID-PRO-QUO-55"]["yes"] == 9
    assert by_id["A13-COVENANT-RIF-55"]["information_set"]["info.disclosure_gaps"] == 1

    # Cal-WARN 75-staff rule & SMART_TD union bumping in A13-COVENANT-RIF-55
    red = st.workforce_state["reductions"][0]
    assert red["cal_warn_triggered"] is True
    assert red["owbpa_consideration_days"] == 45
    assert any(o["kind"] == "CAL_WARN_60D_NOTICE" for o in st.obligations.values())
    assert red["union_bumping"]
    bump = red["union_bumping"][0]
    assert bump["bargaining_unit"] == "SMART_TD"
    assert "RAIL_DISPATCH_ADMIN" in bump["bumped_onto_cohort_id"]

    # InformationCircle compartmentalization: LINE_MGMT & ALL_STAFF blinded during NDA prep!
    board_dt = date.fromisoformat(red["effective_at"])
    comm_dt = date.fromisoformat(red["staff_communicated_at"])
    mid_nda_dt = board_dt + timedelta(days=5)  # T-16d before staff announcement

    exec_view = E.events_visible_to(st, "BOARD_EXEC", mid_nda_dt)
    nda_view = E.events_visible_to(st, "DEAL_PREP_NDA", mid_nda_dt)
    mgr_view = E.events_visible_to(st, "LINE_MGMT", mid_nda_dt)
    staff_view = E.events_visible_to(st, "ALL_STAFF", mid_nda_dt)
    assert any(ev["event_id"] == "A13-COVENANT-RIF-55-EXEC" for ev in exec_view)
    assert any(ev["event_id"] == "A13-COVENANT-RIF-55-EXEC" for ev in nda_view)
    assert not any(ev["event_id"] == "A13-COVENANT-RIF-55-EXEC" for ev in mgr_view)
    assert not any(ev["event_id"] == "A13-COVENANT-RIF-55-EXEC" for ev in staff_view)

    # Line managers briefed 3 days prior; all staff & Cal-WARN public on comm_dt
    assert any(
        ev["event_id"] == "A13-COVENANT-RIF-55-EXEC"
        for ev in E.events_visible_to(st, "LINE_MGMT", comm_dt - timedelta(days=2))
    )
    assert not any(
        ev["event_id"] == "A13-COVENANT-RIF-55-EXEC"
        for ev in E.events_visible_to(st, "ALL_STAFF", comm_dt - timedelta(days=2))
    )
    assert any(
        ev["event_id"] == "A13-COVENANT-RIF-55-EXEC"
        for ev in E.events_visible_to(st, "PUBLIC", comm_dt)
    )


def test_sub_warn_micro_cuts_wyoming_5day_pay_grant_clawback_and_blocks():
    micro = P.generate_workforce_mosaic_scenario(
        66, "train", regime="rolling_sub_warn_micro_cuts", periods=12
    )
    st = E.run(Scenario.model_validate(micro["scenario"])).final
    assert not E.invariants(st, st.month)
    assert len(st.workforce_state["reductions"]) == 3
    # Every sub-WARN micro-cut has PUBLIC visibility == None (never publicly filed)
    for red in st.workforce_state["reductions"]:
        assert red["circle_visibility"]["PUBLIC"] is None
        assert not red["cal_warn_triggered"] and not red["federal_warn_triggered"]
    # Wave 2 in Wyoming triggered W.S. 27-4-104 5-business-day settlement & Grant Clawback
    wy_red = st.workforce_state["reductions"][1]
    assert wy_red["wy_5day_settlement_date"] is not None
    assert Decimal(wy_red["wy_grant_clawback_usd"]) == Decimal("450000.00")
    assert "WY_WORKFORCE_GRANT_CLAWBACK" in st.flags
    assert st.ledger.balances(entity="ARU")["OPEX:GRANT_CLAWBACK"] == Decimal("450000.00")
    # BMWED union cut bumped onto non-union BST dispatch admin
    assert any(b["bargaining_unit"] == "BMWED" for b in wy_red["union_bumping"])

    # Guard 1: A12 SUB_WARN_MICRO_CUT >= 50 at one site is BLOCKED
    bad_micro = P.generate_workforce_mosaic_scenario(66, "train", regime="quiet_expansion")
    bad_micro["scenario"]["events"] = [
        {
            "event_id": "A12-ILLEGAL-55",
            "kind": "A12_TARGETED_REDUCTION",
            "effective_at": "2026-09-15",
            "sponsor": "DIR-DANIEL",
            "rationale": "SCENARIO sub-WARN threshold guard test",
            "payload": {
                "mode": "SUB_WARN_MICRO_CUT",
                "cuts": {
                    "SHI/FOUNDRY_FIELD_SUBS/PLATFORM_ENG/PREPARER": 30,
                    "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/PREPARER": 25,
                },
            },
        }
    ]
    st_bad_m = E.run(Scenario.model_validate(bad_micro["scenario"])).final
    assert any(
        ev["kind"] == "BLOCKED" and "50-employee WARN threshold" in ev["text"]
        for ev in st_bad_m.events
    )

    # Guard 2: A13 without Continuity Review or Assumption of Risk is BLOCKED (SH-PNC-001)
    bad_a13 = P.generate_workforce_mosaic_scenario(66, "train", regime="quiet_expansion")
    bad_a13["scenario"]["events"] = [
        {
            "event_id": "A13-NO-DOCTRINE",
            "kind": "A13_PROGRAM_RESTRUCTURING",
            "effective_at": "2026-09-15",
            "sponsor": "DIR-MERCER",
            "rationale": "SCENARIO SH-PNC-001 precondition guard test",
            "payload": {
                "cuts": {"SHI/ADVISORY/PRACTICE_CONSULTING/PREPARER": 10},
            },
        }
    ]
    st_bad_a13 = E.run(Scenario.model_validate(bad_a13["scenario"])).final
    assert any(
        ev["kind"] == "BLOCKED" and "SH-PNC-001" in ev["text"] for ev in st_bad_a13.events
    )

    # Guard 3: Direct at-will termination of SMART_TD union craft without bumping is BLOCKED
    bad_union = P.generate_workforce_mosaic_scenario(66, "train", regime="quiet_expansion")
    bad_union["scenario"]["events"] = [
        {
            "event_id": "A12-FORCE-UNION",
            "kind": "A12_TARGETED_REDUCTION",
            "effective_at": "2026-09-15",
            "sponsor": "DIR-DANIEL",
            "rationale": "SCENARIO CBA bumping guard test",
            "payload": {
                "mode": "SUB_WARN_MICRO_CUT",
                "force_direct_union_cut": True,
                "cuts": {"BST/AMERICAN_RESOURCE_UTILITY/RAIL_TRAIN_SERVICE/PREPARER": 4},
            },
        }
    ]
    st_bad_u = E.run(Scenario.model_validate(bad_union["scenario"])).final
    assert any(
        ev["kind"] == "BLOCKED" and "CBA_BUMPING_RIGHTS" in ev["text"]
        for ev in st_bad_u.events
    )


def test_passed_below_support_target_and_sponsorless_reopening():
    sub = P.generate_workforce_mosaic_scenario(
        71, "train", regime="strategic_profitable_substitution", periods=12
    )
    # Append a sponsorless reopening of A13-PROFITABLE-SUB-71 (which passed 5-4 < 6/9 Band 3 target)
    sub["scenario"]["events"].append(
        {
            "event_id": "A11-REOPEN-RELIEF",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": "2026-11-20",
            "sponsor": None,
            "rationale": "SCENARIO sponsorless reopening permitted after PASSED_BELOW_SUPPORT_TARGET",
            "payload": {
                "reopens_matter_id": "A13-PROFITABLE-SUB-71",
                "continuity_reserve_draw_usd": "400000",
                "requires_vote": True,
                "band": 2,
            },
        }
    )
    st = E.run(Scenario.model_validate(sub["scenario"])).final
    assert st.board[0]["result"] == "PASSED_BELOW_SUPPORT_TARGET"
    assert st.board[1]["matter_id"] == "A11-REOPEN-RELIEF"
    assert st.board[1]["reopens_matter_id"] == "A13-PROFITABLE-SUB-71"
    assert st.board[1]["result"] == "PASSED"


# --- 6. All 7 Procedural Regimes, RL Replay & Counterfactual Twin-World Pairs -


@pytest.mark.parametrize("regime", P.WORKFORCE_MOSAIC_REGIMES)
@pytest.mark.parametrize("esop_mode", ("UNLEVERAGED", "LEVERAGED"))
def test_all_seven_regimes_and_esop_modes_run_and_replay(regime: str, esop_mode: str):
    body = P.generate_workforce_mosaic_scenario(
        88, "validation", regime=regime, periods=12, esop_mode=esop_mode
    )
    sc, cands = R.validate_input(body)
    assert cands
    res = E.run(sc)
    assert not E.invariants(res.final, res.final.month)

    # Also verify RL Episode step & deterministic replay over v3 candidate forks
    ep = R.Episode(body, scenario_key=sc.scenario_id, periods=6, seed=88)
    while not ep.terminated:
        opts = ep.available()
        ep.step(opts[-1] if len(opts) > 1 else 0)
    assert R.replay(body, ep.export())["verified"] is True


@pytest.mark.parametrize("split", ("train", "test", "ood"))
def test_twin_world_pair_shares_exact_ancestor_and_diverges_cleanly(split: str):
    pair = P.generate_twin_world_pair(93, split, fork_month=4, periods=12, esop_mode="LEVERAGED")
    base_sc = Scenario.model_validate(pair["base_scenario"]["scenario"])
    base_res = E.run(base_sc)

    benign_fork = [Event.model_validate(e) for e in pair["fork_events"]["TW-BENIGN"]]
    crisis_fork = [Event.model_validate(e) for e in pair["fork_events"]["TW-CRISIS"]]
    fork_b = E.fork(base_res, benign_fork, "TW-BENIGN")
    fork_c = E.fork(base_res, crisis_fork, "TW-CRISIS")

    direct_b = E.run(Scenario.model_validate(pair["benign_twin"]["scenario"]), path_id="TW-BENIGN")
    direct_c = E.run(Scenario.model_validate(pair["crisis_twin"]["scenario"]), path_id="TW-CRISIS")
    assert fork_b.head == direct_b.head
    assert fork_c.head == direct_c.head

    anc = pair["common_ancestor_month"]
    for m in sorted(fork_b.snapshots):
        if m <= anc:
            assert fork_b.snapshots[m] == fork_c.snapshots[m] == base_res.snapshots[m]
        else:
            assert fork_b.snapshots[m] != fork_c.snapshots[m]

    assert len(fork_b.final.workforce_state["reductions"]) == 0
    assert len(fork_c.final.workforce_state["reductions"]) == 1
    assert not E.invariants(fork_b.final, fork_b.final.month)
    assert not E.invariants(fork_c.final, fork_c.final.month)


# --- 7. Causal v2->v3 Fork Prefix Parity & Bitemporal recorded_at Guards -----


def test_causal_v3_fork_from_legacy_v2_base_preserves_prefork_snapshots():
    ex = example()
    base = E.run(Scenario.model_validate(ex["scenario"]))
    assert base.final.v3_active is False

    # Fork 1: A11_WORKFORCE_BUFFER injected at 2026-09-15 on a pure v2 base path
    ev_a11 = Event.model_validate(
        {
            "event_id": "FORK-A11-LATE",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": "2026-09-15",
            "sponsor": "DIR-A",
            "rationale": "SCENARIO causal v3 activation on mid-path fork",
            "payload": {"te_discretionary_cut_usd": "100", "comp_cycle_stall_days": 30},
        }
    )
    forked_a11 = E.fork(base, [ev_a11], "PATH-V3-FORK-A11")
    for m in ("2026-06", "2026-07", "2026-08"):
        assert forked_a11.snapshots[m] == base.snapshots[m]
        assert forked_a11.states[m].v3_active is False
    assert forked_a11.states["2026-09"].v3_active is True
    assert forked_a11.snapshots["2026-09"] != base.snapshots["2026-09"]

    # Fork 2: v2 event carrying v3 circle_visibility / withheld_disclosures at 2026-10-10
    ev_vis = Event.model_validate(
        {
            "event_id": "FORK-A5-WITHHELD",
            "kind": "A5_CAPITAL_PROJECT",
            "effective_at": "2026-10-10",
            "sponsor": "DIR-A",
            "rationale": "SCENARIO capital project with v3 disclosure gap on v2 base",
            "payload": {
                "project_id": "FORK-PRJ",
                "entity_id": "SHI",
                "name": "SCENARIO fork project",
                "band": 2,
                "case_complete": True,
                "withheld_disclosures": ["INTERNAL_VENDOR_MEMO"],
                "phases": [
                    {
                        "phase_id": "P1",
                        "budget": "1000",
                        "payment_lag_months": 1,
                        "schedule": {"2026-11": "1000"},
                    }
                ],
            },
        }
    )
    forked_vis = E.fork(base, [ev_vis], "PATH-V3-FORK-VIS")
    for m in ("2026-06", "2026-07", "2026-08", "2026-09"):
        assert forked_vis.snapshots[m] == base.snapshots[m]
        assert forked_vis.states[m].v3_active is False
    assert forked_vis.states["2026-10"].v3_active is True
    assert forked_vis.final.board[0]["withheld_disclosures"] == ["INTERNAL_VENDOR_MEMO"]


def test_bitemporal_recorded_at_guards_on_v3_shocks_and_actions():
    body = P.generate_workforce_mosaic_scenario(
        97, "train", regime="quiet_expansion", periods=6
    )
    sc_base = Scenario.model_validate(body["scenario"])
    st_init = E.initial_state(sc_base)
    snap_before = E.digest(E.state_view(st_init))

    # 1. Late-recorded non-neutral SHOCK_CLIENT_CONTRACT_LOSS is rejected before mutation
    bad_loss = Event.model_validate(
        {
            "event_id": "LATE-CONTRACT-LOSS",
            "kind": "SHOCK_CLIENT_CONTRACT_LOSS",
            "effective_at": "2026-07-05",
            "recorded_at": "2026-09-15",
            "rationale": "SCENARIO delayed driver revision rejection check",
            "payload": {
                "line_id": "ADVISORY",
                "from": "2026-07",
                "to": "2026-09",
                "revenue_factor": "0.70",
            },
        }
    )
    with pytest.raises(ScenarioError, match="DELAYED_DRIVER_REVISION"):
        E.apply_event(st_init, bad_loss, None)
    assert E.digest(E.state_view(st_init)) == snap_before

    # 2. Late-recorded SHOCK_ATTRITION_FREEZE is rejected before mutation
    bad_freeze = Event.model_validate(
        {
            "event_id": "LATE-ATTRITION-FREEZE",
            "kind": "SHOCK_ATTRITION_FREEZE",
            "effective_at": "2026-07-05",
            "recorded_at": "2026-09-15",
            "rationale": "SCENARIO delayed attrition driver revision rejection check",
            "payload": {"from": "2026-07", "to": "2026-09"},
        }
    )
    with pytest.raises(ScenarioError, match="DELAYED_DRIVER_REVISION"):
        E.apply_event(st_init, bad_freeze, None)
    assert E.digest(E.state_view(st_init)) == snap_before

    # 3. Neutral-driver SHOCK_CLIENT_CONTRACT_LOSS dispatches at discovery without altering prior months
    base_res = E.run(sc_base)
    neutral_body = copy.deepcopy(body)
    neutral_body["scenario"]["events"].append(
        {
            "event_id": "NEUTRAL-LOSS-NOTE",
            "kind": "SHOCK_CLIENT_CONTRACT_LOSS",
            "effective_at": "2026-07-05",
            "recorded_at": "2026-10-05",
            "rationale": "SCENARIO neutral delayed contract notice",
            "payload": {
                "line_id": "ADVISORY",
                "from": "2026-07",
                "to": "2026-09",
                "revenue_factor": "1",
            },
        }
    )
    neutral_res = E.run(Scenario.model_validate(neutral_body["scenario"]))
    for m in ("2026-07", "2026-08", "2026-09"):
        assert neutral_res.snapshots[m] == base_res.snapshots[m]

    # 4. Late-recorded A11 & A12 journals stamp Journal.recorded_at (and original_period past close)
    # so ledger.balances(..., known=cutoff) and events_visible_to never leak pre-recording!
    late_act_body = copy.deepcopy(body)
    late_act_body["scenario"]["events"].extend(
        [
            {
                "event_id": "A11-LATE-REC",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": "2026-08-05",
                "recorded_at": "2026-09-20",
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO late-recorded bonus markdown and reserve draw",
                "payload": {
                    "bonus_accrual_markdown_pct": "0.50",
                    "continuity_reserve_draw_usd": "300000",
                    "requires_vote": True,
                    "band": 2,
                },
            },
            {
                "event_id": "A12-LATE-REC",
                "kind": "A12_TARGETED_REDUCTION",
                "effective_at": "2026-08-06",
                "recorded_at": "2026-09-22",
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO late-recorded micro reduction and WY grant clawback",
                "payload": {
                    "mode": "SUB_WARN_MICRO_CUT",
                    "prep_days": 2,
                    "cuts": {
                        "ARU/AMERICAN_RESOURCE_UTILITY/UTILITY_OPS/PREPARER": 14,
                        "RWH/PALE_SUN/FIELD_EXTRACTION/PREPARER": 10,
                    },
                },
            },
        ]
    )
    res_late = E.run(Scenario.model_validate(late_act_body["scenario"]))
    st_late = res_late.final
    assert not E.invariants(st_late, st_late.month)

    a11_js = [j for j in st_late.ledger.journals if j.event_id == "A11-LATE-REC"]
    a12_js = [j for j in st_late.ledger.journals if j.event_id == "A12-LATE-REC"]
    assert a11_js and all(j.recorded_at >= date(2026, 9, 20) for j in a11_js)
    assert all(j.original_period == "2026-08" for j in a11_js if j.period == "2026-08")
    assert a12_js and all(j.recorded_at >= date(2026, 9, 22) for j in a12_js)

    # Prior to recorded_at (e.g. 2026-09-15), neither severance nor reserve draw nor grant clawback leaks!
    bal_before_rec = st_late.ledger.balances(through="2026-08", known=date(2026, 9, 15))
    assert bal_before_rec.get("OPEX:SEVERANCE", Decimal("0")) == Decimal("0")
    assert bal_before_rec.get("OPEX:GRANT_CLAWBACK", Decimal("0")) == Decimal("0")
    assert -bal_before_rec.get("CONTINUITY_RESERVE", Decimal("0")) == Decimal("3200000.00")
    vis_before = E.events_visible_to(st_late, "BOARD_EXEC", date(2026, 9, 15))
    assert not any(ev["event_id"].startswith(("A11-LATE-REC", "A12-LATE-REC")) for ev in vis_before)

    # On/after recorded_at (2026-09-25), all entries become visible cleanly
    bal_after_rec = st_late.ledger.balances(through="2026-08", known=date(2026, 9, 25))
    assert bal_after_rec["OPEX:SEVERANCE"] > Decimal("0")
    assert bal_after_rec["OPEX:GRANT_CLAWBACK"] == Decimal("450000.00")
    assert -bal_after_rec["CONTINUITY_RESERVE"] == Decimal("2900000.00")

