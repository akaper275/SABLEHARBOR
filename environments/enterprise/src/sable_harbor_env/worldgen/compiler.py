"""ProceduralWorldCompiler: bridges WorldPackSpec ('Enterprise MJCF') to execution engines.

Compiles any validated ``WorldPackSpec`` (or ``(archetype, seed, split)`` tuple) into:
  1. Executable Strategic v3 Scenario & forks (double-entry GL, WorkforceCohorts,
     unleveraged/leveraged ESOP, trapped cash, board politics).
  2. Executable Living Counterparty/TPRM world (compatible with
     ``counterparty_tprm.telemetry_visible_at`` and ``counterparty_risk_snapshot``).
  3. Executable ``SocioTechnicalGM``-compatible 4-layer ``SocialTrustGraph`` and
     bounded ``ActorEpistemicState`` roster.
  4. ReportLab/OpenPyXL/Pillow-compatible ``BrandSpec`` registry.
  5. Automated double-entry, tax, governance, social-graph, and public-safety
     invariant verification report.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from ..sociotechnical.state import (
    ActorEpistemicState,
    BeliefMap,
    CanonPersonSpec,
    InformationCircle,
    ScarTissueAxis,
    SocialEdge,
    SocialLayer,
    SocialTrustGraph,
)
from ..strategic import engine as E
from ..strategic import ledger as L
from ..strategic.counterparty_tprm import (
    COUNTERPARTY_TRAJECTORIES,
    TPRM_ENGINE_VERSION,
    CounterpartyProfile,
    CounterpartySpec,
    CounterpartyTrajectory,
    CounterpartyWorldState,
    _emit_trajectory_telemetry,
    _project_counterparty_impact,
)
from ..strategic.schema import Scenario, money
from .archetypes import (
    ARCHETYPE_CATALOG,
    build_archetype_worldpack,
    sable_harbor_reference_worldpack,
)
from .brand_gen import check_brand_trademark_safety
from .spec import (
    ArchetypeId,
    CapStructureKind,
    WorldPackError,
    WorldPackSpec,
    load_worldpack,
)

COMPILER_VERSION = "worldgen-compiler-1"

# Forbidden semantic field names matching public safety scanner
_FORBIDDEN_SEMANTIC_KEYS: frozenset[str] = frozenset(
    {
        "answer_key",
        "ground_truth",
        "hidden_truth",
        "oracle_label",
        "evaluator_label",
        "expected_answer",
        "gold_label",
        "private_label",
    }
)
_WORKSTATION_PATH_RE = re.compile(
    r"(/home/[a-zA-Z0-9._-]+/|/Users/[a-zA-Z0-9._-]+/|C:\\\\Users\\\\)"
)
_RAW_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Minimal valid public canon binding used by Strategic v3 Scenario validation
_PUBLIC_CANON_HEADER: dict[str, Any] = {
    "public_repository": "akaper275/SABLEHARBOR",
    "public_commit": "6dc163b85b6ee9ed6c3617996ea400e3a75c53e9",
    "facts": [
        {
            "fact_id": "PUBLIC_LEGAL_NAME",
            "path": "enterprise/closeout/source/capital_register.json",
            "json_pointer": "/legal_name",
            "value": "Sable Harbor, LLC",
            "fact_state": "LOCKED",
        }
    ],
}


def _digest(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _quarter_end_dates(start: date, months: int) -> list[date]:
    out: list[date] = []
    start_m = L.next_month(start.strftime("%Y-%m"), 1)
    for idx in range(months):
        mk = L.next_month(start_m, idx)
        if int(mk.split("-")[1]) in (3, 6, 9, 12):
            out.append(L.month_end(mk))
    return out


def _director_incentives(posture: str) -> list[dict[str, Any]]:
    if posture == "FOUNDER":
        return [
            {
                "matter_class": "CAPITAL_PROJECT",
                "rationale": "Founder supports growth capital within prudent cash headroom.",
                "clauses": [
                    {
                        "when": {"cmp": ["info.projected_min_headroom_after", ">=", 2000000]},
                        "vote": "YES",
                    }
                ],
            },
            {
                "matter_class": "WORKFORCE_RESTRUCTURING",
                "rationale": "Founder opposes mass layoffs unless entity cash shortfall is severe.",
                "clauses": [
                    {"when": {"cmp": ["info.entity_cash_shortfall", ">", 5000000]}, "vote": "YES"},
                    {"when": {"cmp": ["info.entity_cash_shortfall", "<=", 5000000]}, "vote": "NO"},
                ],
            },
            {
                "matter_class": "CONTINUITY_RESERVE_DRAW",
                "rationale": "Founder favors continuity reserve draw over headcount cuts.",
                "clauses": [
                    {"when": {"cmp": ["info.continuity_reserve_remaining", ">", 0]}, "vote": "YES"}
                ],
            },
        ]
    if posture == "HAWK":
        return [
            {
                "matter_class": "CAPITAL_PROJECT",
                "rationale": "Financial hawk enforces strict liquidity buffer on capital outlays.",
                "clauses": [
                    {
                        "when": {"cmp": ["info.projected_min_headroom_after", ">=", 8000000]},
                        "vote": "YES",
                    }
                ],
            },
            {
                "matter_class": "WORKFORCE_RESTRUCTURING",
                "rationale": (
                    "Financial hawk supports opex restructuring when cash headroom tightens."
                ),
                "clauses": [
                    {
                        "when": {"cmp": ["info.projected_min_headroom_after", "<", 12000000]},
                        "vote": "YES",
                    }
                ],
            },
            {
                "matter_class": "COMPENSATION_ESOP_POLICY",
                "rationale": (
                    "Financial hawk supports installment switch when repurchase coverage weakens."
                ),
                "clauses": [
                    {"when": {"cmp": ["info.esop_repurchase_coverage", "<", "2.5"]}, "vote": "YES"}
                ],
            },
        ]
    # MODERATE independent
    return [
        {
            "matter_class": "CAPITAL_PROJECT",
            "rationale": "Independent supports balanced capital cases with adequate headroom.",
            "clauses": [
                {
                    "when": {"cmp": ["info.projected_min_headroom_after", ">=", 4000000]},
                    "vote": "YES",
                }
            ],
        },
        {
            "matter_class": "WORKFORCE_RESTRUCTURING",
            "rationale": "Independent approves restructuring only under substantiated cash stress.",
            "clauses": [
                {"when": {"cmp": ["info.entity_cash_shortfall", ">", 1500000]}, "vote": "YES"}
            ],
        },
        {
            "matter_class": "CONTINUITY_RESERVE_DRAW",
            "rationale": (
                "Independent approves continuity reserve draw during liquidity compression."
            ),
            "clauses": [
                {"when": {"cmp": ["info.continuity_reserve_remaining", ">", 0]}, "vote": "YES"}
            ],
        },
    ]


def compile_to_strategic_scenario(
    spec: WorldPackSpec,
    *,
    periods: int = 12,
    regime: str = "quiet_expansion",
) -> dict[str, Any]:
    """Bridge a ``WorldPackSpec`` into an executable Strategic v3 Scenario + forks payload."""
    if not (3 <= periods <= 36):
        raise WorldPackError(f"periods must be in [3, 36], got {periods}")

    book_map: dict[str, str] = {}
    seen_books: set[str] = set()
    for ent in spec.entities:
        if ent.strategic_book_id in seen_books:
            raise WorldPackError(
                f"Duplicate strategic_book_id {ent.strategic_book_id!r} in WorldPack "
                f"{spec.world_id}"
            )
        seen_books.add(ent.strategic_book_id)
        book_map[ent.entity_id] = ent.strategic_book_id

    basis = {
        "fact_state": "SCENARIO",
        "rationale": (
            f"Compiled deterministically from WorldPack {spec.world_id} ({spec.archetype})."
        ),
    }

    start_month = L.next_month(spec.start_date.strftime("%Y-%m"), 1)
    months_list = [L.next_month(start_month, i) for i in range(periods)]

    # 1. Entities
    entities_out: list[dict[str, Any]] = []
    for ent in spec.entities:
        entities_out.append(
            {
                "entity_id": ent.strategic_book_id,
                "legal_name": ent.legal_name,
                "jurisdiction": ent.jurisdiction,
                "parent": book_map[ent.parent_entity_id] if ent.parent_entity_id else None,
                "ownership_pct": ent.ownership_pct,
                "federal_taxpayer": ent.federal_taxpayer,
                "employer": ent.employer,
                "basis": basis,
            }
        )

    # 2. Holders & Designations
    holders_out = [
        {
            "holder_id": h.holder_id,
            "name": h.name,
            "units": h.units,
            "basis": basis,
        }
        for h in spec.cap_table.holders
    ]
    designations_out = [
        {
            "holder_id": h.holder_id,
            "director_id": h.designates_director_id,
            "threshold_units": h.designation_threshold_units or 1_000_000,
            "effective_from": spec.start_date.isoformat(),
            "basis": basis,
        }
        for h in spec.cap_table.holders
        if h.designates_director_id
    ]

    # 3. Debt Instruments
    q_dates = _quarter_end_dates(spec.start_date, periods)
    instruments_out: list[dict[str, Any]] = []
    debt_by_book: dict[str, list[tuple[str, Decimal]]] = {}
    for df in spec.cap_table.debt_facilities:
        b_book = book_map[df.borrower_entity_id]
        principal = money(df.opening_principal_usd)
        q_amt = money(df.quarterly_principal_usd)
        sched: list[dict[str, str]] = []
        rem = principal
        for qd in q_dates:
            if q_amt > 0 and rem > 0:
                pay = min(q_amt, rem)
                sched.append({"date": qd.isoformat(), "amount": f"{pay:.2f}"})
                rem -= pay
        covs = []
        if df.min_cash_covenant_usd is not None:
            covs.append(
                {
                    "covenant_id": f"COV_{df.instrument_id}_CASH",
                    "metric": "CONSOLIDATED_CASH",
                    "op": ">=",
                    "threshold": df.min_cash_covenant_usd,
                    "frequency": "QUARTERLY",
                    "basis": basis,
                }
            )
        instruments_out.append(
            {
                "instrument_id": df.instrument_id,
                "borrower": b_book,
                "kind": "TERM_LOAN",
                "lender": df.lender_name,
                "opening_principal": df.opening_principal_usd,
                "rate": df.rate,
                "day_count": "ACT/365",
                "interest_settlement": "MONTHLY",
                "principal_schedule": sched,
                "maturity": df.maturity_date.isoformat(),
                "covenants": covs,
                "accrued_from": spec.start_date.isoformat(),
                "security": "Ring-fenced subsidiary assets"
                if df.ring_fences_borrower
                else "Senior secured",
                "basis": basis,
            }
        )
        debt_by_book.setdefault(b_book, []).append((df.instrument_id, principal))

    # 4. Business Lines
    lines_out: list[dict[str, Any]] = []
    ar_by_book: dict[str, Decimal] = {}
    line_wage_map: dict[str, tuple[str, str]] = {}
    for ln in spec.business_lines:
        l_book = book_map[ln.entity_id]
        line_wage_map[ln.line_id] = (ln.quarterly_base_wage_usd, ln.target_bonus_pct)
        rev_d = money(ln.monthly_revenue_usd)
        opex_d = money(ln.monthly_opex_usd)
        capex_d = money(ln.monthly_capex_usd)
        plan_rows = []
        for idx, mk in enumerate(months_list):
            # Subtle stress compression on non-expansion regimes while staying solvent
            rev_factor = Decimal("1.00")
            if regime in ("esop_covenant_squeeze", "failed_silent_attrition") and idx >= 3:
                rev_factor = Decimal("0.91")
            elif regime == "buffer_absorbed_stress" and idx >= 3:
                rev_factor = Decimal("0.95")
            plan_rows.append(
                {
                    "month": mk,
                    "revenue": f"{(rev_d * rev_factor).quantize(Decimal('0.01'))}",
                    "operating_cost": f"{opex_d:.2f}",
                    "capex": f"{capex_d:.2f}",
                }
            )
        lines_out.append(
            {
                "line_id": ln.line_id,
                "entity_id": l_book,
                "status": "OPERATING",
                "plan": plan_rows,
                "run_rate_after": plan_rows[-1],
                "collection_lag_months": ln.collection_lag_months,
                "basis": basis,
            }
        )
        if ln.collection_lag_months >= 1 and rev_d > 0:
            ar_by_book[l_book] = ar_by_book.get(l_book, Decimal("0.00")) + rev_d

    # 5. Balanced Opening Trial Balance & Month-1 Opening AR Settlements
    opening_balances: dict[str, dict[str, str]] = {}
    opening_settlements: list[dict[str, Any]] = []
    first_settle_date = date(int(start_month[:4]), int(start_month[5:7]), 15)
    for ent in spec.entities:
        b_book = ent.strategic_book_id
        cash_d = money(ent.opening_cash_usd)
        ppe_d = money(ent.opening_ppe_usd)
        ar_d = ar_by_book.get(b_book, Decimal("0.00"))
        bal: dict[str, str] = {"CASH": f"{cash_d:.2f}"}
        net_assets = cash_d
        if ppe_d > 0:
            bal["PPE"] = f"{ppe_d:.2f}"
            net_assets += ppe_d
        if ar_d > 0:
            bal["AR"] = f"{ar_d:.2f}"
            net_assets += ar_d
            opening_settlements.append(
                {
                    "date": first_settle_date.isoformat(),
                    "entity_id": b_book,
                    "debit": "CASH",
                    "credit": "AR",
                    "amount": f"{ar_d:.2f}",
                    "memo": f"Opening AR collection ({b_book})",
                }
            )
        for iid, princ in debt_by_book.get(b_book, []):
            bal[f"DEBT:{iid}"] = f"{-princ:.2f}"
            net_assets -= princ
        bal["PAID_IN_CAPITAL"] = f"{-net_assets:.2f}"
        opening_balances[b_book] = bal

    # 6. Seats & Directors
    staff_by_id = {p.person_id: p for p in spec.staff}
    hold_book = spec.entities[0].strategic_book_id
    sub_book = book_map[spec.governance.sub_head_entity_id]
    seats_out = [
        {
            "seat": "CEO",
            "entity_id": hold_book,
            "person": staff_by_id[spec.governance.ceo_person_id].name,
            "start": "2020-01-01",
            "basis": basis,
        },
        {
            "seat": "CFO",
            "entity_id": hold_book,
            "person": staff_by_id[spec.governance.cfo_person_id].name,
            "start": "2023-01-01",
            "basis": basis,
        },
        {
            "seat": "GC",
            "entity_id": hold_book,
            "person": staff_by_id[spec.governance.gc_person_id].name,
            "start": "2022-01-01",
            "basis": basis,
        },
        {
            "seat": "SUB_HEAD",
            "entity_id": sub_book,
            "person": staff_by_id[spec.governance.sub_head_person_id].name,
            "start": "2021-01-01",
            "basis": basis,
        },
    ]
    directors_out = [
        {
            "director_id": d.director_id,
            "name": d.name,
            "seat_class": d.seat_class,
            "designating_holder": d.designating_holder,
            "committees": list(d.committees),
            "chairs": list(d.chairs),
            "is_ceo": d.is_ceo,
            "incentives": _director_incentives(d.posture),
            "basis": basis,
        }
        for d in spec.governance.directors
    ]

    # 7. WorkforceCohorts grouped cleanly by (book, line_id, tier, bargaining_unit)
    site_jur = {s.site_id: s.jurisdiction for s in spec.sites}
    grouped_staff: dict[tuple[str, str, str, str], list[Any]] = {}
    for p in spec.staff:
        key = (book_map[p.entity_id], p.line_id, p.tier, p.bargaining_unit)
        grouped_staff.setdefault(key, []).append(p)

    cohorts_out: list[dict[str, Any]] = []
    for (b_book, lid, tier, bu), members in sorted(grouped_staff.items()):
        qwage, bonus_pct = line_wage_map.get(lid, ("34000.00", "0.14"))
        if tier == "MANAGER":
            qwage = f"{(money(qwage) * Decimal('1.25')).quantize(Decimal('0.01'))}"
        elif tier == "CONTRACTOR":
            bonus_pct = "0.0"
        sample_jur = site_jur.get(members[0].site_id, "CA")
        c_site = (
            "WYOMING"
            if sample_jur == "WY"
            else ("SACRAMENTO_CA" if sample_jur == "CA" else "REMOTE_US")
        )
        cohorts_out.append(
            {
                "cohort_id": f"COH_{b_book}_{lid}_{tier}_{bu}",
                "entity_id": b_book,
                "line_id": lid,
                "function": lid.lower(),
                "tier": tier,
                "bargaining_unit": bu,
                "site": c_site,
                "opening_headcount": len(members),
                "target_utilization": "0.82" if tier in ("PREPARER", "REVIEWER") else "0.75",
                "realization_rate": "0.95",
                "quarterly_base_wage": qwage,
                "target_bonus_pct": bonus_pct,
                "open_requisitions": 1 if tier == "PREPARER" else 0,
                "pending_offers": 0,
                "base_annual_attrition": "0.12" if bu == "NONE" else "0.06",
                "withholding_rate": "0.22",
                "basis": basis,
            }
        )

    # 8. ESOP Trust Spec (when cap structure is ESOP_UNLEVERAGED or ESOP_LEVERAGED)
    esop_out: dict[str, Any] | None = None
    if spec.cap_table.structure in ("ESOP_UNLEVERAGED", "ESOP_LEVERAGED"):
        is_lev = spec.cap_table.structure == "ESOP_LEVERAGED"
        lev_loan = next(
            (d.instrument_id for d in spec.cap_table.debt_facilities if d.is_esop_loan), None
        )
        put_month = months_list[min(5, len(months_list) - 1)]
        esop_out = {
            "mode": "LEVERAGED" if is_lev else "UNLEVERAGED",
            "trust_holder_id": spec.cap_table.esop_holder_id,
            "sponsoring_entity_id": hold_book,
            "allocated_vested_units": spec.cap_table.esop_allocated_vested_units,
            "allocated_unvested_units": spec.cap_table.esop_allocated_unvested_units,
            "unallocated_suspense_units": spec.cap_table.esop_unallocated_suspense_units,
            "leveraged_loan_instrument_id": lev_loan if is_lev else None,
            "annual_valuation_month": 12,
            "opening_unit_price": spec.cap_table.opening_unit_price_usd,
            "repurchase_put_schedule": [
                {
                    "month": put_month,
                    "retiring_departing_units": 320_000,
                    "diversification_401a28_units": 180_000,
                }
            ],
            "esop_cash_reserve": "1250000.00",
            "distribution_mode": "LUMP_SUM",
            "auto_installment_switch_coverage": "1.60",
            "put_units_per_separated_employee": 25_000,
            "basis": basis,
        }

    # 9. Liquidity Policy & Labor Market Path
    entity_min_cash = {ent.strategic_book_id: ent.min_operating_cash_usd for ent in spec.entities}
    ring_books = [ent.strategic_book_id for ent in spec.entities if ent.ring_fenced]
    wy_jur = next((j for j in spec.jurisdictions if j.code == "WY"), None)
    liquidity_out = {
        "entity_min_operating_cash": entity_min_cash,
        "intercompany_upstream_consent_required": ring_books,
        "lender_consented_upstreams": [],
        "continuity_reserve_opening_usd": spec.governance.continuity_reserve_opening_usd,
        "continuity_reserve_entity": hold_book,
        "window_dressing_enabled": True,
        "window_dressing_headroom_trigger_usd": "6000000.00",
        "window_dressing_hold_share": "0.22",
        "wy_grant_retention_floor_pct": wy_jur.grant_clawback_floor_pct if wy_jur else "0.85",
        "wy_grant_clawback_usd": wy_jur.grant_clawback_usd if wy_jur else "0.00",
        "bonus_payout_month": 3,
        "basis": basis,
    }

    labor_path = [
        {
            "month": months_list[0],
            "to_month": months_list[min(2, len(months_list) - 1)],
            "outside_absorption_index": "BROAD",
            "peer_layoff_wave_active": False,
            "basis": basis,
        }
    ]
    if len(months_list) > 3:
        late_abs = (
            "FROZEN"
            if regime in ("failed_silent_attrition", "esop_covenant_squeeze")
            else "SELECTIVE"
        )
        labor_path.append(
            {
                "month": months_list[3],
                "to_month": months_list[-1],
                "outside_absorption_index": late_abs,
                "peer_layoff_wave_active": late_abs == "FROZEN",
                "basis": basis,
            }
        )

    scen_id = re.sub(r"[^A-Z0-9_-]+", "_", f"WP_{spec.world_id}".upper())[:72]
    scenario_dict: dict[str, Any] = {
        "classification": "SCENARIO_COMPANY_PATH",
        "scenario_id": scen_id,
        "scenario_version": "1.0.0",
        "generator_version": COMPILER_VERSION,
        "seed": spec.seed,
        "mode": "DETERMINISTIC",
        "purpose": f"Compiled WorldPack ({spec.archetype} / {spec.split} / seed={spec.seed}).",
        "canon": _PUBLIC_CANON_HEADER,
        "start": spec.start_date.isoformat(),
        "months": periods,
        "entities": entities_out,
        "holders": holders_out,
        "designations": designations_out,
        "instruments": instruments_out,
        "lines": lines_out,
        "opening": {
            "as_of": spec.start_date.isoformat(),
            "balances": opening_balances,
            "reported_quarters": [],
            "settlements": opening_settlements,
            "basis": basis,
        },
        "seats": seats_out,
        "directors": directors_out,
        "materiality": {
            "overall": "500000.00",
            "performance": "375000.00",
            "clearly_trivial": "25000.00",
            "benchmark": f"WorldPack compiled evaluation materiality ({spec.archetype})",
            "basis": basis,
        },
        "policy": {
            "close_workday": spec.governance.close_workday,
            "support_target_band2": spec.governance.support_target_band2,
            "support_target_band3": spec.governance.support_target_band3,
            "min_independents": spec.governance.min_independents,
            "projection_months": min(18, max(6, periods)),
            "liquidity_watch_headroom": "5000000.00",
            "basis": basis,
        },
        "workforce_cohorts": cohorts_out,
        "esop": esop_out,
        "liquidity_policy": liquidity_out,
        "labor_market_path": labor_path,
    }

    # Validate immediately against Strategic v3 Pydantic schema
    Scenario.model_validate(scenario_dict)

    # Provide a clean executable A11 buffer fork for branching/rollout testing
    fork_eff = (spec.start_date + timedelta(days=75)).isoformat()
    forks = {
        "BUFFER_BACKFILL_FREEZE": [
            {
                "event_id": "A11_WP_BACKFILL_FREEZE",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": fork_eff,
                "sponsor": spec.governance.directors[0].director_id,
                "rationale": "Compiled WorldPack workforce buffer test action (backfill freeze).",
                "payload": {
                    "buffer_kind": "BACKFILL_FREEZE",
                    "entity_id": hold_book,
                    "scope_line_ids": [ln.line_id for ln in spec.business_lines[:2]],
                    "duration_months": 3,
                },
            }
        ]
    }

    return {
        "scenario": scenario_dict,
        "forks": forks,
        "worldpack_meta": {
            "world_id": spec.world_id,
            "fingerprint": spec.fingerprint(),
            "archetype": spec.archetype,
            "cap_structure": spec.cap_table.structure,
            "entity_to_strategic_book": book_map,
            "regime": regime,
        },
    }


def compile_to_counterparty_world(
    spec: WorldPackSpec,
    *,
    periods: int = 12,
    primary_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
    primary_counterparty_id: str | None = None,
    fork_month_index: int | None = None,
) -> dict[str, Any]:
    """Compile a WorldPack's counterparties into a living bitemporal TPRM world.

    The returned dict conforms 100% to ``CounterpartyWorldState.to_dict()`` and works
    directly with ``counterparty_tprm.telemetry_visible_at`` and
    ``counterparty_tprm.counterparty_risk_snapshot``.
    """
    if primary_trajectory not in COUNTERPARTY_TRAJECTORIES:
        raise WorldPackError(f"Unsupported counterparty trajectory {primary_trajectory!r}")

    book_map = {e.entity_id: e.strategic_book_id for e in spec.entities}
    start_month = L.next_month(spec.start_date.strftime("%Y-%m"), 1)
    months = [L.next_month(start_month, i) for i in range(periods)]

    cp_specs: list[CounterpartySpec] = []
    for raw_cp in spec.counterparties:
        cp_specs.append(
            CounterpartySpec(
                counterparty_id=raw_cp.counterparty_id,
                legal_name=raw_cp.legal_name,
                short_name=raw_cp.short_name,
                role=raw_cp.role,
                tier=raw_cp.tier,
                entity_id=book_map[raw_cp.entity_id],
                line_id=raw_cp.line_id,
                site="WYOMING" if raw_cp.jurisdiction == "WY" else "SACRAMENTO_CA",
                legitimate_domain=raw_cp.legitimate_domain,
                lookalike_domain=raw_cp.lookalike_domain,
                monthly_contract_usd=raw_cp.monthly_contract_usd,
                handles_pii=raw_cp.handles_pii,
                safety_regulator=raw_cp.safety_regulator,
                canon_ref=f"worldpack:{spec.world_id}/{raw_cp.counterparty_id}",
            )
        )

    chosen_primary = primary_counterparty_id or cp_specs[0].counterparty_id
    if not any(c.counterparty_id == chosen_primary for c in cp_specs):
        raise WorldPackError(f"Unknown primary_counterparty_id {chosen_primary!r}")

    rng = random.Random(f"{COMPILER_VERSION}:tprm:{spec.world_id}:{primary_trajectory}:{spec.seed}")
    profiles: dict[str, CounterpartyProfile] = {}
    all_signals = []
    impacts = {}

    for idx, cp in enumerate(cp_specs):
        traj: CounterpartyTrajectory = (
            primary_trajectory if cp.counterparty_id == chosen_primary else "HEALTHY"
        )
        po_num = f"PO-2026-{4200 + (spec.seed % 700) + idx * 11}"
        po_amt = L.cents(money(cp.monthly_contract_usd) * Decimal("0.85"))
        sigs, onset_m = _emit_trajectory_telemetry(
            cp,
            traj,
            months,
            po_num,
            po_amt,
            rng,
            seed=spec.seed,
            fork_month_index=fork_month_index,
        )
        all_signals.extend(sigs)
        impacts[cp.counterparty_id] = _project_counterparty_impact(
            cp, traj, onset_m, po_amt, months[-1], spec.seed
        )
        soc2_state = (
            "OVERDUE_60D_PLUS"
            if traj == "UNDISCLOSED_BREACH"
            else "BRIDGE_DELAYED"
            if traj
            in ("GROWING_PAINS_BENIGN", "SILENT_SOLVENCY_COLLAPSE", "COVERT_DISTRESSED_ROLLUP")
            else "CURRENT"
        )
        coi_state = "EXPIRED" if traj == "SILENT_SOLVENCY_COLLAPSE" else "CURRENT"
        profiles[cp.counterparty_id] = CounterpartyProfile(
            spec=cp,
            trajectory=traj,
            onset_month=onset_m,
            open_po_number=po_num,
            open_po_amount_usd=str(po_amt),
            soc2_status=soc2_state,
            coi_status=coi_state,
        )

    all_signals.sort(key=lambda s: (s.known_at, s.recorded_at, s.signal_id))
    body_for_hash = {
        "version": TPRM_ENGINE_VERSION,
        "seed": spec.seed,
        "split": spec.split,
        "start_month": start_month,
        "periods": periods,
        "primary_counterparty_id": chosen_primary,
        "primary_trajectory": primary_trajectory,
        "profiles": {k: v.to_dict() for k, v in sorted(profiles.items())},
        "telemetry": [t.to_dict() for t in all_signals],
        "impacts": {k: v.to_dict() for k, v in sorted(impacts.items())},
    }
    world = CounterpartyWorldState(
        version=TPRM_ENGINE_VERSION,
        seed=spec.seed,
        split=spec.split,
        start_month=start_month,
        periods=periods,
        primary_counterparty_id=chosen_primary,
        primary_trajectory=primary_trajectory,
        profiles=profiles,
        telemetry=tuple(all_signals),
        impacts=impacts,
        state_sha256=_digest(body_for_hash),
    )
    return world.to_dict()


def compile_to_sociotechnical_graph(
    spec: WorldPackSpec,
    *,
    close_workday: int | None = None,
) -> dict[str, Any]:
    """Compile a WorldPack's staff + 4-layer social edges into ``SocioTechnicalGM`` primitives."""
    cw = close_workday if close_workday is not None else spec.governance.close_workday
    roster: list[CanonPersonSpec] = []
    actors: dict[str, ActorEpistemicState] = {}

    for p in spec.staff:
        circle = InformationCircle(p.default_circle)
        cspec = CanonPersonSpec(
            person_id=p.person_id,
            name=p.name,
            handle=p.handle,
            email=p.synthetic_email,
            titles=(p.title,),
            relationship_kind="EMPLOYEE",
            included_in_service_boundary=True,
            service_effective_from="2026-01-01T00:00:00Z",
            service_effective_to="2029-01-01T00:00:00Z",
            entity_id=p.entity_id,
            unit_id=p.line_id.lower(),
            site_id=p.site_id,
            timezone=p.timezone,
            joined_year=p.joined_year,
            default_circle=circle,
            supervisor_id=p.supervisor_id,
            bargaining_unit=p.bargaining_unit,
            persona_tone=p.persona_tone,
        )
        roster.append(cspec)
        actor = ActorEpistemicState(spec=cspec, circle=circle, beliefs=BeliefMap())
        actor.refresh_load(close_workday=cw)
        actors[p.person_id] = actor

    edge_lists: dict[tuple[str, str], list[SocialEdge]] = {}
    scar_axes: dict[tuple[str, str], ScarTissueAxis] = {}
    layer_counts: dict[str, int] = {layer.value: 0 for layer in SocialLayer}

    for e in spec.social_edges:
        layer = SocialLayer(e.layer)
        layer_counts[layer.value] += 1
        axis = None
        if e.scar_axis:
            try:
                axis = ScarTissueAxis(e.scar_axis)
            except ValueError:
                axis = ScarTissueAxis.ARU_BST_VS_SHI_HQ
        for u, v in ((e.source_id, e.target_id), (e.target_id, e.source_id)):
            edge_lists.setdefault((u, v), []).append(
                SocialEdge(u, v, layer, e.weight, e.note, axis)
            )
            if axis is not None:
                scar_axes[(u, v)] = axis

    base_weights: dict[tuple[str, str], float] = {}
    frozen_layers: dict[tuple[str, str], tuple[SocialEdge, ...]] = {}
    for pair, edges in edge_lists.items():
        frozen_layers[pair] = tuple(edges)
        total = 0.45 + sum(ed.weight for ed in edges)
        base_weights[pair] = round(min(0.95, max(0.12, total)), 4)

    graph = SocialTrustGraph(base_weights, frozen_layers, scar_axes)
    return {
        "social_graph": graph,
        "actors": actors,
        "roster": tuple(roster),
        "summary": {
            "staff_count": len(roster),
            "undirected_spec_edge_count": len(spec.social_edges),
            "directed_pair_count": len(base_weights),
            "layer_counts": layer_counts,
            "timezones": sorted({p.timezone for p in roster}),
            "sites": sorted({p.site_id for p in roster}),
            "scar_pair_count": len(scar_axes) // 2,
        },
    }


