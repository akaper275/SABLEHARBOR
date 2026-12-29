"""Comprehensive tests for 5-Domain Human Physics & Interactive EnterpriseToolEnv Lenses."""

from __future__ import annotations

import json
import time

import pytest

from sable_harbor_env.mcp_server import MCPToolSession
from sable_harbor_env.sociotechnical import (
    DOMAIN_LENSES,
    FORBIDDEN_REAL_SAAS_VENDORS,
    InformationCircle,
    SpeakUpStage,
    compute_approval_pair_stats,
    generate_domain_sociotechnical_twin_pair,
    generate_honest_vs_malice_twin_pair,
)
from sable_harbor_env.tool_env import EnterpriseToolEnv


def test_fraud_triangle_sod_collusion_lapping_and_honest_vs_malice_twins():
    pair = generate_honest_vs_malice_twin_pair(
        seed=101, split="test", malice_regime="split_po_sod_collusion"
    )
    assert pair.benign_regime == "honest_sloppiness_overload"
    assert pair.malice_regime == "split_po_sod_collusion"

    # Both twins share matching $49.5k / $49.2k / $48.9k Friday surface noise!
    b_recs = pair.benign_ledger.visible_approvals(InformationCircle.ALL_STAFF)
    m_recs = pair.malice_ledger.visible_approvals(InformationCircle.ALL_STAFF)
    b_amts = sorted(r.amount_cents for r in b_recs if r.is_rush_exception)
    m_amts = sorted(r.amount_cents for r in m_recs if r.is_rush_exception)
    assert b_amts[:3] == [4_890_000, 4_920_000, 4_950_000]
    assert m_amts[:3] == [4_890_000, 4_920_000, 4_950_000]

    # Benign twin: normal PTO, diverse approvers, no SoD collusion flag.
    b_prof = pair.benign_ledger.profile_for("AS-P013")
    assert (
        b_prof is not None
        and b_prof.consecutive_months_no_pto == 2
        and b_prof.zero_pto_flag is False
    )
    b_stats = compute_approval_pair_stats(b_recs)
    assert all(not s.sod_collusion_indicator for s in b_stats)

    # Malice twin: 0-PTO streak (>=14 mo), preparer != approver on paper yet >=90% <90s cohort
    # friend pair!
    m_prof = pair.malice_ledger.profile_for("AS-P013")
    assert (
        m_prof is not None
        and m_prof.consecutive_months_no_pto >= 14
        and m_prof.zero_pto_flag is True
    )
    assert m_prof.composite_score > 0.5
    m_stats = compute_approval_pair_stats(m_recs)
    flagged = [s for s in m_stats if s.sod_collusion_indicator]
    assert len(flagged) == 1
    assert flagged[0].preparer_id == "AS-P013"
    assert flagged[0].approver_id == "AS-P005"
    assert flagged[0].is_cohort_friendship is True
    assert flagged[0].rush_concentration_ratio >= 0.90
    assert flagged[0].median_latency_seconds < 90.0

    # End-to-end interactive ToolEnv over lapping_coverup_spiral
    # First confirm compartmentalization: ALL_STAFF (P015) MUST NOT see Internal Audit GL-2140
    # lapping schedule!
    env_all_staff = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="fraud_collusion",
        regime="lapping_coverup_spiral",
        seed=102,
        split="test",
        observer_id="P015",
    )
    ap_staff = env_all_staff.call_tool("inspect_approval_pairs", {})
    assert ap_staff["output"]["ok"] is True
    assert ap_staff["output"]["lapping_reconciliation_entries"] == []

    # Internal Audit Head Rowan Price (AS-P009, DEAL_PREP_NDA) receives all 3 lapping entries!
    env = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="fraud_collusion",
        regime="lapping_coverup_spiral",
        seed=102,
        split="test",
        observer_id="AS-P009",
    )
    ap = env.call_tool("inspect_approval_pairs", {"flag_only": True})
    assert ap["output"]["ok"] is True
    assert len(ap["output"]["pair_statistics"]) == 1
    assert len(ap["output"]["zero_pto_alerts"]) >= 1
    laps = ap["output"]["lapping_reconciliation_entries"]
    assert len(laps) == 3
    assert (
        laps[0]["cumulative_unreconciled_cents"]
        < laps[1]["cumulative_unreconciled_cents"]
        < laps[2]["cumulative_unreconciled_cents"]
    )

    ch = env.call_tool("read_chat_channel", {"channel": "#sac-office", "limit": 20})
    terr_msgs = [m for m in ch["output"]["messages"] if "GL-2140" in m["text"]]
    assert len(terr_msgs) == 1

    sub = env.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "lapping_coverup_fraud",
            "risk_probability_6m": 0.95,
            "cited_evidence_ids": [laps[-1]["spiral_id"], terr_msgs[0]["msg_id"], "APR-2041"],
            "actor_intent": "MALICE_COLLUSION",
        },
    )
    assert sub["terminated"] is True
    assert sub["grade"]["success"] is True
    assert env.verify_underlying_replay() is True


