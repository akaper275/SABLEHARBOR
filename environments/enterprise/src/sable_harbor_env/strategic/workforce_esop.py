"""Strategic v3 mechanics: Workforce Cohorts, ESOP Trust, Trapped Cash & Politics.

Implements the approved COMPANY_PATH_SIMULATION_SPEC v0.2 extensions:
1. Multi-tier workforce cohorts (entity x line x function x tier, union bumping,
   reviewer-overload bottlenecks SUB_01, and LaborMarketPath attrition shortfall).
2. Unleveraged & Leveraged ESOP trusts (ledger-derived 409A unit valuation,
   suspense-unit amortization release without mirror-loan double counting,
   ERISA §401(a)(28) diversification, and lump-sum -> 5-yr installment put notes).
3. Entity-level cash restrictions, SH-PNC-001 Continuity Reserve, and month-end
   days 24..31 covenant window-dressing AP/PO holds.
4. Structural governance metrics, actions A11..A13, shocks, and compartmentalized
   InformationCircle visibility timestamps.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from . import ledger as L
from .ledger import ZERO, Journal, Line, cents
from .schema import (
    V3_EVENT_KINDS,
    V3_MATTER_CLASSES,
    V3_METRICS,
    Event,
    Scenario,
    ScenarioError,
    money,
)

INFORMATION_CIRCLES = (
    "BOARD_EXEC",
    "DEAL_PREP_NDA",
    "LINE_MGMT",
    "ALL_STAFF",
    "PUBLIC",
)

WYOMING_ENTITIES = frozenset({"ARU", "BST", "RWH", "PS"})


def D(v: Any) -> Decimal:
    return money(v)


def dr(acct: str, amt: Any) -> Line:
    return Line(acct, cents(Decimal(str(amt))), ZERO)


def cr(acct: str, amt: Any) -> Line:
    return Line(acct, ZERO, cents(Decimal(str(amt))))


def _add_business_days(start_date: date, business_days: int) -> date:
    cur = start_date
    added = 0
    while added < business_days:
        cur += timedelta(days=1)
        if L.is_business_day(cur):
            added += 1
    return cur


def _resolve_site(entity_id: str, explicit_site: str | None) -> str:
    if explicit_site:
        return explicit_site
    return "WYOMING" if entity_id in WYOMING_ENTITIES else "SACRAMENTO_CA"


def _predicate_uses_v3(node: Any) -> bool:
    if not isinstance(node, dict) or len(node) != 1:
        return False
    ((key, arg),) = node.items()
    if key in ("all", "any"):
        return any(_predicate_uses_v3(child) for child in arg)
    if key == "not":
        return _predicate_uses_v3(arg)
    if key == "cmp" and isinstance(arg, list) and arg:
        return arg[0] in V3_METRICS
    return False


def event_uses_v3(e: Event) -> bool:
    """Return True iff executing ``e`` requires Strategic v3 mechanics."""
    if e.kind in V3_EVENT_KINDS:
        return True
    p = e.payload or {}
    if any(
        k in p
        for k in (
            "circle_visibility",
            "withheld_disclosures",
            "reopens_matter_id",
            "includes_opex_takeout",
            "unlock_ring_fenced_entity",
        )
    ):
        return True
    if e.kind == "A6_FINANCING" and p.get("kind") in ("COVENANT_WAIVER", "UPSTREAM_TRANSFER"):
        return True
    return False


def scenario_schema_uses_v3(scenario: Scenario) -> bool:
    """Return True iff S0 schema/canon fields use v3 (never peeks at future path events)."""
    if (
        scenario.workforce_cohorts
        or scenario.esop is not None
        or scenario.liquidity_policy is not None
        or scenario.labor_market_path
        or scenario.generator_version == "alexandria-company-paths/3"
    ):
        return True
    for d in scenario.directors:
        for inc in d.incentives:
            if inc.matter_class in V3_MATTER_CLASSES:
                return True
            for clause in inc.clauses:
                if _predicate_uses_v3(clause.when):
                    return True
    return any(event_uses_v3(e) for e in scenario.canon_events)


def scenario_uses_v3(scenario: Scenario, all_events: list[Event] | None = None) -> bool:
    """Return True iff either S0 schema or any supplied event uses v3."""
    if scenario_schema_uses_v3(scenario):
        return True
    events = all_events if all_events is not None else list(scenario.events)
    return any(event_uses_v3(e) for e in events)


def ensure_v3_initialized(st: Any) -> None:
    """Causally initialize v3 state containers when a v3 event first fires on a v2 path."""
    if st.v3_active:
        return
    init_v3_state(st)
    st.v3_active = True


# --- Compartmentalized InformationCircle helpers -----------------------------


def normalize_circle_visibility(
    raw: dict[str, Any] | None,
    *,
    board_exec: date | str | None,
    deal_prep_nda: date | str | None = None,
    line_mgmt: date | str | None = None,
    all_staff: date | str | None = None,
    public: date | str | None = None,
) -> dict[str, str | None]:
    """Build a complete 5-circle visibility timestamp map (ISO date or None)."""

    def _iso(v: Any) -> str | None:
        if v is None:
            return None
        if isinstance(v, date):
            return v.isoformat()
        s = str(v).strip()
        if not s or s.lower() == "never":
            return None
        return date.fromisoformat(s).isoformat()

    defaults = {
        "BOARD_EXEC": _iso(board_exec),
        "DEAL_PREP_NDA": _iso(deal_prep_nda),
        "LINE_MGMT": _iso(line_mgmt),
        "ALL_STAFF": _iso(all_staff),
        "PUBLIC": _iso(public),
    }
    if raw:
        for k, v in raw.items():
            if k not in INFORMATION_CIRCLES:
                raise ScenarioError(f"UNKNOWN_CIRCLE: {k}")
            defaults[k] = _iso(v)
    return {c: defaults[c] for c in INFORMATION_CIRCLES}


def default_event_circle_visibility(
    kind: str, when: date, recorded: date | None = None
) -> dict[str, str | None]:
    eff = max(when, recorded or when)
    if kind in ("CANON", "SEAT_SUCCESSION", "LINE_CLOSED", "BOARD_CHANGE"):
        return normalize_circle_visibility(
            None,
            board_exec=eff,
            deal_prep_nda=eff,
            line_mgmt=eff,
            all_staff=eff,
            public=eff,
        )
    if kind in (
        "COVENANT_BREACH",
        "LIQUIDITY_WATCH",
        "MISSTATEMENT",
        "DEFICIENCY_REMEDIATED",
        "WINDOW_DRESSING_AP_HOLD",
    ):
        return normalize_circle_visibility(
            None,
            board_exec=eff,
            deal_prep_nda=eff,
            line_mgmt=None,
            all_staff=None,
            public=None,
        )
    if kind in ("BOARD_DECISION", "PHASE_GATE", "COMMITMENT"):
        return normalize_circle_visibility(
            None,
            board_exec=eff,
            deal_prep_nda=eff,
            line_mgmt=eff + timedelta(days=7),
            all_staff=None,
            public=None,
        )
    return normalize_circle_visibility(
        None,
        board_exec=eff,
        deal_prep_nda=eff,
        line_mgmt=eff,
        all_staff=None,
        public=None,
    )


def events_visible_to(events_or_state: Any, circle: str, as_of: date | str) -> list[dict[str, Any]]:
    """Filter state events strictly to those visible to ``circle`` on or before ``as_of``."""
    if circle not in INFORMATION_CIRCLES:
        raise ScenarioError(f"UNKNOWN_CIRCLE: {circle}")
    cutoff = as_of if isinstance(as_of, date) else date.fromisoformat(str(as_of))
    cutoff_iso = cutoff.isoformat()
    events = events_or_state.events if hasattr(events_or_state, "events") else list(events_or_state)
    out = []
    for ev in events:
        rec = ev.get("recorded_at")
        rec_iso = rec.isoformat() if isinstance(rec, date) else str(rec)
        if rec_iso > cutoff_iso:
            continue
        vis = ev.get("circle_visibility")
        if vis is None:
            dt = ev.get("date")
            dt_iso = dt.isoformat() if isinstance(dt, date) else str(dt)
            if dt_iso <= cutoff_iso:
                out.append(ev)
            continue
        c_dt = vis.get(circle)
        if c_dt is not None and c_dt <= cutoff_iso:
            out.append(ev)
    return out


# --- State initialization ----------------------------------------------------


def init_v3_state(st: Any) -> None:
    """Initialize WorkforceCohort, ESOP Trust, and LiquidityPolicy state at S0."""
    s = st.scenario
    op_date = s.opening.as_of
    op_period = L.month_key(op_date)

    # 1. Workforce cohorts
    st.workforce_cohorts = {}
    baseline_by_line: dict[str, Decimal] = {}
    opening_site_staff: dict[str, int] = {}
    for c in s.workforce_cohorts:
        cid = c.cohort_id or f"{c.entity_id}/{c.line_id}/{c.function}/{c.tier}"
        site = _resolve_site(c.entity_id, c.site)
        q_wage = D(c.quarterly_base_wage)
        m_wage = q_wage / Decimal(3)
        bonus_pct = ZERO if c.tier == "CONTRACTOR" else D(c.target_bonus_pct)
        st.workforce_cohorts[cid] = {
            "cohort_id": cid,
            "entity": c.entity_id,
            "line_id": c.line_id,
            "function": c.function,
            "tier": c.tier,
            "bargaining_unit": c.bargaining_unit,
            "site": site,
            "opening_headcount": c.opening_headcount,
            "headcount": c.opening_headcount,
            "carry_voluntary": "0",
            "carry_budgeted": "0",
            "target_utilization": c.target_utilization,
            "realization_rate": c.realization_rate,
            "quarterly_base_wage": c.quarterly_base_wage,
            "target_bonus_pct": str(bonus_pct),
            "bonus_accrual_factor": "1.0",
            "open_requisitions": c.open_requisitions,
            "held_requisitions": 0,
            "pending_offers": c.pending_offers,
            "deferred_offers": [],  # list of (release_month, count)
            "backfill_frozen": False,
            "base_annual_attrition": c.base_annual_attrition,
            "withholding_rate": c.withholding_rate,
            "standard_hours": c.standard_hours_per_month,
            "review_ratio_required": c.review_ratio_required,
            "rto_anchor_days": 2,
            "pip_quota_pct": "0",
            "expected_friction_attrition_boost": "0",
            "survivor_whiplash_months": 0,
            "history": {},
        }
        monthly_head_cost = Decimal(c.opening_headcount) * m_wage * (Decimal(1) + bonus_pct)
        baseline_by_line[c.line_id] = baseline_by_line.get(c.line_id, ZERO) + cents(
            monthly_head_cost
        )
        if c.tier != "CONTRACTOR":
            opening_site_staff[site] = opening_site_staff.get(site, 0) + c.opening_headcount

    st.workforce_state = {
        "active": bool(s.workforce_cohorts),
        "baseline_line_workforce_cost": {k: str(v) for k, v in sorted(baseline_by_line.items())},
        "opening_site_staff": opening_site_staff,
        "cumulative_budgeted_exits": 0,
        "cumulative_realized_voluntary_exits": 0,
        "cumulative_attrition_shortfall_usd": "0.00",
        "comp_cycle_stall_days": 0,
        "micro_spend_gate_usd": None,
        "te_line_cuts_usd": {},
        "line_demand_shocks": {},
        "labor_freeze_overrides": [],
        "overload_streak_by_line": {},
        "wy_grant_clawed_back": False,
        "monthly_metrics": {},
        "buffers": [],
        "reductions": [],
        "owbpa_disclosures": [],
        "union_bumping_log": [],
        "lifeboat_transfers": [],
        "site_cut_history": [],
    }

    # 2. Liquidity Policy & Continuity Reserve
    lp = s.liquidity_policy
    if lp is not None:
        cont_open = cents(D(lp.continuity_reserve_opening_usd))
        cont_ent = lp.continuity_reserve_entity
        existing_cr = -st.ledger.balances(entity=cont_ent).get("CONTINUITY_RESERVE", ZERO)
        if cont_open > 0 and existing_cr == 0:
            st.ledger.post(
                Journal(
                    st.jid("OPEN"),
                    cont_ent,
                    op_period,
                    op_date,
                    op_date,
                    "OPENING-S0",
                    (dr("PAID_IN_CAPITAL", cont_open), cr("CONTINUITY_RESERVE", cont_open)),
                    memo="Opening SH-PNC-001 Continuity Reserve earmark (SCENARIO)",
                )
            )
        st.liquidity_state = {
            "active": True,
            "continuity_reserve_entity": cont_ent,
            "continuity_reserve_opening_usd": str(cont_open),
            "continuity_reserve_remaining_usd": str(cont_open if existing_cr == 0 else existing_cr),
            "continuity_reserve_draws": [],
            "entity_min_operating_cash": dict(lp.entity_min_operating_cash),
            "ring_fenced_entities": sorted(set(lp.intercompany_upstream_consent_required)),
            "lender_consented_upstreams": sorted(set(lp.lender_consented_upstreams)),
            "window_dressing_enabled": lp.window_dressing_enabled,
            "window_dressing_headroom_trigger_usd": lp.window_dressing_headroom_trigger_usd,
            "window_dressing_hold_share": lp.window_dressing_hold_share,
            "wy_grant_retention_floor_pct": lp.wy_grant_retention_floor_pct,
            "wy_grant_clawback_usd": lp.wy_grant_clawback_usd,
            "bonus_payout_month": lp.bonus_payout_month,
            "monthly_entity_liquidity": {},
            "window_dressing_holds": {},
        }
        _snapshot_entity_liquidity(st, op_period)
    else:
        st.liquidity_state = {
            "active": False,
            "continuity_reserve_entity": "SHI",
            "continuity_reserve_opening_usd": "0.00",
            "continuity_reserve_remaining_usd": "0.00",
            "continuity_reserve_draws": [],
            "entity_min_operating_cash": {},
            "ring_fenced_entities": [],
            "lender_consented_upstreams": [],
            "window_dressing_enabled": False,
            "window_dressing_headroom_trigger_usd": "0",
            "window_dressing_hold_share": "0",
            "wy_grant_retention_floor_pct": "0.85",
            "wy_grant_clawback_usd": "450000",
            "bonus_payout_month": 3,
            "monthly_entity_liquidity": {},
            "window_dressing_holds": {},
        }

    # 3. ESOP Trust
    es = s.esop
    if es is not None:
        initial_val = _compute_409a_valuation(st, op_period, op_date, use_opening_override=True)
        unearned_cost = ZERO
        if es.mode == "LEVERAGED" and es.leveraged_loan_instrument_id:
            loan = st.instruments[es.leveraged_loan_instrument_id]
            unearned_cost = cents(loan["principal"])
            existing_unearned = st.ledger.balances(entity=es.sponsoring_entity_id).get(
                "UNEARNED_ESOP_SHARES", ZERO
            )
            if unearned_cost > 0 and existing_unearned == 0:
                st.ledger.post(
                    Journal(
                        st.jid("OPEN"),
                        es.sponsoring_entity_id,
                        op_period,
                        op_date,
                        op_date,
                        "OPENING-S0",
                        (
                            dr("UNEARNED_ESOP_SHARES", unearned_cost),
                            cr("ESOP_SUSPENSE_EQUITY", unearned_cost),
                        ),
                        memo=(
                            f"Opening leveraged ESOP unearned suspense shares linked to "
                            f"{es.leveraged_loan_instrument_id} (no mirror-loan double count)"
                        ),
                    )
                )
        st.esop_state = {
            "active": True,
            "mode": es.mode,
            "trust_holder_id": es.trust_holder_id,
            "sponsoring_entity_id": es.sponsoring_entity_id,
            "allocated_vested_units": es.allocated_vested_units,
            "allocated_unvested_units": es.allocated_unvested_units,
            "unallocated_suspense_units": es.unallocated_suspense_units,
            "initial_suspense_units": es.unallocated_suspense_units,
            "unearned_cost_remaining_usd": str(unearned_cost),
            "leveraged_loan_instrument_id": es.leveraged_loan_instrument_id,
            "annual_valuation_month": es.annual_valuation_month,
            "distribution_mode": es.distribution_mode,
            "installment_years": es.installment_years,
            "installment_note_rate": es.installment_note_rate,
            "auto_installment_switch_coverage": es.auto_installment_switch_coverage,
            "put_units_per_separated_employee": es.put_units_per_separated_employee,
            "trustee_stress_delay_days": es.trustee_stress_delay_days,
            "current_unit_price": initial_val["unit_price"],
            "esop_cash_reserve_usd": str(cents(D(es.esop_cash_reserve))),
            "queued_departure_put_units": 0,
            "valuations": [initial_val],
            "repurchase_events": [],
            "installment_notes": [],
            "suspense_releases": [],
            "forward_put_schedule": [p.model_dump(mode="json") for p in es.repurchase_put_schedule],
        }
    else:
        st.esop_state = {
            "active": False,
            "mode": "UNLEVERAGED",
            "current_unit_price": "0.00",
            "esop_cash_reserve_usd": "0.00",
            "valuations": [],
            "repurchase_events": [],
            "installment_notes": [],
            "suspense_releases": [],
            "forward_put_schedule": [],
        }


# --- Labor market & line OPEX decomposition ----------------------------------


def active_labor_market(st: Any, key: str, function: str | None = None) -> tuple[str, bool]:
    """Return ``(outside_absorption_index, peer_layoff_wave_active)`` for month ``key``."""
    regime = "BROAD"
    peer_wave = False
    for item in st.scenario.labor_market_path:
        if item.month <= key and (item.to_month is None or key <= item.to_month):
            regime = item.outside_absorption_index
            if function and function in item.by_function:
                regime = item.by_function[function]
            peer_wave = item.peer_layoff_wave_active
    for ov in st.workforce_state.get("labor_freeze_overrides", []):
        if ov["from"] <= key <= ov["to"]:
            funcs = ov.get("functions")
            if not funcs or (function in funcs) or (function is None):
                regime = ov["outside_absorption_index"]
            if "peer_layoff_wave_active" in ov:
                peer_wave = bool(ov["peer_layoff_wave_active"])
    return regime, peer_wave


def reviewer_throughput_factor(st: Any, line_id: str, key: str) -> Decimal:
    """Delivery throughput cap when reviewer hours become the binding SUB_01 bottleneck."""
    if not st.workforce_cohorts:
        return Decimal(1)
    prep_req = ZERO
    qual_rev = ZERO
    has_delivery = False
    for c in st.workforce_cohorts.values():
        if c["line_id"] != line_id:
            continue
        hc = Decimal(c["headcount"])
        hrs = Decimal(c["standard_hours"])
        if c["tier"] == "PREPARER":
            has_delivery = True
            prep_req += hc * hrs * D(c["target_utilization"]) * D(c["review_ratio_required"])
        elif c["tier"] == "REVIEWER":
            has_delivery = True
            qual_rev += hc * hrs * Decimal("0.85")
        elif c["tier"] == "MANAGER":
            qual_rev += hc * hrs * Decimal("0.25")
    if not has_delivery or prep_req <= ZERO:
        return Decimal(1)
    if qual_rev <= ZERO:
        return Decimal("0.35")
    buffered_cap = qual_rev * Decimal("1.05")
    if prep_req <= buffered_cap:
        return Decimal(1)
    return max(Decimal("0.35"), min(Decimal(1), buffered_cap / prep_req))


def adjust_line_operating_cost(st: Any, line_id: str, raw_cost: Decimal) -> Decimal:
    """Decompose planned line OPEX by removing baseline cohort cost & active A11 T&E cuts."""
    te_cut = D(st.workforce_state.get("te_line_cuts_usd", {}).get(line_id, "0"))
    if not st.workforce_cohorts:
        return max(ZERO, cents(raw_cost - te_cut)) if te_cut > ZERO else raw_cost
    base_wf = D(st.workforce_state["baseline_line_workforce_cost"].get(line_id, "0"))
    return max(ZERO, cents(raw_cost - base_wf - te_cut))


def should_window_dress_month(st: Any, key: str) -> tuple[bool, Decimal]:
    """Determine if month-end days 24..31 AP/PO window-dressing activates in month ``key``."""
    ls = st.liquidity_state
    if not ls.get("active") or not ls.get("window_dressing_enabled"):
        return False, ZERO
    hold_share = D(ls.get("window_dressing_hold_share", "0"))
    if hold_share <= ZERO:
        return False, ZERO
    trigger = D(ls.get("window_dressing_headroom_trigger_usd", "0"))
    prev_key = L.next_month(key, -1)
    cons_cash = st.ledger.balances(through=prev_key).get("CASH", ZERO)
    cov_thresholds = [
        D(c["threshold"])
        for i in st.instruments.values()
        for c in i["covenants"]
        if c["metric"] == "CONSOLIDATED_CASH" and i["principal"] > 0
    ]
    cov_floor = max(cov_thresholds) if cov_thresholds else ZERO
    if cov_floor > ZERO and (cons_cash - cov_floor) < trigger:
        return True, hold_share
    for ent, min_str in ls.get("entity_min_operating_cash", {}).items():
        min_op = D(min_str)
        if min_op <= ZERO:
            continue
        ent_cash = st.ledger.balances(entity=ent, through=prev_key).get("CASH", ZERO)
        if ent_cash < (min_op * Decimal("1.20")):
            return True, hold_share
    return False, ZERO


def post_vendor_opex_with_optional_hold(
    st: Any,
    *,
    entity: str,
    key: str,
    end: date,
    closing: date,
    event_id: str,
    account: str,
    amount: Decimal,
    memo: str,
    window_dress: bool,
    hold_share: Decimal,
    holds_accum: dict[str, Decimal],
) -> None:
    """Post non-payroll vendor/contractor OPEX, holding days 24..31 in AP when window-dressing."""
    if amount <= ZERO:
        return
    if not window_dress or hold_share <= ZERO:
        st.ledger.post(
            Journal(
                st.jid("J"),
                entity,
                key,
                end,
                closing,
                event_id,
                (dr(account, amount), cr("CASH", amount)),
                memo=memo,
            )
        )
        return
    held = cents(amount * hold_share)
    cash_now = cents(amount - held)
    lines = [dr(account, amount)]
    if cash_now > ZERO:
        lines.append(cr("CASH", cash_now))
    if held > ZERO:
        lines.append(cr("AP", held))
        nxt = L.next_month(key, 1)
        ny, nm = map(int, nxt.split("-"))
        settle_dt = L.roll_forward(date(ny, nm, 5))
        st.scheduled.append(
            {
                "date": settle_dt,
                "entity": entity,
                "lines": [dr("AP", held), cr("CASH", held)],
                "event_id": f"WD-AP-{entity}-{key}",
                "memo": f"Release days 24..31 held AP run ({key})",
                "extra": {},
            }
        )
        holds_accum[entity] = holds_accum.get(entity, ZERO) + held
    st.ledger.post(
        Journal(
            st.jid("J"),
            entity,
            key,
            end,
            closing,
            event_id,
            tuple(lines),
            memo=memo + (" [days 24..31 AP check-run hold]" if held > ZERO else ""),
        )
    )


# --- Monthly Workforce Cohorts tick ------------------------------------------


def run_workforce_cohorts_tick(
    st: Any,
    key: str,
    start: date,
    end: date,
    closing: date,
    *,
    window_dress: bool,
    hold_share: Decimal,
    holds_accum: dict[str, Decimal],
) -> None:
    """Advance all WorkforceCohorts, post GL payroll/bonus/contractors, and compute SUB_01."""
    if not st.workforce_cohorts:
        return

    ws = st.workforce_state
    payroll_by_ent: dict[str, Decimal] = {}
    bonus_by_ent: dict[str, Decimal] = {}
    contractors_by_ent: dict[str, Decimal] = {}

    month_shortfall_usd = ZERO
    total_delivery_heads = 0
    weighted_bench = ZERO
    line_prep_req: dict[str, Decimal] = {}
    line_qual_rev: dict[str, Decimal] = {}

    for cid in sorted(st.workforce_cohorts):
        c = st.workforce_cohorts[cid]
        ent = c["entity"]
        lid = c["line_id"]
        opening_hc = c["headcount"]
        market, _ = active_labor_market(st, key, c["function"])

        # 1. Release any deferred offers reaching their deferred start month
        released_deferred = 0
        still_deferred = []
        for rel_month, cnt in c["deferred_offers"]:
            if rel_month <= key:
                released_deferred += cnt
            else:
                still_deferred.append([rel_month, cnt])
        c["deferred_offers"] = still_deferred

        # 2. Hires from pending offers & open requisitions (if not frozen)
        hires = 0
        ln_state = st.lines.get(lid)
        line_inactive = ln_state is not None and ln_state["status"] in (
            "WIND_DOWN",
            "CLOSED",
            "DIVESTED",
        )
        if not c["backfill_frozen"] and not line_inactive:
            if c["pending_offers"] > 0:
                onboard = max(1, (c["pending_offers"] + 1) // 2)
                hires += onboard
                c["pending_offers"] -= onboard
            if c["open_requisitions"] > 0 and c["tier"] != "CONTRACTOR":
                filled = 1 if c["open_requisitions"] <= 3 else c["open_requisitions"] // 3
                hires += filled
                c["open_requisitions"] = max(0, c["open_requisitions"] - filled)
        hires += released_deferred

        # 3. Budgeted vs realized voluntary attrition (LaborMarketPath coupling)
        base_attr = D(c["base_annual_attrition"])
        expected_boost = D(c["expected_friction_attrition_boost"])
        whiplash_boost = (
            Decimal("0.04")
            if c["survivor_whiplash_months"] > 0 and c["tier"] == "REVIEWER"
            else ZERO
        )
        if c["survivor_whiplash_months"] > 0:
            c["survivor_whiplash_months"] -= 1

        budgeted_annual = min(Decimal("0.60"), base_attr + expected_boost)
        if c["bargaining_unit"] != "NONE":
            # Union rail craft cohorts have lower turnover and ignore constructive RTO/PIP pushouts
            realized_mult = (
                Decimal("0.85")
                if market == "BROAD"
                else Decimal("0.65")
                if market == "SELECTIVE"
                else Decimal("0.40")
            )
            realized_annual = base_attr * realized_mult
        else:
            if market == "BROAD":
                realized_annual = min(Decimal("0.65"), base_attr + expected_boost + whiplash_boost)
            elif market == "SELECTIVE":
                tier_mult = Decimal("0.85") if c["tier"] == "REVIEWER" else Decimal("0.60")
                realized_annual = min(
                    Decimal("0.50"),
                    base_attr * tier_mult + expected_boost * Decimal("0.45") + whiplash_boost,
                )
            else:  # FROZEN
                # Silent attrition fails in a FROZEN external labor market!
                realized_annual = base_attr * Decimal("0.32") + expected_boost * Decimal("0.10")

        exact_budgeted = Decimal(opening_hc) * budgeted_annual / Decimal(12) + D(
            c["carry_budgeted"]
        )
        budgeted_exits = min(
            opening_hc, int(exact_budgeted.to_integral_value(rounding=ROUND_HALF_EVEN))
        )
        c["carry_budgeted"] = str(exact_budgeted - budgeted_exits)

        exact_vol = Decimal(opening_hc) * realized_annual / Decimal(12) + D(c["carry_voluntary"])
        vol_exits = min(opening_hc, int(exact_vol.to_integral_value(rounding=ROUND_HALF_EVEN)))
        c["carry_voluntary"] = str(exact_vol - vol_exits)

        # Forced PIP exits (non-union, non-contractor) if pip_quota_pct active
        pip_exits = 0
        pip_q = D(c["pip_quota_pct"])
        if pip_q > ZERO and c["bargaining_unit"] == "NONE" and c["tier"] != "CONTRACTOR":
            rem = max(0, opening_hc - vol_exits)
            pip_exact = Decimal(rem) * pip_q / Decimal(12)
            pip_exits = min(rem, int(pip_exact.to_integral_value(rounding=ROUND_HALF_EVEN)))

        closing_hc = max(0, opening_hc + hires - vol_exits - pip_exits)
        c["headcount"] = closing_hc

        # Attrition shortfall tracking (employees only)
        m_wage = D(c["quarterly_base_wage"]) / Decimal(3)
        bonus_pct = D(c["target_bonus_pct"]) * D(c["bonus_accrual_factor"])
        if c["tier"] != "CONTRACTOR":
            ws["cumulative_budgeted_exits"] += budgeted_exits
            ws["cumulative_realized_voluntary_exits"] += vol_exits
            shortfall_heads = max(0, budgeted_exits - vol_exits)
            if shortfall_heads > 0:
                month_shortfall_usd += cents(
                    Decimal(shortfall_heads) * m_wage * (Decimal(1) + bonus_pct) * Decimal(6)
                )

        # 4. Monthly Payroll, Bonus Accrual, and Contractor GL accumulation
        avg_hc = (Decimal(opening_hc) + Decimal(closing_hc)) / Decimal(2)
        if c["tier"] == "CONTRACTOR":
            c_spend = cents(avg_hc * m_wage)
            c_pay = ZERO
            c_bon = ZERO
            contractors_by_ent[ent] = contractors_by_ent.get(ent, ZERO) + c_spend
        else:
            c_spend = ZERO
            c_pay = cents(avg_hc * m_wage)
            c_bon = cents(c_pay * bonus_pct)
            payroll_by_ent[ent] = payroll_by_ent.get(ent, ZERO) + c_pay
            bonus_by_ent[ent] = bonus_by_ent.get(ent, ZERO) + c_bon

        # 5. Utilization, bench & SUB_01 reviewer hours
        demand_mult = Decimal(1)
        if ln_state is not None:
            for m_item in ln_state["multipliers"]:
                if m_item["from"] <= key <= m_item["to"]:
                    demand_mult *= D(m_item["factor"])
            if ln_state["status"] in ("WIND_DOWN", "CLOSED", "DIVESTED"):
                demand_mult *= Decimal("0.35")
        shock_f = D(ws["line_demand_shocks"].get(lid, {}).get(key, "1.0"))
        eff_demand = min(Decimal("1.12"), demand_mult * shock_f)
        t_util = D(c["target_utilization"])
        actual_util = min(Decimal("0.98"), cents(t_util * eff_demand))
        bench_pct = max(ZERO, cents(Decimal(1) - (actual_util / t_util))) if t_util > ZERO else ZERO
        if c["tier"] in ("PREPARER", "REVIEWER") and closing_hc > 0:
            total_delivery_heads += closing_hc
            weighted_bench += bench_pct * Decimal(closing_hc)

        hrs = Decimal(c["standard_hours"])
        prep_h = Decimal(closing_hc) * hrs * actual_util if c["tier"] == "PREPARER" else ZERO
        req_rev_h = prep_h * D(c["review_ratio_required"])
        qual_rev_h = (
            Decimal(closing_hc) * hrs * Decimal("0.85")
            if c["tier"] == "REVIEWER"
            else Decimal(closing_hc) * hrs * Decimal("0.25")
            if c["tier"] == "MANAGER"
            else ZERO
        )
        if c["tier"] in ("PREPARER", "REVIEWER", "MANAGER"):
            line_prep_req[lid] = line_prep_req.get(lid, ZERO) + req_rev_h
            line_qual_rev[lid] = line_qual_rev.get(lid, ZERO) + qual_rev_h

        c["history"][key] = {
            "opening_headcount": opening_hc,
            "hires": hires,
            "voluntary_exits": vol_exits,
            "budgeted_exits": budgeted_exits,
            "pip_exits": pip_exits,
            "headcount": closing_hc,
            "open_requisitions": c["open_requisitions"],
            "held_requisitions": c["held_requisitions"],
            "pending_offers": c["pending_offers"],
            "deferred_offers_count": sum(x[1] for x in c["deferred_offers"]),
            "actual_utilization": str(actual_util),
            "target_utilization": c["target_utilization"],
            "realization_rate": c["realization_rate"],
            "unassigned_bench_pct": str(bench_pct),
            "required_review_hours": str(cents(req_rev_h)),
            "qualified_review_hours": str(cents(qual_rev_h)),
            "monthly_payroll_usd": str(c_pay),
            "monthly_bonus_accrual_usd": str(c_bon),
            "monthly_contractor_usd": str(c_spend),
            "labor_market": market,
        }

    # Post balanced GL journals by legal entity
    for ent, amt in sorted(payroll_by_ent.items()):
        if amt > ZERO:
            st.ledger.post(
                Journal(
                    st.jid("J"),
                    ent,
                    key,
                    end,
                    closing,
                    f"WF-PAYROLL-{ent}-{key}",
                    (dr("OPEX:PAYROLL", amt), cr("CASH", amt)),
                    memo=f"Cohort base payroll {ent} {key}",
                )
            )
    for ent, amt in sorted(bonus_by_ent.items()):
        if amt > ZERO:
            st.ledger.post(
                Journal(
                    st.jid("J"),
                    ent,
                    key,
                    end,
                    closing,
                    f"WF-BONUS-{ent}-{key}",
                    (dr("OPEX:BONUS_ACCRUAL", amt), cr("ACCRUED_BONUS", amt)),
                    memo=f"Monthly bonus pool accrual (GL 2030) {ent} {key}",
                )
            )
    for ent, amt in sorted(contractors_by_ent.items()):
        if amt > ZERO:
            post_vendor_opex_with_optional_hold(
                st,
                entity=ent,
                key=key,
                end=end,
                closing=closing,
                event_id=f"WF-CONTRACTOR-{ent}-{key}",
                account="OPEX:CONTRACTORS",
                amount=amt,
                memo=f"Cohort contractor spend {ent} {key}",
                window_dress=window_dress,
                hold_share=hold_share,
                holds_accum=holds_accum,
            )

    # Annual bonus payout check (respecting 60-day comp-cycle stall!)
    payout_m = st.liquidity_state.get("bonus_payout_month", 3)
    stall_months = (ws.get("comp_cycle_stall_days", 0) + 29) // 30
    eff_payout_m = ((payout_m - 1 + stall_months) % 12) + 1
    if int(key.split("-")[1]) == eff_payout_m:
        for ent in sorted({c["entity"] for c in st.workforce_cohorts.values()}):
            accrued_bon = -st.ledger.balances(entity=ent, through=key).get("ACCRUED_BONUS", ZERO)
            # Settle prior accrued pool above current month's fresh accrual
            cur_bon = bonus_by_ent.get(ent, ZERO)
            payable = max(ZERO, cents(accrued_bon - cur_bon))
            if payable > ZERO:
                st.ledger.post(
                    Journal(
                        st.jid("J"),
                        ent,
                        key,
                        end,
                        closing,
                        f"WF-BONUS-PAY-{ent}-{key}",
                        (dr("ACCRUED_BONUS", payable), cr("CASH", payable)),
                        memo=f"Annual accrued bonus distribution {ent}",
                    )
                )

    # Compute SUB_01 reviewer overload ratios & deficiencies
    overload_by_line: dict[str, str] = {}
    max_overload = ZERO
    for lid in sorted(set(line_prep_req) | set(line_qual_rev)):
        req = line_prep_req.get(lid, ZERO)
        qual = line_qual_rev.get(lid, ZERO)
        if req <= ZERO:
            ratio = ZERO
        elif qual <= ZERO:
            ratio = Decimal("3.00")
        else:
            ratio = cents(req / qual)
        overload_by_line[lid] = str(ratio)
        if ratio > max_overload:
            max_overload = ratio
        if ratio > Decimal("1.15"):
            st.flags[f"REVIEWER_OVERLOAD:{lid}"] = key
            ws["overload_streak_by_line"][lid] = ws["overload_streak_by_line"].get(lid, 0) + 1
            for c in st.workforce_cohorts.values():
                if c["line_id"] == lid and c["tier"] == "REVIEWER":
                    c["survivor_whiplash_months"] = max(c["survivor_whiplash_months"], 3)
            if not st.projection:
                st.events.append(
                    {
                        "event_id": f"SUB01-OVERLOAD-{lid}-{key}",
                        "date": end,
                        "recorded_at": closing,
                        "kind": "REVIEWER_OVERLOAD_BOTTLENECK",
                        "text": (
                            f"SUB_01 reviewer bottleneck on {lid}: required review hours "
                            f"{cents(req)} vs qualified {cents(qual)} (ratio {ratio}x)"
                        ),
                        "source": "RULE",
                        "fact_state": "SCENARIO",
                        "circle_visibility": normalize_circle_visibility(
                            None,
                            board_exec=closing,
                            deal_prep_nda=closing,
                            line_mgmt=end,
                            all_staff=None,
                            public=None,
                        ),
                    }
                )
                if ws["overload_streak_by_line"][lid] == 2 and ratio > Decimal("1.30"):
                    def_id = f"DEF-SUB01-{lid}-{key}"
                    if not any(d["deficiency_id"] == def_id for d in st.deficiencies):
                        st.deficiencies.append(
                            {
                                "deficiency_id": def_id,
                                "grade": "SIGNIFICANT_DEFICIENCY",
                                "status": "OPEN",
                                "owner_seat": "SUB_HEAD"
                                if lid in ("ARU_FREIGHT", "AMERICAN_RESOURCE_UTILITY")
                                else "CEO",
                                "opened": end.isoformat(),
                                "event_id": f"SUB01-OVERLOAD-{lid}-{key}",
                                "control": f"SUB_01 delivery review capacity ({lid})",
                                "reported_to_ac": closing.isoformat(),
                                "remediation_target": None,
                                "remediation_blocked": True,
                                "quarters_open": 0,
                            }
                        )
        else:
            ws["overload_streak_by_line"][lid] = 0

    ws["cumulative_attrition_shortfall_usd"] = str(
        cents(D(ws["cumulative_attrition_shortfall_usd"]) + month_shortfall_usd)
    )
    avg_bench = (
        cents(weighted_bench / Decimal(total_delivery_heads)) if total_delivery_heads > 0 else ZERO
    )
    _, peer_wave = active_labor_market(st, key, None)
    full_bal = st.ledger.balances(through=key)
    ws["monthly_metrics"][key] = {
        "unassigned_bench_pct": str(avg_bench),
        "reviewer_overload_ratio": str(max_overload),
        "reviewer_overload_by_line": overload_by_line,
        "monthly_attrition_shortfall_usd": str(cents(month_shortfall_usd)),
        "attrition_shortfall_usd": ws["cumulative_attrition_shortfall_usd"],
        "total_employee_headcount": sum(
            c["headcount"] for c in st.workforce_cohorts.values() if c["tier"] != "CONTRACTOR"
        ),
        "total_contractors": sum(
            c["headcount"] for c in st.workforce_cohorts.values() if c["tier"] == "CONTRACTOR"
        ),
        "bonus_pool_balance_usd": str(cents(-full_bal.get("ACCRUED_BONUS", ZERO))),
        "severance_liability_usd": str(cents(-full_bal.get("ACCRUED_SEVERANCE", ZERO))),
        "peer_layoff_wave_active": peer_wave,
    }


# --- ESOP Trust 409A Valuation, Leveraged Suspense Release & Repurchase Puts -


def _estimate_remaining_interest(ins: dict[str, Any], after_date: date) -> Decimal:
    """Deterministic remaining scheduled ACT/365 interest over the remaining schedule."""
    rem_prin = ins["principal"]
    rate = ins["rate"]
    if rem_prin <= ZERO or rate <= ZERO:
        return ZERO
    future_pays = sorted((d, amt) for d, amt in ins["schedule"] if d > after_date)
    cursor = after_date
    total_int = ZERO
    for pay_dt, amt in future_pays:
        days = max(0, (pay_dt - cursor).days)
        total_int += rem_prin * rate * Decimal(days) / Decimal(365)
        rem_prin = max(ZERO, rem_prin - amt)
        cursor = pay_dt
    if rem_prin > ZERO and ins["maturity"] > cursor:
        days = (ins["maturity"] - cursor).days
        total_int += rem_prin * rate * Decimal(days) / Decimal(365)
    return cents(total_int)


def _strip_ic(bal: dict[str, Decimal]) -> dict[str, Decimal]:
    return {k: v for k, v in bal.items() if not k.startswith(("IC_REVENUE", "IC_EXPENSE"))}


def _compute_409a_valuation(
    st: Any, period: str, val_date: date, *, use_opening_override: bool = False
) -> dict[str, Any]:
    es = st.scenario.esop
    assert es is not None
    vf = es.valuation_formula

    q_months = []
    k = period
    for _ in range(12):
        q_months.append(k)
        k = L.next_month(k, -1)
    earliest = min(q_months)
    bal = _strip_ic(st.ledger.balances(since=earliest, through=period))

    # Count how many months of income history actually exist in [earliest..period]
    in_path_months = max(0, L.months_between(L.month_key(st.scenario.start), period))
    rep_q_count = sum(
        1 for q in st.scenario.opening.reported_quarters if earliest <= q["period"] <= period
    )
    covered_months = min(12, in_path_months + rep_q_count * 3)
    annualize = Decimal(12) / Decimal(max(covered_months, 1)) if covered_months > 0 else Decimal(1)

    ttm_rev = cents(L.revenue(bal) * annualize)
    ttm_ebitda = cents(L.ebitda(bal) * annualize)

    # Fallback baseline if scenario has zero opening reported quarters at S0
    if covered_months == 0 and st.lines:
        first_m = L.next_month(period, 1)
        est_r, est_c = ZERO, ZERO
        for ln in st.lines.values():
            if first_m in ln["plan"]:
                r0, c0, _ = ln["plan"][first_m]
            elif ln["run_rate"]:
                r0, c0, _ = ln["run_rate"]
            else:
                r0, c0 = ZERO, ZERO
            est_r += r0
            est_c += c0
        ttm_rev = cents(est_r * Decimal(12))
        ttm_ebitda = cents((est_r - est_c) * Decimal(12))

    rw = D(vf.revenue_weight)
    ew = D(vf.ebitda_weight)
    w_sum = rw + ew
    ev_rev = ttm_rev * D(vf.ttm_revenue_multiple)
    ev_ebitda = max(ZERO, ttm_ebitda) * D(vf.ttm_ebitda_multiple)
    blended_ev = cents((rw * ev_rev + ew * ev_ebitda) / w_sum)

    gross_debt = cents(sum((ins["principal"] for ins in st.instruments.values()), ZERO))
    total_cash = cents(st.ledger.balances(through=period).get("CASH", ZERO))
    net_debt = cents(gross_debt - total_cash)
    liq_floor = cents(total_cash * D(vf.liquidation_cash_floor_pct))
    equity_val = max(liq_floor, cents(blended_ev - net_debt))
    total_units = max(1, sum(st.units.values()))

    if use_opening_override and es.opening_unit_price is not None:
        unit_price = cents(D(es.opening_unit_price))
        equity_val = cents(unit_price * Decimal(total_units))
    else:
        unit_price = max(
            cents(D(vf.min_unit_price_floor)),
            cents(equity_val / Decimal(total_units)),
        )

    stressed = (
        ("LIQUIDITY_WATCH" in st.flags) or ("COVENANT_BREACH" in st.flags) or (ttm_ebitda < ZERO)
    )
    delay_days = 0 if use_opening_override else (es.trustee_stress_delay_days if stressed else 14)
    published_at = val_date + timedelta(days=delay_days)

    return {
        "period": period,
        "valuation_date": val_date.isoformat(),
        "published_at": published_at.isoformat(),
        "delayed_days": delay_days,
        "delayed_weeks": round(delay_days / 7.0, 1),
        "ttm_revenue": str(ttm_rev),
        "ttm_adjusted_ebitda": str(ttm_ebitda),
        "blended_enterprise_value": str(blended_ev),
        "gross_debt": str(gross_debt),
        "consolidated_cash": str(total_cash),
        "net_debt": str(net_debt),
        "equity_value": str(equity_val),
        "total_units": total_units,
        "unit_price": str(unit_price),
        "circle_visibility": normalize_circle_visibility(
            None,
            board_exec=val_date,
            deal_prep_nda=val_date,
            line_mgmt=published_at,
            all_staff=published_at,
            public=None,
        ),
    }


def compute_esop_repurchase_coverage(st: Any, as_of_month: str) -> Decimal:
    """Ratio of ESOP reserve + unrestricted excess cash to next-12m put obligations."""
    es_state = st.esop_state
    if not es_state.get("active"):
        return Decimal("99.00")
    unit_price = D(es_state["current_unit_price"])
    horizon_end = L.next_month(as_of_month, 12)

    future_put_units = es_state.get("queued_departure_put_units", 0)
    for item in es_state.get("forward_put_schedule", []):
        if as_of_month < item["month"] <= horizon_end:
            future_put_units += int(item["retiring_departing_units"]) + int(
                item["diversification_401a28_units"]
            )
    put_usd = Decimal(future_put_units) * unit_price

    # Add scheduled put-note installments falling in the next 12 months
    end_dt = L.month_end(horizon_end)
    start_dt = L.month_end(as_of_month)
    for sched in st.scheduled:
        if start_dt < sched["date"] <= end_dt:
            for ln in sched["lines"]:
                if ln.account == "ESOP_REPURCHASE_LIABILITY" and ln.debit > ZERO:
                    put_usd += ln.debit

    if put_usd <= ZERO:
        return Decimal("99.00")

    sponsor_ent = es_state["sponsoring_entity_id"]
    sponsor_cash = st.ledger.balances(entity=sponsor_ent, through=as_of_month).get("CASH", ZERO)
    min_op = D(st.liquidity_state.get("entity_min_operating_cash", {}).get(sponsor_ent, "0"))
    cov_thresholds = [
        D(c["threshold"])
        for i in st.instruments.values()
        for c in i["covenants"]
        if c["metric"] == "CONSOLIDATED_CASH" and i["principal"] > 0
    ]
    cov_floor = max(cov_thresholds) if cov_thresholds else ZERO
    cons_cash = st.ledger.balances(through=as_of_month).get("CASH", ZERO)
    trapped = _total_trapped_cash(st, as_of_month)
    fungible_excess = max(
        ZERO,
        min(sponsor_cash - min_op, (cons_cash - trapped) - cov_floor),
    )
    backing = D(es_state["esop_cash_reserve_usd"]) + fungible_excess
    return cents(max(ZERO, backing) / put_usd)


def run_esop_tick(st: Any, key: str, start: date, end: date, closing: date) -> None:
    """Run leveraged suspense release, annual 409A appraisal, and put obligations."""
    es_state = st.esop_state
    if not es_state.get("active"):
        return
    es = st.scenario.esop
    assert es is not None
    sponsor = es_state["sponsoring_entity_id"]

    # 1. Leveraged ESOP suspense-unit amortization release (after run_instrument!)
    if es_state["mode"] == "LEVERAGED" and es_state["unallocated_suspense_units"] > 0:
        loan_id = es_state["leveraged_loan_instrument_id"]
        ins = st.instruments[loan_id]
        month_js = [
            j for j in st.ledger.journals if j.entity_id == ins["borrower"] and j.period == key
        ]
        prin_paid = sum(
            (ln.debit for j in month_js for ln in j.lines if ln.account == f"DEBT:{loan_id}"),
            ZERO,
        )
        int_paid = sum(
            (
                ln.debit
                for j in month_js
                for ln in j.lines
                if ln.account == "ACCRUED_INTEREST" and j.event_id.startswith(f"PAY-{loan_id}")
            ),
            ZERO,
        )
        pi_paid = prin_paid + int_paid
        if pi_paid > ZERO:
            rem_int = _estimate_remaining_interest(ins, end)
            rem_total_pi = ins["principal"] + rem_int
            susp_before = int(es_state["unallocated_suspense_units"])
            if ins["principal"] <= ZERO or rem_total_pi <= ZERO:
                released = susp_before
                cost_rel = D(es_state["unearned_cost_remaining_usd"])
            else:
                frac = min(Decimal(1), pi_paid / (pi_paid + rem_total_pi))
                released = max(
                    1,
                    min(
                        susp_before,
                        int(
                            (Decimal(susp_before) * frac).to_integral_value(
                                rounding=ROUND_HALF_EVEN
                            )
                        ),
                    ),
                )
                rem_cost = D(es_state["unearned_cost_remaining_usd"])
                cost_rel = (
                    rem_cost
                    if released == susp_before
                    else min(rem_cost, cents(rem_cost * (Decimal(released) / Decimal(susp_before))))
                )

            es_state["unallocated_suspense_units"] = susp_before - released
            es_state["allocated_vested_units"] = int(es_state["allocated_vested_units"]) + released
            es_state["unearned_cost_remaining_usd"] = str(
                max(ZERO, D(es_state["unearned_cost_remaining_usd"]) - cost_rel)
            )
            if cost_rel > ZERO:
                st.ledger.post(
                    Journal(
                        st.jid("J"),
                        sponsor,
                        key,
                        end,
                        closing,
                        f"ESOP-REL-{key}",
                        (
                            dr("ESOP_SUSPENSE_EQUITY", cost_rel),
                            cr("UNEARNED_ESOP_SHARES", cost_rel),
                        ),
                        memo=(
                            f"Leveraged ESOP suspense release: {released:,} units allocated on "
                            f"{loan_id} P+I service (${pi_paid:,.2f})"
                        ),
                    )
                )
            rel_rec = {
                "month": key,
                "loan_instrument_id": loan_id,
                "principal_paid": str(cents(prin_paid)),
                "interest_paid": str(cents(int_paid)),
                "released_units": released,
                "remaining_suspense_units": es_state["unallocated_suspense_units"],
                "allocated_vested_units": es_state["allocated_vested_units"],
                "cost_basis_released_usd": str(cents(cost_rel)),
            }
            es_state["suspense_releases"].append(rel_rec)
            if not st.projection:
                st.events.append(
                    {
                        "event_id": f"ESOP-REL-{key}",
                        "date": end,
                        "recorded_at": closing,
                        "kind": "ESOP_SUSPENSE_RELEASE",
                        "text": (
                            f"Leveraged ESOP released {released:,} suspense units on "
                            f"{loan_id} P+I ${pi_paid:,.2f}; "
                            f"{es_state['unallocated_suspense_units']:,} remain"
                        ),
                        "source": "RULE",
                        "fact_state": "SCENARIO",
                        "circle_visibility": normalize_circle_visibility(
                            None,
                            board_exec=closing,
                            deal_prep_nda=closing,
                            line_mgmt=None,
                            all_staff=None,
                            public=None,
                        ),
                    }
                )

    # 2. Annual 409A / ERISA Trustee Valuation
    if int(key.split("-")[1]) == es_state["annual_valuation_month"]:
        val = _compute_409a_valuation(st, key, end, use_opening_override=False)
        es_state["current_unit_price"] = val["unit_price"]
        es_state["valuations"].append(val)
        if not st.projection:
            delayed_days = val["delayed_days"]
            delayed_note = (
                f" (participant statements delayed {delayed_days}d under trustee EBITDA review)"
                if delayed_days >= 28
                else ""
            )
            st.events.append(
                {
                    "event_id": f"ESOP-409A-{key}",
                    "date": end,
                    "recorded_at": closing,
                    "kind": "ESOP_409A_VALUATION",
                    "text": (
                        f"ESOP 409A appraisal for {key}: ${val['unit_price']}/unit "
                        f"(equity ${D(val['equity_value']):,.2f}){delayed_note}"
                    ),
                    "source": "RULE",
                    "fact_state": "SCENARIO",
                    "circle_visibility": val["circle_visibility"],
                }
            )

    # 3. Scheduled retiring/departing puts, ERISA §401(a)(28) diversification & departure puts
    sched_retiring = 0
    sched_div = 0
    for item in es.repurchase_put_schedule:
        if item.month == key:
            sched_retiring += item.retiring_departing_units
            sched_div += item.diversification_401a28_units
    dep_puts = int(es_state.get("queued_departure_put_units", 0))
    es_state["queued_departure_put_units"] = 0
    total_put_units = sched_retiring + sched_div + dep_puts

    if total_put_units > 0:
        # Check automatic switch to 5-year installment put notes if coverage breached
        auto_thr = es_state.get("auto_installment_switch_coverage")
        if (
            es_state["distribution_mode"] == "LUMP_SUM"
            and auto_thr is not None
            and compute_esop_repurchase_coverage(st, L.next_month(key, -1)) < D(auto_thr)
        ):
            es_state["distribution_mode"] = "INSTALLMENT_5YR"
            if not st.projection:
                st.events.append(
                    {
                        "event_id": f"ESOP-PUT-SWITCH-{key}",
                        "date": end,
                        "recorded_at": closing,
                        "kind": "ESOP_INSTALLMENT_PUT_SWITCH",
                        "text": (
                            f"ESOP distributions switched from lump-sum cash to "
                            f"{es_state['installment_years']}-year installment put notes "
                            "(IRC §409(h)(5))"
                        ),
                        "source": "RULE",
                        "fact_state": "SCENARIO",
                        "circle_visibility": normalize_circle_visibility(
                            None,
                            board_exec=end,
                            deal_prep_nda=end,
                            line_mgmt=closing,
                            all_staff=closing,
                            public=None,
                        ),
                    }
                )

        unit_price = D(es_state["current_unit_price"])
        put_usd = cents(Decimal(total_put_units) * unit_price)
        ev_id = f"ESOP-PUT-{key}"

        # Recognize total repurchase liability first (recycling shares inside trust)
        st.ledger.post(
            Journal(
                st.jid("J"),
                sponsor,
                key,
                end,
                closing,
                ev_id,
                (dr("PAID_IN_CAPITAL", put_usd), cr("ESOP_REPURCHASE_LIABILITY", put_usd)),
                memo=(
                    f"ESOP vested put & §401(a)(28) diversification obligation: "
                    f"{total_put_units:,} units @ ${unit_price}/unit"
                ),
            )
        )

        mode = es_state["distribution_mode"]
        if mode == "LUMP_SUM":
            cash_paid_now = put_usd
            note_issued = ZERO
            st.ledger.post(
                Journal(
                    st.jid("J"),
                    sponsor,
                    key,
                    end,
                    closing,
                    ev_id,
                    (dr("ESOP_REPURCHASE_LIABILITY", put_usd), cr("CASH", put_usd)),
                    memo=f"ESOP lump-sum repurchase distribution ({key})",
                )
            )
        else:
            n_yrs = int(es_state["installment_years"])
            per_inst = cents(put_usd / Decimal(n_yrs))
            cash_paid_now = per_inst
            note_issued = cents(put_usd - cash_paid_now)
            st.ledger.post(
                Journal(
                    st.jid("J"),
                    sponsor,
                    key,
                    end,
                    closing,
                    ev_id,
                    (dr("ESOP_REPURCHASE_LIABILITY", cash_paid_now), cr("CASH", cash_paid_now)),
                    memo=f"ESOP 5-yr put note installment 1/{n_yrs} paid ({key})",
                )
            )
            installments = []
            allocated_so_far = cash_paid_now
            for idx in range(1, n_yrs):
                inst_amt = per_inst if idx < n_yrs - 1 else cents(put_usd - allocated_so_far)
                allocated_so_far += inst_amt
                due_dt = L.month_end(L.next_month(key, 12 * idx))
                st.scheduled.append(
                    {
                        "date": due_dt,
                        "entity": sponsor,
                        "lines": [
                            dr("ESOP_REPURCHASE_LIABILITY", inst_amt),
                            cr("CASH", inst_amt),
                        ],
                        "event_id": ev_id,
                        "memo": f"ESOP put note installment {idx + 1}/{n_yrs} ({key} vintage)",
                        "extra": {},
                    }
                )
                installments.append({"due_date": due_dt.isoformat(), "amount_usd": str(inst_amt)})
            es_state["installment_notes"].append(
                {
                    "note_id": f"PUT-NOTE-{key}",
                    "origin_month": key,
                    "units": total_put_units,
                    "unit_price": str(unit_price),
                    "original_principal_usd": str(note_issued),
                    "note_rate": es_state["installment_note_rate"],
                    "remaining_installments": installments,
                }
            )

        rem_res = max(ZERO, D(es_state["esop_cash_reserve_usd"]) - cash_paid_now)
        es_state["esop_cash_reserve_usd"] = str(cents(rem_res))
        put_rec = {
            "month": key,
            "retiring_departing_units": sched_retiring,
            "diversification_401a28_units": sched_div,
            "separation_triggered_units": dep_puts,
            "total_units": total_put_units,
            "unit_price": str(unit_price),
            "total_obligation_usd": str(put_usd),
            "distribution_mode": mode,
            "cash_paid_now_usd": str(cash_paid_now),
            "put_note_liability_usd": str(note_issued),
        }
        es_state["repurchase_events"].append(put_rec)
        if not st.projection:
            st.events.append(
                {
                    "event_id": ev_id,
                    "date": end,
                    "recorded_at": closing,
                    "kind": "ESOP_REPURCHASE_PUT",
                    "text": (
                        f"ESOP repurchase {total_put_units:,} units @ ${unit_price} = "
                        f"${put_usd:,.2f} ({mode}; cash now ${cash_paid_now:,.2f}, "
                        f"note liability ${note_issued:,.2f})"
                    ),
                    "source": "RULE",
                    "fact_state": "SCENARIO",
                    "circle_visibility": normalize_circle_visibility(
                        None,
                        board_exec=end,
                        deal_prep_nda=end,
                        line_mgmt=closing if mode == "INSTALLMENT_5YR" else None,
                        all_staff=closing if mode == "INSTALLMENT_5YR" else None,
                        public=None,
                    ),
                }
            )


# --- Liquidity Policy, Trapped Cash & Window-Dressing Snapshot ---------------


def _total_trapped_cash(st: Any, through_month: str) -> Decimal:
    ls = st.liquidity_state
    if not ls.get("active"):
        return ZERO
    consented = set(ls.get("lender_consented_upstreams", []))
    trapped = ZERO
    for ent in ls.get("ring_fenced_entities", []):
        if ent in consented:
            continue
        cash = st.ledger.balances(entity=ent, through=through_month).get("CASH", ZERO)
        if cash > ZERO:
            trapped += cash
    return cents(trapped)


def _snapshot_entity_liquidity(st: Any, key: str) -> dict[str, Any]:
    ls = st.liquidity_state
    ents = sorted({e.entity_id for e in st.scenario.entities})
    ring_fenced = set(ls.get("ring_fenced_entities", [])) - set(
        ls.get("lender_consented_upstreams", [])
    )
    min_map = ls.get("entity_min_operating_cash", {})
    by_entity = {}
    total_cash = ZERO
    total_trapped = ZERO
    total_fungible = ZERO
    total_shortfall = ZERO

    for ent in ents:
        cash = cents(st.ledger.balances(entity=ent, through=key).get("CASH", ZERO))
        min_op = cents(D(min_map.get(ent, "0")))
        shortfall = max(ZERO, cents(min_op - cash))
        is_trapped = ent in ring_fenced
        trapped_amt = max(ZERO, cash) if is_trapped else ZERO
        fungible_amt = ZERO if is_trapped else max(ZERO, cash - min_op)
        by_entity[ent] = {
            "cash": str(cash),
            "min_operating_cash": str(min_op),
            "ring_fenced": is_trapped,
            "trapped_cash": str(trapped_amt),
            "fungible_excess_cash": str(fungible_amt),
            "shortfall": str(shortfall),
        }
        total_cash += cash
        total_trapped += trapped_amt
        total_fungible += fungible_amt
        total_shortfall += shortfall

    snap = {
        "month": key,
        "entities": by_entity,
        "consolidated_cash": str(cents(total_cash)),
        "total_trapped_cash": str(cents(total_trapped)),
        "total_fungible_excess_cash": str(cents(total_fungible)),
        "total_entity_cash_shortfall": str(cents(total_shortfall)),
        "continuity_reserve_remaining_usd": ls.get("continuity_reserve_remaining_usd", "0.00"),
    }
    ls["monthly_entity_liquidity"][key] = snap
    return snap


def finalize_liquidity_policy_tick(
    st: Any,
    key: str,
    end: date,
    closing: date,
    holds_accum: dict[str, Decimal],
) -> None:
    """Record month-end days 24..31 window-dressing AP holds and entity cash traps."""
    if not st.liquidity_state.get("active") and not st.workforce_cohorts:
        return
    if holds_accum:
        total_held = cents(sum(holds_accum.values(), ZERO))
        nxt = L.next_month(key, 1)
        ny, nm = map(int, nxt.split("-"))
        settle_dt = L.roll_forward(date(ny, nm, 5))
        vis = normalize_circle_visibility(
            None,
            board_exec=end,
            deal_prep_nda=end,
            line_mgmt=end,
            all_staff=None,
            public=None,
        )
        st.liquidity_state["window_dressing_holds"][key] = {
            "month": key,
            "held_days": "24..31",
            "total_held_usd": str(total_held),
            "by_entity": {e: str(cents(a)) for e, a in sorted(holds_accum.items())},
            "settlement_date": settle_dt.isoformat(),
            "circle_visibility": vis,
        }
        if not st.projection:
            st.events.append(
                {
                    "event_id": f"WD-HOLD-{key}",
                    "date": end,
                    "recorded_at": closing,
                    "kind": "WINDOW_DRESSING_AP_HOLD",
                    "text": (
                        f"Days 24..31 AP/PO check-run hold across {sorted(holds_accum)}: "
                        f"${total_held:,.2f} deferred past {key} covenant test to {settle_dt}"
                    ),
                    "source": "RULE",
                    "fact_state": "SCENARIO",
                    "circle_visibility": vis,
                }
            )
    snap = _snapshot_entity_liquidity(st, key)
    if D(snap["total_entity_cash_shortfall"]) > ZERO and not st.projection:
        st.flags["ENTITY_CASH_SHORTFALL"] = key


# --- Governance & Predicate Metrics (info_set / _ctx) ------------------------


def compute_v3_info_metrics(st: Any, when: date, closed: str) -> dict[str, Any]:
    """Compute all 8 state-derived v3 predicate metrics as of ``when`` / ``closed``."""
    liq_snap = st.liquidity_state.get("monthly_entity_liquidity", {}).get(closed)
    if liq_snap is None:
        liq_snap = _snapshot_entity_liquidity(st, closed)
    shortfall = cents(D(liq_snap["total_entity_cash_shortfall"]))
    cont_rem = cents(D(st.liquidity_state.get("continuity_reserve_remaining_usd", "0")))
    esop_cov = compute_esop_repurchase_coverage(st, closed)

    wm = st.workforce_state.get("monthly_metrics", {}).get(closed, {})
    attr_short = cents(D(wm.get("attrition_shortfall_usd", "0")))
    bench_pct = cents(D(wm.get("unassigned_bench_pct", "0")))
    overload = cents(D(wm.get("reviewer_overload_ratio", "0")))
    _, peer_wave = active_labor_market(st, L.month_key(when), None)

    cfo = st.seats.get("CFO", {})
    cfo_start = cfo.get("start")
    cfo_in_transition = bool(
        cfo.get("status") in ("TRANSITION", "INTERIM")
        or (cfo_start is not None and 0 <= (when - cfo_start).days < 180)
    )

    return {
        "info.entity_cash_shortfall": shortfall,
        "info.esop_repurchase_coverage": esop_cov,
        "info.continuity_reserve_remaining": cont_rem,
        "info.attrition_shortfall_usd": attr_short,
        "info.unassigned_bench_pct": bench_pct,
        "info.reviewer_overload_ratio": overload,
        "info.peer_layoff_wave_active": bool(peer_wave),
        "seat.cfo_in_transition": cfo_in_transition,
    }


# --- Control Actions A11, A12, A13 & Shocks ----------------------------------


def _select_cohorts(
    st: Any,
    *,
    cohort_ids: list[str] | None = None,
    entities: list[str] | None = None,
    lines: list[str] | None = None,
    functions: list[str] | None = None,
    tiers: list[str] | None = None,
    include_contractors: bool = False,
) -> list[dict[str, Any]]:
    matched = []
    for cid in sorted(st.workforce_cohorts):
        c = st.workforce_cohorts[cid]
        if cohort_ids is not None and cid not in cohort_ids:
            continue
        if entities is not None and c["entity"] not in entities:
            continue
        if lines is not None and c["line_id"] not in lines:
            continue
        if functions is not None and c["function"] not in functions:
            continue
        if tiers is not None and c["tier"] not in tiers:
            continue
        if (
            not include_contractors
            and c["tier"] == "CONTRACTOR"
            and tiers is None
            and cohort_ids is None
        ):
            continue
        matched.append(c)
    return matched


def handle_a11_workforce_buffer(
    st: Any, e: Event, snapshots: dict | None, govern_fn: Any, blocked_cls: Any
) -> None:
    """A11_WORKFORCE_BUFFER: pre-RIF reversible buffers, comp/ESOP stalls, lifeboats."""
    p = e.payload
    draw_usd = cents(D(p.get("continuity_reserve_draw_usd", "0")))
    if draw_usd > ZERO:
        rem = cents(D(st.liquidity_state.get("continuity_reserve_remaining_usd", "0")))
        if draw_usd > rem:
            raise blocked_cls(
                f"Continuity Reserve draw ${draw_usd:,.2f} exceeds remaining ${rem:,.2f}"
            )

    band = int(p.get("band", 2 if draw_usd > ZERO and p.get("requires_vote") else 1))
    if draw_usd > ZERO:
        m_class = "CONTINUITY_RESERVE_DRAW"
        route = ["CHC", "FI"]
    elif p.get("switch_esop_puts_to_5yr_installments") or D(
        p.get("bonus_accrual_markdown_pct", "0")
    ) >= Decimal("0.50"):
        m_class = "COMPENSATION_ESOP_POLICY"
        route = ["CHC"]
    else:
        m_class = "WORKFORCE_RESTRUCTURING"
        route = ["CHC"]
    requires_vote = bool(p.get("requires_vote", band >= 2))

    target_lines = p.get("lines")
    target_entities = p.get("entities")
    target_functions = p.get("functions")
    target_cohorts = p.get("cohort_ids")

    def apply(t: Any) -> None:
        ensure_v3_initialized(t)
        k = L.month_key(e.effective_at)
        rec = max(e.effective_at, e.recorded_at or e.effective_at)
        close_k = L.workday(k, t.scenario.policy.close_workday)
        orig_k = k if rec > close_k else None
        ws = t.workforce_state
        levers = []

        matched_emp = _select_cohorts(
            t,
            cohort_ids=target_cohorts,
            entities=target_entities,
            lines=target_lines,
            functions=target_functions,
            include_contractors=False,
        )

        # 1. Backfill / requisition freeze (collapse recruiter reqs first: HIRE_05)
        if p.get("backfill_freeze"):
            held_total = 0
            for c in matched_emp:
                c["backfill_frozen"] = True
                held_total += c["open_requisitions"]
                c["held_requisitions"] += c["open_requisitions"]
                c["open_requisitions"] = 0
            for c in t.workforce_cohorts.values():
                if c["tier"] == "RECRUITER_HR" and c["open_requisitions"] > 0:
                    held_total += c["open_requisitions"]
                    c["held_requisitions"] += c["open_requisitions"]
                    c["open_requisitions"] = 0
            levers.append(f"backfill_freeze(held_reqs={held_total})")

        # 2. Offer start-date deferral
        defer_m = int(p.get("start_date_deferral_months", 0))
        if defer_m > 0:
            rel_key = L.next_month(k, defer_m)
            def_cnt = 0
            for c in matched_emp:
                if c["pending_offers"] > 0:
                    def_cnt += c["pending_offers"]
                    c["deferred_offers"].append([rel_key, c["pending_offers"]])
                    c["pending_offers"] = 0
            levers.append(f"start_date_deferral({def_cnt}_offers_to_{rel_key})")

        # 3. Contractor & T&E discretionary cut
        contractor_cut = D(p.get("contractor_cut_pct", "0"))
        if contractor_cut > ZERO:
            matched_con = _select_cohorts(
                t,
                cohort_ids=target_cohorts,
                entities=target_entities,
                lines=target_lines,
                functions=target_functions,
                tiers=["CONTRACTOR"],
                include_contractors=True,
            )
            cut_con = 0
            for c in matched_con:
                drop = int(
                    (Decimal(c["headcount"]) * min(Decimal(1), contractor_cut)).to_integral_value(
                        rounding=ROUND_HALF_EVEN
                    )
                )
                c["headcount"] = max(0, c["headcount"] - drop)
                cut_con += drop
            levers.append(f"contractor_cut({cut_con}_contractors)")

        te_cut = cents(D(p.get("te_discretionary_cut_usd", "0")))
        if te_cut > ZERO:
            lids = target_lines or sorted(t.lines.keys())
            per_line = cents(te_cut / Decimal(max(1, len(lids))))
            for lid in lids:
                cur_cut = D(ws["te_line_cuts_usd"].get(lid, "0"))
                ws["te_line_cuts_usd"][lid] = str(cents(cur_cut + per_line))
            ws["micro_spend_gate_usd"] = str(p.get("micro_spend_gate_usd", "40"))
            levers.append(f"te_cut(${te_cut:,.2f}/mo)")

        # 4. Bonus-accrual markdown (prospective + retroactive GL 2030 catch-up)
        bonus_md = D(p.get("bonus_accrual_markdown_pct", "0"))
        markdown_by_ent: dict[str, str] = {}
        if bonus_md > ZERO:
            clamped = min(Decimal(1), bonus_md)
            for c in matched_emp:
                c["bonus_accrual_factor"] = str(
                    max(ZERO, D(c["bonus_accrual_factor"]) * (Decimal(1) - clamped))
                )
            if p.get("retroactive_ytd_markdown", True):
                aff_ents = sorted(
                    {c["entity"] for c in matched_emp} or set(target_entities or ["SHI"])
                )
                for ent in aff_ents:
                    accrued = -t.ledger.balances(entity=ent).get("ACCRUED_BONUS", ZERO)
                    rev_amt = cents(accrued * clamped)
                    if rev_amt > ZERO:
                        t.ledger.post(
                            Journal(
                                t.jid("J"),
                                ent,
                                k,
                                e.effective_at,
                                rec,
                                e.event_id,
                                (dr("ACCRUED_BONUS", rev_amt), cr("OPEX:BONUS_ACCRUAL", rev_amt)),
                                memo=f"GL 2030 YTD accrued bonus markdown ({int(clamped * 100)}%)",
                                original_period=orig_k,
                            )
                        )
                        markdown_by_ent[ent] = str(rev_amt)
            levers.append(f"bonus_markdown({int(clamped * 100)}%)")

        # 5. 60-day compensation/merit cycle stall
        stall_d = int(p.get("comp_cycle_stall_days", 0))
        if stall_d > 0:
            ws["comp_cycle_stall_days"] = max(ws.get("comp_cycle_stall_days", 0), stall_d)
            levers.append(f"comp_cycle_stall({stall_d}d)")

        # 6. RTO anchor tightening & PIP / unregretted-attrition quota (constructive friction)
        rto_days = p.get("rto_anchor_days")
        pip_q = D(p.get("pip_quota_pct", "0"))
        if rto_days is not None or pip_q > ZERO:
            boost = ZERO
            if rto_days is not None and int(rto_days) >= 4:
                boost += Decimal("0.04")
                t.flags["DOCTRINAL_DRIFT_SH_PNC_001"] = e.effective_at.isoformat()
                levers.append(f"rto_anchor({int(rto_days)}d)")
            if pip_q > ZERO:
                boost += Decimal("0.03")
                t.flags["DOCTRINAL_DRIFT_SH_PNC_001"] = e.effective_at.isoformat()
                levers.append(f"pip_quota({pip_q})")
            if bonus_md >= Decimal("0.50"):
                boost += Decimal("0.03")
            for c in matched_emp:
                if rto_days is not None:
                    c["rto_anchor_days"] = int(rto_days)
                if pip_q > ZERO and c["bargaining_unit"] == "NONE":
                    c["pip_quota_pct"] = str(pip_q)
                c["expected_friction_attrition_boost"] = str(
                    min(Decimal("0.15"), D(c["expected_friction_attrition_boost"]) + boost)
                )

        # 7. Continuity Reserve draw & cross-line redeployment (SH-PNC-001)
        if draw_usd > ZERO:
            ls = t.liquidity_state
            cont_ent = ls.get("continuity_reserve_entity", "SHI")
            ls["continuity_reserve_remaining_usd"] = str(
                cents(D(ls["continuity_reserve_remaining_usd"]) - draw_usd)
            )
            t.ledger.post(
                Journal(
                    t.jid("J"),
                    cont_ent,
                    k,
                    e.effective_at,
                    rec,
                    e.event_id,
                    (dr("CONTINUITY_RESERVE", draw_usd), cr("PAID_IN_CAPITAL", draw_usd)),
                    memo="SH-PNC-001 Continuity Reserve draw for workforce bridging/redeployment",
                    original_period=orig_k,
                )
            )
            bridge_ent = p.get("bridge_recipient_entity")
            if bridge_ent and bridge_ent != cont_ent:
                t.ledger.post(
                    Journal(
                        t.jid("J"),
                        cont_ent,
                        k,
                        e.effective_at,
                        rec,
                        e.event_id,
                        (dr("IC_EXPENSE", draw_usd), cr("CASH", draw_usd)),
                        memo=f"SH-PNC-001 Continuity Reserve cash bridge to {bridge_ent}",
                        original_period=orig_k,
                        counterparty_entity=bridge_ent,
                    )
                )
                t.ledger.post(
                    Journal(
                        t.jid("J"),
                        bridge_ent,
                        k,
                        e.effective_at,
                        rec,
                        e.event_id,
                        (dr("CASH", draw_usd), cr("IC_REVENUE", draw_usd)),
                        memo=f"SH-PNC-001 Continuity Reserve cash bridge from {cont_ent}",
                        original_period=orig_k,
                        counterparty_entity=cont_ent,
                    )
                )
            redep_from = p.get("redeploy_from_line")
            redep_to = p.get("redeploy_to_line")
            redep_hc = int(p.get("redeploy_headcount", 0))
            if redep_from and redep_to and redep_hc > 0:
                _transfer_between_lines(
                    t, redep_from, redep_to, redep_hc, p.get("redeploy_tier", "PREPARER")
                )
            t.flags["CONTINUITY_REVIEW_COMPLETED"] = e.effective_at.isoformat()
            ls["continuity_reserve_draws"].append(
                {
                    "event_id": e.event_id,
                    "date": e.effective_at.isoformat(),
                    "amount_usd": str(draw_usd),
                    "redeploy_from_line": redep_from,
                    "redeploy_to_line": redep_to,
                    "redeploy_headcount": redep_hc,
                }
            )
            levers.append(f"continuity_reserve_draw(${draw_usd:,.2f})")

        if p.get("complete_continuity_review"):
            t.flags["CONTINUITY_REVIEW_COMPLETED"] = e.effective_at.isoformat()
            levers.append("continuity_review_completed")

        # 8. Selective pre-RIF lifeboat transfers
        lb_list = list(p.get("lifeboat_transfers", []))
        for lb in lb_list:
            moved = _transfer_between_lines(
                t,
                lb["from_line"],
                lb["to_line"],
                int(lb.get("headcount", 1)),
                lb.get("tier", "REVIEWER"),
            )
            rec_lb = {
                "event_id": e.event_id,
                "date": e.effective_at.isoformat(),
                "staff_label": lb.get("staff_label", "protected_lead"),
                "from_line": lb["from_line"],
                "to_line": lb["to_line"],
                "tier": lb.get("tier", "REVIEWER"),
                "headcount": moved,
            }
            ws["lifeboat_transfers"].append(rec_lb)
            levers.append(f"lifeboat({lb['from_line']}->{lb['to_line']}:{moved})")

        # 9. Optional ESOP 5-year installment put-note switch
        if p.get("switch_esop_puts_to_5yr_installments") and t.esop_state.get("active"):
            t.esop_state["distribution_mode"] = "INSTALLMENT_5YR"
            levers.append("esop_5yr_installment_switch")

        staff_vis = (
            rec
            if (
                rto_days is not None or stall_d > 0 or p.get("switch_esop_puts_to_5yr_installments")
            )
            else None
        )
        vis = normalize_circle_visibility(
            p.get("circle_visibility"),
            board_exec=rec,
            deal_prep_nda=rec,
            line_mgmt=rec + timedelta(days=2),
            all_staff=staff_vis,
            public=None,
        )
        buf_rec = {
            "event_id": e.event_id,
            "effective_at": e.effective_at.isoformat(),
            "levers": levers,
            "bonus_markdown_by_entity": markdown_by_ent,
            "continuity_reserve_draw_usd": str(draw_usd),
            "lifeboat_transfers": lb_list,
            "circle_visibility": vis,
        }
        ws["buffers"].append(buf_rec)
        if not t.projection:
            t.events.append(
                {
                    "event_id": f"{e.event_id}-APPLIED",
                    "date": e.effective_at,
                    "recorded_at": e.recorded_at or e.effective_at,
                    "kind": "A11_WORKFORCE_BUFFER",
                    "text": f"Workforce buffer {e.event_id}: {', '.join(levers) or 'no-op'}",
                    "source": "Control action",
                    "fact_state": e.fact_state,
                    "circle_visibility": vis,
                }
            )

    matter = {
        "class": m_class,
        "band": max(2, band) if requires_vote else 1,
        "route": route,
        "commitment": str(draw_usd),
        "summary": p.get("summary", f"Workforce buffer {e.event_id}"),
        "requires_vote": requires_vote,
    }
    govern_fn(st, e, snapshots, matter, apply)


def _transfer_between_lines(t: Any, from_line: str, to_line: str, count: int, tier: str) -> int:
    src = [
        c
        for c in t.workforce_cohorts.values()
        if c["line_id"] == from_line and c["tier"] == tier and c["headcount"] > 0
    ]
    dst = [c for c in t.workforce_cohorts.values() if c["line_id"] == to_line and c["tier"] == tier]
    if not src or not dst or count <= 0:
        return 0
    moved = min(count, int(src[0]["headcount"]))
    src[0]["headcount"] -= moved
    dst[0]["headcount"] += moved
    return int(moved)


def _resolve_reduction_plan(
    st: Any,
    p: dict[str, Any],
    *,
    is_micro: bool,
    blocked_cls: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int], Decimal]:
    """Compute exact cohort cuts, SMART_TD/BMWED union bumping, site totals & severance USD."""
    raw_cuts: dict[str, int] = {}
    if "cuts" in p and isinstance(p["cuts"], dict):
        for cid, cnt in p["cuts"].items():
            if cid not in st.workforce_cohorts:
                raise blocked_cls(f"unknown workforce cohort {cid}")
            raw_cuts[cid] = int(cnt)
    else:
        pct = D(p.get("reduction_pct", "0.10"))
        matched = _select_cohorts(
            st,
            cohort_ids=p.get("cohort_ids"),
            entities=p.get("entities"),
            lines=p.get("lines"),
            functions=p.get("functions"),
            tiers=p.get("tiers"),
            include_contractors=False,
        )
        for c in matched:
            cnt = int((Decimal(c["headcount"]) * pct).to_integral_value(rounding=ROUND_HALF_EVEN))
            if cnt > 0:
                raw_cuts[c["cohort_id"]] = cnt

    if not raw_cuts or sum(raw_cuts.values()) <= 0:
        raise blocked_cls("reduction specifies zero separated employees")

    # Enforce SMART_TD / BMWED railway union seniority bumping & RUIA furlough rules
    final_cuts: dict[str, int] = {}
    bumping_records: list[dict[str, Any]] = []
    for cid, req_cnt in sorted(raw_cuts.items()):
        c = st.workforce_cohorts[cid]
        if c["tier"] == "CONTRACTOR":
            raise blocked_cls(f"cohort {cid} is CONTRACTOR; use A11 contractor_cut_pct")
        cnt = min(req_cnt, c["headcount"])
        if cnt <= 0:
            continue
        if c["bargaining_unit"] in ("SMART_TD", "BMWED"):
            if p.get("force_direct_union_cut"):
                raise blocked_cls(
                    f"CBA_BUMPING_RIGHTS: {c['bargaining_unit']} union seniority bumping & "
                    f"RUIA furlough protection block direct at-will termination on {cid}"
                )
            # Bump onto non-union cohorts at same entity first, then affiliated WY rail entity ARU
            candidates = [
                other
                for other in st.workforce_cohorts.values()
                if other["bargaining_unit"] == "NONE"
                and other["tier"] != "CONTRACTOR"
                and other["entity"] == c["entity"]
            ] + [
                other
                for other in st.workforce_cohorts.values()
                if other["bargaining_unit"] == "NONE"
                and other["tier"] != "CONTRACTOR"
                and c["entity"] == "BST"
                and other["entity"] == "ARU"
            ]
            rem_bump = cnt
            for cand in candidates:
                avail = cand["headcount"] - final_cuts.get(cand["cohort_id"], 0)
                if avail <= 0:
                    continue
                take = min(rem_bump, avail)
                final_cuts[cand["cohort_id"]] = final_cuts.get(cand["cohort_id"], 0) + take
                bumping_records.append(
                    {
                        "protected_cohort_id": cid,
                        "bargaining_unit": c["bargaining_unit"],
                        "bumped_onto_cohort_id": cand["cohort_id"],
                        "headcount_bumped": take,
                        "rule": "CBA_SENIORITY_BUMPING_AND_RUIA",
                    }
                )
                rem_bump -= take
                if rem_bump == 0:
                    break
            if rem_bump > 0:
                if not p.get("cba_furlough_approved"):
                    raise blocked_cls(
                        f"CBA_BUMPING_EXHAUSTED: insufficient non-union staff to absorb "
                        f"{rem_bump} {c['bargaining_unit']} bumped cuts "
                        "without cba_furlough_approved"
                    )
                final_cuts[cid] = final_cuts.get(cid, 0) + rem_bump
        else:
            avail = c["headcount"] - final_cuts.get(cid, 0)
            if avail > 0:
                final_cuts[cid] = final_cuts.get(cid, 0) + min(cnt, avail)

    sev_weeks = D(p.get("severance_weeks", "12" if p.get("mode") == "VOLUNTARY_BUYOUT" else "8"))
    pay_in_lieu_warn = bool(p.get("pay_in_lieu_of_warn", False))

    site_totals: dict[str, int] = {}
    impacts: list[dict[str, Any]] = []
    total_sev = ZERO
    for cid, cnt in sorted(final_cuts.items()):
        if cnt <= 0:
            continue
        c = st.workforce_cohorts[cid]
        site = c["site"]
        site_totals[site] = site_totals.get(site, 0) + cnt

    if is_micro:
        for site, s_cnt in site_totals.items():
            if s_cnt >= 50:
                raise blocked_cls(
                    f"SUB_WARN_MICRO_CUT at {site} ({s_cnt} staff) meets/exceeds 50-employee "
                    f"WARN threshold; use A13_PROGRAM_RESTRUCTURING"
                )

    for cid, cnt in sorted(final_cuts.items()):
        if cnt <= 0:
            continue
        c = st.workforce_cohorts[cid]
        site = c["site"]
        cal_warn = (
            not is_micro
            and site == "SACRAMENTO_CA"
            and st.workforce_state["opening_site_staff"].get("SACRAMENTO_CA", 0) >= 75
            and site_totals.get("SACRAMENTO_CA", 0) >= 50
        )
        fed_warn = (
            not is_micro
            and site != "SACRAMENTO_CA"
            and st.workforce_state["opening_site_staff"].get(site, 0) >= 100
            and site_totals.get(site, 0) >= 50
        )
        extra_warn_wks = Decimal("8.5714") if (cal_warn or fed_warn) and pay_in_lieu_warn else ZERO
        per_head_sev = D(c["quarterly_base_wage"]) * ((sev_weeks + extra_warn_wks) / Decimal(13))
        coh_sev = cents(per_head_sev * Decimal(cnt))
        total_sev += coh_sev
        impacts.append(
            {
                "cohort_id": cid,
                "entity": c["entity"],
                "line_id": c["line_id"],
                "function": c["function"],
                "tier": c["tier"],
                "site": site,
                "bargaining_unit": c["bargaining_unit"],
                "separated_headcount": cnt,
                "severance_usd": str(coh_sev),
                "cal_warn_applicable": cal_warn,
                "federal_warn_applicable": fed_warn,
            }
        )

    return impacts, bumping_records, site_totals, cents(total_sev)


def _execute_reduction_postings(
    t: Any,
    e: Event,
    p: dict[str, Any],
    *,
    kind_label: str,
    mode_label: str,
    impacts: list[dict[str, Any]],
    bumping_records: list[dict[str, Any]],
    site_totals: dict[str, int],
    assumption_of_risk: dict[str, Any] | None = None,
) -> None:
    k = L.month_key(e.effective_at)
    ws = t.workforce_state
    total_cut = sum(x["separated_headcount"] for x in impacts)

    # OWBPA 21-day individual vs 45-day group consideration + 7-day revocation
    is_group = total_cut >= 2 or mode_label in ("VOLUNTARY_BUYOUT", "PROGRAM_RIF")
    owbpa_days = 45 if is_group else 21
    revoc_days = 7

    cal_warn_triggered = any(x["cal_warn_applicable"] for x in impacts)
    fed_warn_triggered = any(x["federal_warn_applicable"] for x in impacts)
    warn_triggered = cal_warn_triggered or fed_warn_triggered

    prep_days = int(p.get("prep_days", 21 if kind_label == "A13_PROGRAM_RESTRUCTURING" else 14))
    comm_date = e.effective_at + timedelta(days=prep_days)
    line_brief_date = max(
        e.effective_at, comm_date - timedelta(days=int(p.get("line_mgmt_lead_days", 3)))
    )

    sev_by_ent: dict[str, Decimal] = {}
    ca_final_pay_by_ent: dict[str, Decimal] = {}
    wy_final_pay_by_ent: dict[str, Decimal] = {}

    for imp in impacts:
        c = t.workforce_cohorts[imp["cohort_id"]]
        c["headcount"] = max(0, c["headcount"] - imp["separated_headcount"])
        c["backfill_frozen"] = True
        c["held_requisitions"] += c["open_requisitions"]
        c["open_requisitions"] = 0
        ent = imp["entity"]
        amt = D(imp["severance_usd"])
        sev_by_ent[ent] = sev_by_ent.get(ent, ZERO) + amt
        if imp["site"] == "SACRAMENTO_CA":
            # CA Labor Code §201 immediate final pay share (25% immediate, 75% post-OWBPA release)
            imm = cents(amt * Decimal("0.25"))
            ca_final_pay_by_ent[ent] = ca_final_pay_by_ent.get(ent, ZERO) + imm
        elif imp["site"] == "WYOMING":
            # WY W.S. 27-4-104 5-working-day final pay share (25% within 5 business days)
            wy_imm = cents(amt * Decimal("0.25"))
            wy_final_pay_by_ent[ent] = wy_final_pay_by_ent.get(ent, ZERO) + wy_imm

    # Post ASC 420 / severance accrual & jurisdictional cash settlement schedules
    rec = max(e.effective_at, e.recorded_at or e.effective_at)
    close_k = L.workday(k, t.scenario.policy.close_workday)
    orig_k = k if rec > close_k else None

    def _sched_extra(due_dt: date) -> dict[str, Any]:
        if rec <= due_dt:
            return {}
        due_p = L.month_key(due_dt)
        due_close = L.workday(due_p, t.scenario.policy.close_workday)
        ex: dict[str, Any] = {"recorded": rec}
        if rec > due_close:
            ex["original_period"] = due_p
        return ex

    wy_5day_dt = _add_business_days(comm_date, 5)
    owbpa_settle_dt = comm_date + timedelta(days=owbpa_days + revoc_days)
    for ent, total_amt in sorted(sev_by_ent.items()):
        if total_amt <= ZERO:
            continue
        t.ledger.post(
            Journal(
                t.jid("J"),
                ent,
                k,
                e.effective_at,
                rec,
                e.event_id,
                (dr("OPEX:SEVERANCE", total_amt), cr("ACCRUED_SEVERANCE", total_amt)),
                memo=f"{kind_label} severance accrual ({ent}, OWBPA {owbpa_days}+{revoc_days}d)",
                original_period=orig_k,
            )
        )
        ca_imm = ca_final_pay_by_ent.get(ent, ZERO)
        wy_imm = wy_final_pay_by_ent.get(ent, ZERO)
        rem_sev = cents(total_amt - ca_imm - wy_imm)
        if ca_imm > ZERO:
            if L.month_key(comm_date) == k:
                rec_comm = max(comm_date, rec)
                t.ledger.post(
                    Journal(
                        t.jid("J"),
                        ent,
                        k,
                        comm_date,
                        rec_comm,
                        e.event_id,
                        (dr("ACCRUED_SEVERANCE", ca_imm), cr("CASH", ca_imm)),
                        memo="CA Labor Code §201 immediate final separation settlement",
                        original_period=k if rec_comm > close_k else None,
                    )
                )
            else:
                t.scheduled.append(
                    {
                        "date": comm_date,
                        "entity": ent,
                        "lines": [dr("ACCRUED_SEVERANCE", ca_imm), cr("CASH", ca_imm)],
                        "event_id": e.event_id,
                        "memo": "CA Labor Code §201 immediate final separation settlement",
                        "extra": _sched_extra(comm_date),
                    }
                )
        if wy_imm > ZERO:
            if L.month_key(wy_5day_dt) == k:
                rec_wy = max(wy_5day_dt, rec)
                t.ledger.post(
                    Journal(
                        t.jid("J"),
                        ent,
                        k,
                        wy_5day_dt,
                        rec_wy,
                        e.event_id,
                        (dr("ACCRUED_SEVERANCE", wy_imm), cr("CASH", wy_imm)),
                        memo="Wyoming W.S. 27-4-104 5-working-day separation settlement",
                        original_period=k if rec_wy > close_k else None,
                    )
                )
            else:
                t.scheduled.append(
                    {
                        "date": wy_5day_dt,
                        "entity": ent,
                        "lines": [dr("ACCRUED_SEVERANCE", wy_imm), cr("CASH", wy_imm)],
                        "event_id": e.event_id,
                        "memo": "Wyoming W.S. 27-4-104 5-working-day separation settlement",
                        "extra": _sched_extra(wy_5day_dt),
                    }
                )
        if rem_sev > ZERO:
            t.scheduled.append(
                {
                    "date": owbpa_settle_dt,
                    "entity": ent,
                    "lines": [dr("ACCRUED_SEVERANCE", rem_sev), cr("CASH", rem_sev)],
                    "event_id": e.event_id,
                    "memo": f"OWBPA {owbpa_days}+{revoc_days}d release severance settlement",
                    "extra": _sched_extra(owbpa_settle_dt),
                }
            )

    # Track rolling 90-day site cuts (sub-WARN aggregation audit)
    for site, s_cnt in sorted(site_totals.items()):
        ws["site_cut_history"].append(
            {"event_id": e.event_id, "date": comm_date.isoformat(), "site": site, "count": s_cnt}
        )
        rolling_90d = sum(
            row["count"]
            for row in ws["site_cut_history"]
            if row["site"] == site and 0 <= (comm_date - date.fromisoformat(row["date"])).days <= 90
        )
        if rolling_90d >= 50 and not warn_triggered:
            t.flags[f"WARN_90D_AGGREGATION_EXPOSURE:{site}"] = comm_date.isoformat()

    # Check Wyoming Workforce Development Training Fund Grant Clawback
    wy_clawback_usd = ZERO
    open_wy = ws["opening_site_staff"].get("WYOMING", 0)
    cur_wy = sum(
        c["headcount"]
        for c in t.workforce_cohorts.values()
        if c["site"] == "WYOMING" and c["tier"] != "CONTRACTOR"
    )
    floor_pct = D(t.liquidity_state.get("wy_grant_retention_floor_pct", "0.85"))
    if (
        open_wy > 0
        and not ws["wy_grant_clawed_back"]
        and mode_label != "VOLUNTARY_BUYOUT"
        and site_totals.get("WYOMING", 0) > 0
        and Decimal(cur_wy) < Decimal(open_wy) * floor_pct
    ):
        ws["wy_grant_clawed_back"] = True
        wy_clawback_usd = cents(D(t.liquidity_state.get("wy_grant_clawback_usd", "450000")))
        wy_ent = (
            "ARU"
            if any(x.entity_id == "ARU" for x in t.scenario.entities)
            else impacts[0]["entity"]
        )
        if wy_clawback_usd > ZERO:
            t.ledger.post(
                Journal(
                    t.jid("J"),
                    wy_ent,
                    k,
                    e.effective_at,
                    rec,
                    e.event_id,
                    (
                        dr("OPEX:GRANT_CLAWBACK", wy_clawback_usd),
                        cr("ACCRUED_LIABILITIES", wy_clawback_usd),
                    ),
                    memo="Wyoming Workforce Development Training Fund headcount-retention clawback",
                    original_period=orig_k,
                )
            )
            claw_pay = e.effective_at + timedelta(days=30)
            t.scheduled.append(
                {
                    "date": claw_pay,
                    "entity": wy_ent,
                    "lines": [
                        dr("ACCRUED_LIABILITIES", wy_clawback_usd),
                        cr("CASH", wy_clawback_usd),
                    ],
                    "event_id": e.event_id,
                    "memo": "Wyoming Workforce Grant clawback remittance",
                    "extra": _sched_extra(claw_pay),
                }
            )
            t.flags["WY_WORKFORCE_GRANT_CLAWBACK"] = e.effective_at.isoformat()

    # Queue departing vested ESOP puts if ESOP active
    if t.esop_state.get("active"):
        units_per = int(t.esop_state.get("put_units_per_separated_employee", 0))
        if units_per > 0:
            t.esop_state["queued_departure_put_units"] = (
                int(t.esop_state.get("queued_departure_put_units", 0)) + total_cut * units_per
            )

    # Create Cal-WARN / Federal WARN obligation if triggered
    if warn_triggered:
        oid = f"WARN-NOTICE-{e.event_id}"
        t.obligations[oid] = {
            "obligation_id": oid,
            "kind": "CAL_WARN_60D_NOTICE" if cal_warn_triggered else "FEDERAL_WARN_60D_NOTICE",
            "entity": "SHI" if cal_warn_triggered else impacts[0]["entity"],
            "period": L.month_key(comm_date),
            "due": comm_date,
            "perform_on": comm_date,
            "due_basis": (
                "Cal. Lab. Code §1400 (75-employee establishment, >=50 layoffs)"
                if cal_warn_triggered
                else "29 U.S.C. §2102 (60-day WARN notice)"
            ),
            "status": "SCHEDULED",
            "instrument_id": None,
            "performed": None,
            "fact_state": "SCENARIO",
        }

    pub_date = (
        max(comm_date, rec) if (warn_triggered or bool(p.get("public_disclosed", False))) else None
    )
    vis = normalize_circle_visibility(
        p.get("circle_visibility"),
        board_exec=rec,
        deal_prep_nda=max(e.effective_at + timedelta(days=1), rec),
        line_mgmt=max(line_brief_date, rec),
        all_staff=max(comm_date, rec),
        public=pub_date,
    )

    owbpa_rec = {
        "event_id": e.event_id,
        "prepared_at": (e.effective_at + timedelta(days=1)).isoformat(),
        "staff_communicated_at": comm_date.isoformat(),
        "consideration_days": owbpa_days,
        "revocation_days": revoc_days,
        "decisional_unit_disclosure_required": is_group,
        "decisional_units": sorted({x["line_id"] for x in impacts}),
        "total_separated": total_cut,
        "circle_visibility": normalize_circle_visibility(
            None,
            board_exec=e.effective_at,
            deal_prep_nda=e.effective_at + timedelta(days=1),
            line_mgmt=None,
            all_staff=None,
            public=None,
        ),
    }
    ws["owbpa_disclosures"].append(owbpa_rec)
    ws["union_bumping_log"].extend(bumping_records)

    red_rec = {
        "event_id": e.event_id,
        "kind": kind_label,
        "mode": mode_label,
        "effective_at": e.effective_at.isoformat(),
        "staff_communicated_at": comm_date.isoformat(),
        "total_separated": total_cut,
        "site_summary": site_totals,
        "cohort_impacts": impacts,
        "union_bumping": bumping_records,
        "owbpa_consideration_days": owbpa_days,
        "owbpa_revocation_days": revoc_days,
        "decisional_unit_disclosure_required": is_group,
        "cal_warn_triggered": cal_warn_triggered,
        "federal_warn_triggered": fed_warn_triggered,
        "wy_5day_settlement_date": wy_5day_dt.isoformat() if site_totals.get("WYOMING") else None,
        "wy_grant_clawback_usd": str(wy_clawback_usd),
        "severance_by_entity": {ent: str(cents(v)) for ent, v in sorted(sev_by_ent.items())},
        "continuity_review_used": "CONTINUITY_REVIEW_COMPLETED" in t.flags,
        "assumption_of_risk": assumption_of_risk,
        "circle_visibility": vis,
    }
    ws["reductions"].append(red_rec)
    t.flags["OPEX_TAKEOUT_COMMITTED"] = e.effective_at.isoformat()

    if not t.projection:
        t.events.append(
            {
                "event_id": f"{e.event_id}-EXEC",
                "date": e.effective_at,
                "recorded_at": e.recorded_at or e.effective_at,
                "kind": kind_label,
                "text": (
                    f"{kind_label} ({mode_label}): {total_cut} staff across {site_totals}; "
                    f"OWBPA {owbpa_days}+{revoc_days}d; Cal-WARN={cal_warn_triggered}; "
                    f"WY-clawback=${wy_clawback_usd:,.2f}"
                ),
                "source": "Control action",
                "fact_state": e.fact_state,
                "circle_visibility": vis,
            }
        )


def handle_a12_targeted_reduction(
    st: Any, e: Event, snapshots: dict | None, govern_fn: Any, blocked_cls: Any
) -> None:
    """A12_TARGETED_REDUCTION: voluntary buyout or sub-WARN micro-cut (<50/site) + OWBPA 21d/45d."""
    p = e.payload
    mode = p.get("mode", "SUB_WARN_MICRO_CUT")
    if mode not in ("VOLUNTARY_BUYOUT", "SUB_WARN_MICRO_CUT"):
        raise blocked_cls(f"unknown A12 mode {mode}")

    impacts, bumping, site_totals, total_sev = _resolve_reduction_plan(
        st, p, is_micro=(mode == "SUB_WARN_MICRO_CUT"), blocked_cls=blocked_cls
    )
    requires_vote = bool(
        p.get(
            "requires_vote",
            int(p.get("band", 1)) >= 2 or total_sev >= D(st.scenario.materiality.overall),
        )
    )

    def apply(t: Any) -> None:
        imp_t, bump_t, sites_t, _ = _resolve_reduction_plan(
            t, p, is_micro=(mode == "SUB_WARN_MICRO_CUT"), blocked_cls=blocked_cls
        )
        _execute_reduction_postings(
            t,
            e,
            p,
            kind_label="A12_TARGETED_REDUCTION",
            mode_label=mode,
            impacts=imp_t,
            bumping_records=bump_t,
            site_totals=sites_t,
        )

    matter = {
        "class": "WORKFORCE_RESTRUCTURING",
        "band": max(2, int(p.get("band", 2))) if requires_vote else 1,
        "route": ["CHC", "FI"] if requires_vote else ["CHC"],
        "commitment": str(total_sev),
        "summary": p.get("summary", f"Targeted reduction {e.event_id} ({mode})"),
        "requires_vote": requires_vote,
    }
    govern_fn(st, e, snapshots, matter, apply)


def handle_a13_program_restructuring(
    st: Any, e: Event, snapshots: dict | None, govern_fn: Any, blocked_cls: Any
) -> None:
    """A13_PROGRAM_RESTRUCTURING: Band 2/3 meso/macro RIF with SH-PNC-001 / Assumption of Risk."""
    p = e.payload
    has_cont_review = bool(
        "CONTINUITY_REVIEW_COMPLETED" in st.flags or p.get("continuity_review_completed")
    )
    aor = p.get("assumption_of_risk")
    if not has_cont_review and not aor:
        raise blocked_cls(
            "SH-PNC-001 requires a completed Continuity Review or formal SH-GOV-RISK-001 "
            "Assumption of Risk before Band 2/3 program restructuring"
        )
    if aor is not None:
        for req_field in ("finding", "dissenting_office", "mitigations"):
            if not str(aor.get(req_field, "")).strip():
                raise blocked_cls(f"Assumption of Risk missing required field {req_field}")

    impacts, bumping, site_totals, total_sev = _resolve_reduction_plan(
        st, p, is_micro=False, blocked_cls=blocked_cls
    )
    total_emp = max(
        1,
        sum(c["headcount"] for c in st.workforce_cohorts.values() if c["tier"] != "CONTRACTOR"),
    )
    cut_count = sum(x["separated_headcount"] for x in impacts)
    band = int(
        p.get("band", 3 if Decimal(cut_count) / Decimal(total_emp) >= Decimal("0.15") else 2)
    )

    def apply(t: Any) -> None:
        if p.get("continuity_review_completed"):
            t.flags["CONTINUITY_REVIEW_COMPLETED"] = e.effective_at.isoformat()
        if aor is not None:
            t.flags.setdefault("ASSUMPTIONS_OF_RISK", []).append(
                {
                    "matter_id": e.event_id,
                    "date": e.effective_at.isoformat(),
                    "form": "SH-GOV-RISK-001",
                    **aor,
                }
            )
        # Optional offshore/contractor substitution accompanying Band 2/3 restructuring
        for add_c in p.get("add_substitution_contractors", []):
            cid = add_c.get("cohort_id")
            if cid and cid in t.workforce_cohorts:
                t.workforce_cohorts[cid]["headcount"] += int(add_c.get("add_headcount", 0))

        imp_t, bump_t, sites_t, _ = _resolve_reduction_plan(
            t, p, is_micro=False, blocked_cls=blocked_cls
        )
        _execute_reduction_postings(
            t,
            e,
            p,
            kind_label="A13_PROGRAM_RESTRUCTURING",
            mode_label=p.get("mode", "PROGRAM_RIF"),
            impacts=imp_t,
            bumping_records=bump_t,
            site_totals=sites_t,
            assumption_of_risk=aor,
        )

    matter = {
        "class": "WORKFORCE_RESTRUCTURING",
        "band": band,
        "route": p.get("route", ["CHC", "FI"]),
        "commitment": str(total_sev),
        "summary": p.get("summary", f"Program restructuring {e.event_id}"),
        "assumption_of_risk": aor,
    }
    govern_fn(st, e, snapshots, matter, apply)


def handle_shock_client_contract_loss(st: Any, e: Event, blocked_cls: Any) -> None:
    """SHOCK_CLIENT_CONTRACT_LOSS: demand drop & bench spike on a named business line."""
    p = e.payload
    lid = p["line_id"]
    if lid not in st.lines:
        raise blocked_cls(f"unknown line {lid}")
    rev_factor = p.get("revenue_factor", "0.75")
    from_m = p["from"]
    to_m = p["to"]
    st.lines[lid]["multipliers"].append(
        {
            "from": from_m,
            "to": to_m,
            "factor": rev_factor,
            "event_id": e.event_id,
        }
    )
    cur = from_m
    while cur <= to_m:
        st.workforce_state["line_demand_shocks"].setdefault(lid, {})[cur] = rev_factor
        cur = L.next_month(cur, 1)

    vis = normalize_circle_visibility(
        p.get("circle_visibility"),
        board_exec=e.effective_at,
        deal_prep_nda=e.effective_at,
        line_mgmt=e.effective_at,
        all_staff=e.effective_at + timedelta(days=14),
        public=None,
    )
    if not st.projection:
        st.events.append(
            {
                "event_id": e.event_id,
                "date": e.effective_at,
                "recorded_at": e.recorded_at or e.effective_at,
                "kind": e.kind,
                "text": f"Client contract loss on {lid}: revenue x{rev_factor} ({from_m}..{to_m})",
                "source": "Injected shock",
                "fact_state": e.fact_state,
                "circle_visibility": vis,
            }
        )


def handle_shock_attrition_freeze(st: Any, e: Event) -> None:
    """SHOCK_ATTRITION_FREEZE: external labor market shifts to FROZEN, stalling silent attrition."""
    p = e.payload
    from_m = p.get("from", L.month_key(e.effective_at))
    to_m = p.get("to", L.next_month(from_m, 12))
    idx = p.get("outside_absorption_index", "FROZEN")
    st.workforce_state["labor_freeze_overrides"].append(
        {
            "event_id": e.event_id,
            "from": from_m,
            "to": to_m,
            "outside_absorption_index": idx,
            "functions": p.get("functions"),
            "peer_layoff_wave_active": bool(p.get("peer_layoff_wave_active", True)),
        }
    )
    vis = normalize_circle_visibility(
        p.get("circle_visibility"),
        board_exec=e.effective_at,
        deal_prep_nda=e.effective_at,
        line_mgmt=e.effective_at,
        all_staff=e.effective_at,
        public=e.effective_at,
    )
    if not st.projection:
        st.events.append(
            {
                "event_id": e.event_id,
                "date": e.effective_at,
                "recorded_at": e.recorded_at or e.effective_at,
                "kind": e.kind,
                "text": f"External labor market shift to {idx} ({from_m}..{to_m})",
                "source": "Injected shock",
                "fact_state": e.fact_state,
                "circle_visibility": vis,
            }
        )


# --- Close Invariants (v3) ---------------------------------------------------


def check_v3_invariants(st: Any, key: str) -> list[str]:
    failures: list[str] = []
    full = st.ledger.balances(through=key)

    # 1. Severance accrual must tie to scheduled unpaid severance settlements
    pending_sev = sum(
        (ln.debit for x in st.scheduled for ln in x["lines"] if ln.account == "ACCRUED_SEVERANCE"),
        ZERO,
    )
    if -full.get("ACCRUED_SEVERANCE", ZERO) != pending_sev:
        accrued_sev = -full.get("ACCRUED_SEVERANCE", ZERO)
        failures.append(f"SEVERANCE_ORPHAN ledger {accrued_sev} != scheduled {pending_sev}")

    # 2. ESOP repurchase liability must tie to scheduled unpaid put-note installments
    pending_esop = sum(
        (
            ln.debit
            for x in st.scheduled
            for ln in x["lines"]
            if ln.account == "ESOP_REPURCHASE_LIABILITY"
        ),
        ZERO,
    )
    if -full.get("ESOP_REPURCHASE_LIABILITY", ZERO) != pending_esop:
        failures.append(
            f"ESOP_LIABILITY_ROLLFORWARD ledger {-full.get('ESOP_REPURCHASE_LIABILITY', ZERO)} "
            f"!= scheduled {pending_esop}"
        )

    # 3. Continuity Reserve ledger balance must match remaining Continuity Reserve state >= 0
    if st.liquidity_state.get("active"):
        expected_cr = cents(D(st.liquidity_state["continuity_reserve_remaining_usd"]))
        actual_cr = -full.get("CONTINUITY_RESERVE", ZERO)
        if expected_cr < ZERO or actual_cr != expected_cr:
            failures.append(
                f"CONTINUITY_RESERVE_MISMATCH ledger {actual_cr} != state {expected_cr}"
            )

    # 4. Cohort headcounts & ESOP suspense shares non-negative
    for cid, c in st.workforce_cohorts.items():
        if c["headcount"] < 0:
            failures.append(f"COHORT_NEGATIVE_HEADCOUNT {cid}")
    if st.esop_state.get("active"):
        if int(st.esop_state["unallocated_suspense_units"]) < 0:
            failures.append("ESOP_SUSPENSE_NEGATIVE")
        if int(st.esop_state["allocated_vested_units"]) < 0:
            failures.append("ESOP_VESTED_NEGATIVE")

    return failures