def compile_to_brand_registry(spec: WorldPackSpec) -> dict[str, dict[str, str]]:
    """Return ReportLab/OpenPyXL/Pillow-compatible BrandSpec dicts for all brands in the pack."""
    reg: dict[str, dict[str, str]] = {
        spec.master_brand.slug: spec.master_brand.to_evidence_brand_dict()
    }
    for ent in spec.entities:
        reg[ent.brand.slug] = ent.brand.to_evidence_brand_dict()
    for ln in spec.business_lines:
        reg[ln.brand.slug] = ln.brand.to_evidence_brand_dict()
    return reg


def _check_supervisor_dag(spec: WorldPackSpec) -> list[str]:
    sup_map = {p.person_id: p.supervisor_id for p in spec.staff}
    violations: list[str] = []
    for pid in sup_map:
        seen: set[str] = set()
        cur: str | None = pid
        while cur is not None:
            if cur in seen:
                violations.append(f"SOCIAL_SUPERVISOR_CYCLE:{pid}")
                break
            seen.add(cur)
            cur = sup_map.get(cur)
    return violations


def _check_public_safety(spec: WorldPackSpec) -> list[str]:
    violations: list[str] = []
    # Check trademark safety across company, entities, lines, counterparties, and staff
    for label, slug in (
        [(spec.company_name, spec.master_brand.slug)]
        + [(e.legal_name, e.brand.slug) for e in spec.entities]
        + [(ln.display_name, ln.brand.slug) for ln in spec.business_lines]
        + [(cp.legal_name, cp.short_name) for cp in spec.counterparties]
    ):
        hits = check_brand_trademark_safety(label, slug)
        violations.extend(hits)

    # Scan canonical JSON representation for forbidden keys, workstation paths, and raw emails
    serialized = spec.canonical_bytes().decode("utf-8")
    if _WORKSTATION_PATH_RE.search(serialized):
        violations.append("PUBLIC_SAFETY_WORKSTATION_PATH_LEAK")
    if _RAW_EMAIL_RE.search(serialized):
        violations.append("PUBLIC_SAFETY_RAW_EMAIL_IN_SERIALIZED_PACK")
    low = serialized.lower()
    for key in sorted(_FORBIDDEN_SEMANTIC_KEYS):
        if f'"{key}"' in low:
            violations.append(f"PUBLIC_SAFETY_FORBIDDEN_KEY:{key}")
    return sorted(set(violations))