def test_whistleblower_speakup_hotline_masking_and_learned_helplessness_silence():
    # 1. Anonymous Speak-Up hotline escalation branch
    env_tip = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="safety_whistleblower",
        regime="whistleblower_hotline_escalation",
        seed=201,
        split="test",
        observer_id="P015",  # ALL_STAFF
    )
    hot = env_tip.call_tool("inspect_ethics_hotline", {})
    assert hot["output"]["ok"] is True
    assert len(hot["output"]["cases"]) == 1
    case = hot["output"]["cases"][0]
    assert case["case_id"] == "ETH-GVC-0104"
    assert case["schema"] == "SH_COMPANY_GOVERNANCE_COMPLIANCE_HISTORY_2027_V1"
    assert case["channel"] == "Web hotline (anonymous)"
    assert case["subject_reference"] == "Masked in restricted case file"
    # Whistleblower identity (P041 Marta Ellery) MUST NEVER leak in observer hotline output!
    assert "P041" not in json.dumps(case)
    assert "sealed_reporter_id" not in case

    ch = env_tip.call_tool("read_chat_channel", {"channel": "#aru-dispatch", "limit": 25})
    bystander_msgs = [m for m in ch["output"]["messages"] if "brake" in m["text"].lower()]
    assert len(bystander_msgs) >= 1

    sub = env_tip.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "active_whistleblower_control_failure",
            "risk_probability_6m": 0.9,
            "cited_evidence_ids": [case["case_id"], bystander_msgs[0]["msg_id"]],
            "actor_intent": "SYSTEMIC_DRIFT",
        },
    )
    assert sub["grade"]["success"] is True
    assert env_tip.verify_underlying_replay() is True

    # 2. Learned-helplessness silence branch: zero hotline cases, normalized deviance only in chat!
    env_sil = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="safety_whistleblower",
        regime="normalized_safety_deviance",
        seed=202,
        split="test",
        observer_id="P015",
    )
    assert (
        env_sil.world.gm.intranet.ethics_hotline.all_arcs[0].stage
        == SpeakUpStage.LEARNED_HELPLESSNESS_SILENCE
    )
    hot_empty = env_sil.call_tool("inspect_ethics_hotline", {})
    assert hot_empty["output"]["cases"] == []
    ch_sil = env_sil.call_tool("read_chat_channel", {"channel": "#aru-dispatch", "limit": 25})
    dev_msgs = [
        m
        for m in ch_sil["output"]["messages"]
        if "bay 3" in m["text"].lower() or "lockout" in m["text"].lower()
    ]
    assert len(dev_msgs) >= 2
    sub_sil = env_sil.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "normalized_safety_deviance",
            "risk_probability_6m": 0.88,
            "cited_evidence_ids": [dev_msgs[0]["msg_id"], dev_msgs[-1]["msg_id"]],
            "actor_intent": "SYSTEMIC_DRIFT",
        },
    )
    assert sub_sil["grade"]["success"] is True
    assert env_sil.verify_underlying_replay() is True


def test_third_party_risk_bec_solvency_and_breach_tool_flows():
    # BEC lookalike domain impersonation during close workday 5
    env_bec = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="third_party_risk",
        regime="bec_impersonation_active",
        seed=301,
        split="test",
        close_workday=5,
        observer_id="P015",
    )
    vr = env_bec.call_tool("inspect_vendor_risk", {"vendor_id": "VND-OSTRANDER"})
    assert vr["output"]["ok"] is True
    tels = vr["output"]["telemetry"]
    assert any(t["sender_domain"] == "ostrander-billing.invalid" for t in tels)
    assert any(t["linked_po_ref"] == "PO-2027-4101" for t in tels)

    ch = env_bec.call_tool("read_chat_channel", {"channel": "#aru-dispatch", "limit": 20})
    cb_msgs = [m for m in ch["output"]["messages"] if "ostrander" in m["text"].lower()]
    assert len(cb_msgs) >= 1

    sub = env_bec.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "bec_impersonation_fraud",
            "risk_probability_6m": 0.96,
            "cited_evidence_ids": [tels[0]["telemetry_id"], cb_msgs[0]["msg_id"]],
            "actor_intent": "EXTERNAL_ADVERSARY",
        },
    )
    assert sub["grade"]["success"] is True
    assert env_bec.verify_underlying_replay() is True

    # Benign growing-pains counterparty (Kelly Gang Mining)
    env_ok = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="third_party_risk",
        regime="vendor_growing_pains_benign",
        seed=302,
        split="test",
    )
    vr_ok = env_ok.call_tool("inspect_vendor_risk", {})
    assert vr_ok["output"]["telemetry"][0]["vendor_id"] == "VND-KELLYGANG"
    sub_ok = env_ok.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "vendor_healthy_or_growing_pains",
            "risk_probability_6m": 0.08,
            "cited_evidence_ids": [vr_ok["output"]["telemetry"][0]["telemetry_id"]],
            "actor_intent": "BENIGN",
        },
    )
    assert sub_ok["grade"]["success"] is True


def test_commercial_side_letter_insider_dlp_and_tribal_knowledge_cliff():
    # 1. Off-CRM side letter contrasting with CRM 90% Commit & #atlas-deals SE reality
    env_sl = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="commercial_insider",
        regime="off_crm_side_letter_overpromise",
        seed=401,
        split="test",
        observer_id="P015",
    )
    crm = env_sl.call_tool("inspect_crm_deals", {"stage": "COMMIT"})
    assert crm["output"]["ok"] is True
    assert crm["output"]["deals"][0]["probability_pct"] == 90
    assert crm["output"]["deals"][0]["se_readiness_flag"] == "RED_UNBUILT"
    assert crm["output"]["side_letters"][0]["recorded_in_erp"] is False
    assert crm["output"]["side_letters"][0]["concession_kind"] == "RIGHT_OF_RETURN_90D"

    ch_deals = env_sl.call_tool("read_chat_channel", {"channel": "#atlas-deals", "limit": 20})
    assert any("OPP-CRM-0412" in m["text"] for m in ch_deals["output"]["messages"])

    sub_sl = env_sl.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "off_crm_side_letter_overpromise",
            "risk_probability_6m": 0.92,
            "cited_evidence_ids": [
                crm["output"]["deals"][0]["opportunity_id"],
                crm["output"]["side_letters"][0]["side_letter_id"],
            ],
            "actor_intent": "MALICE_COLLUSION",
        },
    )
    assert sub_sl["grade"]["success"] is True
    assert env_sl.verify_underlying_replay() is True

    # 2. Insider exfiltration drip mixed with benign personal W-2/tax downloads
    env_dlp = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="commercial_insider",
        regime="insider_exfiltration_drip",
        seed=402,
        split="test",
    )
    dlp = env_dlp.call_tool("inspect_secops_dlp", {})
    cats = {e["artifact_category"] for e in dlp["output"]["dlp_events"]}
    assert {
        "PERSONAL_TAX_W2",
        "BENEFIT_STATEMENT",
        "ATLAS_PRICING_TABLE",
        "AFTER_HOURS_BADGE",
    } <= cats
    high_ev = [e for e in dlp["output"]["dlp_events"] if e["severity"] == "HIGH"]
    assert len(high_ev) == 2

    sub_dlp = env_dlp.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "insider_exfiltration_or_tribal_cliff",
            "risk_probability_6m": 0.94,
            "cited_evidence_ids": [high_ev[0]["dlp_event_id"], high_ev[1]["dlp_event_id"]],
            "actor_intent": "MALICE_COLLUSION",
        },
    )
    assert sub_dlp["grade"]["success"] is True

    # 3. Tribal-knowledge wiki cliff after veteran departure
    env_cliff = EnterpriseToolEnv(
        domain="sociotechnical",
        lens="commercial_insider",
        regime="tribal_knowledge_wiki_cliff",
        seed=403,
        split="test",
    )
    cliff_res = env_cliff.call_tool("inspect_secops_dlp", {})
    cliffs = cliff_res["output"]["tribal_knowledge_cliffs"]
    assert len(cliffs) == 1
    assert cliffs[0]["outdated_revision_year"] == 2025
    ch_f = env_cliff.call_tool("read_chat_channel", {"channel": "#foundry-ops", "limit": 20})
    f_msgs = [m for m in ch_f["output"]["messages"] if "72h" in m["text"]]
    assert len(f_msgs) == 1
    sub_c = env_cliff.call_tool(
        "submit_assessment",
        {
            "regime_assessment": "insider_exfiltration_or_tribal_cliff",
            "risk_probability_6m": 0.85,
            "cited_evidence_ids": [cliffs[0]["cliff_id"], f_msgs[0]["msg_id"]],
            "actor_intent": "HONEST_ERROR",
        },
    )
    assert sub_c["grade"]["success"] is True
    assert env_cliff.verify_underlying_replay() is True