def validate_worldpack_invariants(
    spec: WorldPackSpec,
    *,
    run_strategic_check: bool = True,
    periods: int = 6,
) -> dict[str, Any]:
    """Run all five invariant families: double-entry, tax, governance, social, safety."""
    violations: list[str] = []

    # 1. Public safety & trademark hygiene
    safety_issues = _check_public_safety(spec)
    violations.extend(safety_issues)

    # 2. Tax consolidation & entity ownership checks
    tax_issues: list[str] = []
    for ent in spec.entities:
        if ent.jurisdiction != "EU_GDPR" and not ent.federal_taxpayer:
            tax_issues.append(f"TAX_US_NON_TAXPAYER:{ent.entity_id}")
        if ent.parent_entity_id is not None and money(ent.ownership_pct) <= 0:
            tax_issues.append(f"TAX_ZERO_OWNERSHIP:{ent.entity_id}")
    violations.extend(tax_issues)

    # 3. Governance & cap table checks
    gov_issues: list[str] = []
    if len(spec.governance.directors) < 5:
        gov_issues.append("GOV_BOARD_TOO_SMALL")
    if not any(d.is_ceo for d in spec.governance.directors):
        gov_issues.append("GOV_NO_CEO_DIRECTOR")
    if spec.cap_table.total_units != 100_000_000:
        gov_issues.append("CAP_TABLE_UNITS_NOT_100M")
    violations.extend(gov_issues)

    # 4. Social graph 4-layer completeness & acyclicity
    social_issues = _check_supervisor_dag(spec)
    layers_present = {e.layer for e in spec.social_edges}
    missing_layers = sorted(
        {"FORMAL_AUTHORITY", "COHORT_FRIENDSHIP", "PHYSICAL_COLOCATION", "SCAR_TISSUE"}
        - layers_present
    )
    for ml in missing_layers:
        social_issues.append(f"SOCIAL_MISSING_LAYER:{ml}")
    violations.extend(social_issues)

    # 5. Double-entry GL execution through Strategic v3 engine
    double_entry_ok = True
    strategic_head_hash: str | None = None
    if run_strategic_check:
        try:
            compiled = compile_to_strategic_scenario(spec, periods=periods)
            scen = Scenario.model_validate(compiled["scenario"])
            result = E.run(scen)
            inv = E.invariants(result.final, result.final.month)
            if inv:
                double_entry_ok = False
                violations.extend(f"STRATEGIC_INVARIANT:{msg}" for msg in inv)
            strategic_head_hash = result.head
        except Exception as exc:  # noqa: BLE001
            double_entry_ok = False
            violations.append(f"STRATEGIC_COMPILE_OR_RUN_ERROR:{exc}")

    return {
        "world_id": spec.world_id,
        "fingerprint": spec.fingerprint(),
        "passed": len(violations) == 0,
        "checks": {
            "double_entry_balanced": double_entry_ok,
            "tax_consolidation_valid": len(tax_issues) == 0,
            "governance_valid": len(gov_issues) == 0,
            "social_graph_valid": len(social_issues) == 0,
            "public_safety_clean": len(safety_issues) == 0,
        },
        "strategic_head_hash": strategic_head_hash,
        "violations": violations,
    }


@dataclass(frozen=True)
class CompiledWorldBundle:
    """Complete compiled output connecting a WorldPackSpec to all runtime engines."""

    spec: WorldPackSpec
    fingerprint: str
    strategic_payload: dict[str, Any]
    strategic_run_summary: dict[str, Any]
    counterparty_world: dict[str, Any]
    sociotechnical_bundle: dict[str, Any]
    brand_registry: dict[str, dict[str, str]]
    invariants: dict[str, Any]

    def preview_payload(self) -> dict[str, Any]:
        """Return a JSON-serializable summary payload for UI Control Rooms & APIs."""
        return {
            "schema_version": self.spec.schema_version,
            "compiler_version": COMPILER_VERSION,
            "classification": self.spec.classification,
            "world_id": self.spec.world_id,
            "fingerprint": self.fingerprint,
            "company_name": self.spec.company_name,
            "archetype": self.spec.archetype,
            "seed": self.spec.seed,
            "split": self.spec.split,
            "cap_structure": self.spec.cap_table.structure,
            "master_brand": self.spec.master_brand.model_dump(mode="json"),
            "brand_registry": self.brand_registry,
            "jurisdictions": [j.code for j in self.spec.jurisdictions],
            "entities": [
                {
                    "entity_id": e.entity_id,
                    "strategic_book_id": e.strategic_book_id,
                    "legal_name": e.legal_name,
                    "jurisdiction": e.jurisdiction,
                    "ring_fenced": e.ring_fenced,
                    "opening_cash_usd": e.opening_cash_usd,
                }
                for e in self.spec.entities
            ],
            "business_lines": [
                {
                    "line_id": ln.line_id,
                    "display_name": ln.display_name,
                    "entity_id": ln.entity_id,
                    "monthly_revenue_usd": ln.monthly_revenue_usd,
                    "monthly_opex_usd": ln.monthly_opex_usd,
                }
                for ln in self.spec.business_lines
            ],
            "counterparties": [
                {
                    "counterparty_id": cp.counterparty_id,
                    "legal_name": cp.legal_name,
                    "role": cp.role,
                    "tier": cp.tier,
                    "monthly_contract_usd": cp.monthly_contract_usd,
                }
                for cp in self.spec.counterparties
            ],
            "social_graph_summary": self.sociotechnical_bundle["summary"],
            "strategic_summary": self.strategic_run_summary,
            "tprm_summary": {
                "primary_counterparty_id": self.counterparty_world["primary_counterparty_id"],
                "primary_trajectory": self.counterparty_world["primary_trajectory"],
                "telemetry_count": len(self.counterparty_world["telemetry"]),
                "state_sha256": self.counterparty_world["state_sha256"],
            },
            "invariants": self.invariants,
        }