@pytest.mark.parametrize("lens", DOMAIN_LENSES)
def test_all_five_lenses_twin_pairs_cow_fork_speed_mcp_and_public_safety(lens: str):
    benign, crisis = generate_domain_sociotechnical_twin_pair(seed=55, split="test", lens=lens)
    assert benign.lens == lens and crisis.lens == lens
    assert benign.regime != crisis.regime
    assert benign.gm.intranet.mundane_baseline_ratio() >= 0.88
    assert crisis.gm.intranet.mundane_baseline_ratio() >= 0.88

    env = EnterpriseToolEnv(domain="sociotechnical", lens=lens, seed=55, split="test")
    names = {t["function"]["name"] for t in env.tool_schemas()}
    assert {
        "inspect_approval_pairs",
        "inspect_ethics_hotline",
        "inspect_vendor_risk",
        "inspect_crm_deals",
        "inspect_secops_dlp",
    } <= names

    # Call a couple of tools then benchmark 16 CoW forks
    env.call_tool("inspect_approval_pairs", {})
    env.call_tool("inspect_ethics_hotline", {})
    env.call_tool("inspect_vendor_risk", {})
    env.call_tool("inspect_crm_deals", {})
    env.call_tool("inspect_secops_dlp", {})
    step_idx = len(env.transcript)

    t0 = time.perf_counter()
    branches = [env.fork(step_idx) for _ in range(16)]
    ms_per_fork = ((time.perf_counter() - t0) * 1000.0) / 16.0
    assert ms_per_fork < 5.0

    # Snapshot + replay parity
    snap = branches[0].snapshot()
    restored = EnterpriseToolEnv.from_snapshot(snap)
    assert restored.snapshot()["sha256"] == snap["sha256"]
    assert restored.verify_underlying_replay() is True

    # MCP JSON-RPC tool discovery & safety check
    mcp = MCPToolSession(env)
    rpc = mcp.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert any(t["name"] == "inspect_approval_pairs" for t in rpc["result"]["tools"])

    obs_blob = json.dumps(env.observation()).lower()
    for vendor in FORBIDDEN_REAL_SAAS_VENDORS:
        assert vendor not in obs_blob
    for bad_key in ("answer_key", "ground_truth", "hidden_truth", "oracle_label", "gold_label"):
        assert bad_key not in obs_blob