class ProceduralWorldCompiler:
    """Deterministic compiler turning any archetype or WorldPackSpec into executable worlds."""

    def list_archetypes(self) -> dict[ArchetypeId, dict[str, Any]]:
        return dict(ARCHETYPE_CATALOG)

    def reference_worldpack(self) -> WorldPackSpec:
        return sable_harbor_reference_worldpack()

    def build_spec(
        self,
        archetype: ArchetypeId,
        seed: int,
        split: str = "ood",
        *,
        staff_count: int | None = None,
        cap_structure: CapStructureKind | None = None,
    ) -> WorldPackSpec:
        return build_archetype_worldpack(
            archetype,
            seed,
            split,
            staff_count=staff_count,
            cap_structure=cap_structure,
        )

    def compile_spec(
        self,
        spec: WorldPackSpec,
        *,
        periods: int = 12,
        regime: str = "quiet_expansion",
        primary_tprm_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
        primary_counterparty_id: str | None = None,
    ) -> CompiledWorldBundle:
        strategic_payload = compile_to_strategic_scenario(spec, periods=periods, regime=regime)
        scen = Scenario.model_validate(strategic_payload["scenario"])
        run_res = E.run(scen)
        run_inv = E.invariants(run_res.final, run_res.final.month)

        strategic_summary = {
            "scenario_id": scen.scenario_id,
            "periods": periods,
            "head_hash": run_res.head,
            "final_month": run_res.final.month,
            "consolidated_cash_end_usd": f"{E.consolidated_cash(run_res.final):.2f}",
            "invariants_passed": len(run_inv) == 0,
            "invariant_violations": run_inv,
        }

        tprm_world = compile_to_counterparty_world(
            spec,
            periods=periods,
            primary_trajectory=primary_tprm_trajectory,
            primary_counterparty_id=primary_counterparty_id,
        )
        socio = compile_to_sociotechnical_graph(spec)
        brands = compile_to_brand_registry(spec)
        inv_report = validate_worldpack_invariants(spec, run_strategic_check=False)
        inv_report["checks"]["double_entry_balanced"] = len(run_inv) == 0
        inv_report["strategic_head_hash"] = run_res.head
        if run_inv:
            inv_report["violations"].extend(f"STRATEGIC_INVARIANT:{m}" for m in run_inv)
            inv_report["passed"] = False

        return CompiledWorldBundle(
            spec=spec,
            fingerprint=spec.fingerprint(),
            strategic_payload=strategic_payload,
            strategic_run_summary=strategic_summary,
            counterparty_world=tprm_world,
            sociotechnical_bundle=socio,
            brand_registry=brands,
            invariants=inv_report,
        )

    def compile(
        self,
        archetype: ArchetypeId,
        seed: int,
        split: str = "ood",
        *,
        periods: int = 12,
        regime: str = "quiet_expansion",
        primary_tprm_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
        staff_count: int | None = None,
        cap_structure: CapStructureKind | None = None,
    ) -> CompiledWorldBundle:
        spec = self.build_spec(
            archetype,
            seed,
            split,
            staff_count=staff_count,
            cap_structure=cap_structure,
        )
        return self.compile_spec(
            spec,
            periods=periods,
            regime=regime,
            primary_tprm_trajectory=primary_tprm_trajectory,
        )

    def compile_from_file(
        self,
        path: str,
        *,
        periods: int = 12,
        regime: str = "quiet_expansion",
        primary_tprm_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
    ) -> CompiledWorldBundle:
        spec = load_worldpack(path)
        return self.compile_spec(
            spec,
            periods=periods,
            regime=regime,
            primary_tprm_trajectory=primary_tprm_trajectory,
        )

    def preview(
        self,
        archetype: ArchetypeId,
        seed: int,
        split: str = "ood",
        *,
        periods: int = 6,
        regime: str = "quiet_expansion",
        primary_tprm_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
        staff_count: int | None = None,
        cap_structure: CapStructureKind | None = None,
    ) -> dict[str, Any]:
        """Compile and return a UI-ready JSON preview payload."""
        bundle = self.compile(
            archetype,
            seed,
            split,
            periods=periods,
            regime=regime,
            primary_tprm_trajectory=primary_tprm_trajectory,
            staff_count=staff_count,
            cap_structure=cap_structure,
        )
        return bundle.preview_payload()


def compile_world_input(
    *,
    world_pack: Any = None,
    world_archetype: str | None = None,
    seed: int = 0,
    split: str = "ood",
    periods: int = 6,
) -> CompiledWorldBundle:
    """Compile a ``WorldPackSpec``, JSON file path, dict, or archetype name into a bundle."""
    from pathlib import Path
    from typing import cast

    from .spec import ARCHETYPE_IDS

    compiler = ProceduralWorldCompiler()
    if world_pack is not None:
        if isinstance(world_pack, WorldPackSpec):
            spec = world_pack
        elif isinstance(world_pack, (str, Path)):
            spec = load_worldpack(str(world_pack))
        elif isinstance(world_pack, dict):
            spec = WorldPackSpec.model_validate(world_pack)
        else:
            raise ValueError(
                "world_pack must be a WorldPackSpec, dict, or path to a WorldPack JSON file"
            )
        return compiler.compile_spec(spec, periods=periods)

    if world_archetype is not None:
        if world_archetype not in ARCHETYPE_IDS:
            raise ValueError(
                f"Unsupported world_archetype {world_archetype!r}; expected one of {ARCHETYPE_IDS}"
            )
        return compiler.compile(
            cast("ArchetypeId", world_archetype),
            seed=int(seed),
            split=str(split),
            periods=periods,
        )

    raise ValueError("Either world_pack or world_archetype must be provided")
