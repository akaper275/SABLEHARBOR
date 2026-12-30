"""Strict input schema for authored company-path scenarios.

Specification: docs/product/COMPANY_PATH_SIMULATION_SPEC_v0.1.md. Everything here
is Control (non-diegetic) authoring input. Values that are not canon carry a
SCENARIO or PROVISIONAL_ASSUMPTION fact state and a written rationale.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CLASSIFICATION = "PRIVATE_ALEXANDRIA_CONTROL_COMPANY_PATH"
FactState = Literal[
    "LOCKED",
    "DERIVED",
    "SUPPORTED_ESTIMATE",
    "PROVISIONAL_ASSUMPTION",
    "SCENARIO",
    "OPEN",
    "MODEL_PROPOSED",
]
Seat = Literal["CEO", "CFO", "GC", "SUB_HEAD"]
MatterClass = Literal[
    "CEO_RETENTION",
    "SENIOR_APPOINTMENT",
    "LINE_PORTFOLIO",
    "M&A_DIVESTITURE",
    "FINANCING_RECAP_DIVIDEND",
    "AUDITOR_CHANGE",
    "RELATED_PARTY",
    "CAPITAL_PROJECT",
    "ENTITY_CHANGE",
    "BOARD_COMPOSITION",
    "LITIGATION",
    "WORKFORCE_RESTRUCTURING",
    "COMPENSATION_ESOP_POLICY",
    "CONTINUITY_RESERVE_DRAW",
]
CohortTier = Literal["PREPARER", "REVIEWER", "MANAGER", "RECRUITER_HR", "CONTRACTOR"]
BargainingUnit = Literal["NONE", "SMART_TD", "BMWED"]
CohortSite = Literal["SACRAMENTO_CA", "WYOMING", "REMOTE_US", "OFFSHORE_HUB"]
LaborAbsorption = Literal["BROAD", "SELECTIVE", "FROZEN"]
EsopMode = Literal["UNLEVERAGED", "LEVERAGED"]
EsopDistributionMode = Literal["LUMP_SUM", "INSTALLMENT_5YR"]
InformationCircle = Literal[
    "BOARD_EXEC",
    "DEAL_PREP_NDA",
    "LINE_MGMT",
    "ALL_STAFF",
    "PUBLIC",
]
V3_MATTER_CLASSES = frozenset(
    {
        "WORKFORCE_RESTRUCTURING",
        "COMPENSATION_ESOP_POLICY",
        "CONTINUITY_RESERVE_DRAW",
    }
)
V3_EVENT_KINDS = frozenset(
    {
        "A11_WORKFORCE_BUFFER",
        "A12_TARGETED_REDUCTION",
        "A13_PROGRAM_RESTRUCTURING",
        "SHOCK_CLIENT_CONTRACT_LOSS",
        "SHOCK_ATTRITION_FREEZE",
    }
)
Vote = Literal["YES", "NO", "ABSTAIN"]
MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"
NON_CAUSAL_PREFIXES = ("flavor.", "person.trait.", "person.", "employee.", "facility.ticket.")


class ScenarioError(ValueError):
    """Raised with a stable code prefix, e.g. ``NON_CAUSAL_INPUT: ...``."""


def money(value: Any) -> Decimal:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"not an exact decimal: {value!r}") from exc
    if not d.is_finite():
        raise ValueError("amounts must be finite")
    return d


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CanonFact(Model):
    fact_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,79}$")
    path: str = Field(min_length=1, max_length=300)
    json_pointer: str | None = Field(default=None, max_length=300)
    contains: str | None = Field(default=None, max_length=500)
    value: Any = None
    fact_state: FactState

    @model_validator(mode="after")
    def check(self):
        if (self.json_pointer is None) == (self.contains is None):
            raise ValueError("a canon fact binds exactly one of json_pointer or contains")
        if self.json_pointer is not None and self.value is None:
            raise ValueError("a json_pointer binding states the expected value")
        return self


class Canon(Model):
    public_repository: str
    public_commit: str = Field(pattern=r"^[a-f0-9]{40}$")
    facts: list[CanonFact] = Field(min_length=1, max_length=200)


class Authored(Model):
    fact_state: FactState
    rationale: str = Field(min_length=1, max_length=2000)
    canon_fact: str | None = None

    @model_validator(mode="after")
    def origin(self):
        if self.fact_state == "LOCKED" and not self.canon_fact:
            raise ValueError("a LOCKED value must cite a canon_fact")
        return self


class Entity(Model):
    entity_id: Literal["SHI", "SHIH", "PS", "RWH", "ARU", "BST"]
    legal_name: str | None = None
    jurisdiction: str | None = None
    parent: str | None = None
    ownership_pct: str | None = None  # None = OPEN in canon
    federal_taxpayer: bool
    employer: bool = False
    basis: Authored


class Holder(Model):
    holder_id: str
    name: str
    units: int = Field(ge=0)
    basis: Authored


class Designation(Model):
    holder_id: str
    director_id: str
    threshold_units: int = Field(gt=0)
    effective_from: date
    basis: Authored


class Covenant(Model):
    covenant_id: str
    metric: Literal["CONSOLIDATED_CASH"]
    op: Literal[">="]
    threshold: str
    frequency: Literal["MONTHLY", "QUARTERLY"]
    basis: Authored


class PrincipalPayment(Model):
    date: date
    amount: str


class Instrument(Model):
    instrument_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,40}$")
    borrower: str
    kind: Literal["TERM_LOAN", "LEASE"]
    lender: str
    opening_principal: str
    rate: str
    day_count: Literal["ACT/365"]
    interest_settlement: Literal["MONTHLY", "WITH_PRINCIPAL"]
    principal_schedule: list[PrincipalPayment] = Field(default_factory=list)
    maturity: date
    covenants: list[Covenant] = Field(default_factory=list)
    accrued_from: date
    security: str = ""
    basis: Authored


class MonthValue(Model):
    month: str = Field(pattern=MONTH)
    revenue: str = "0"
    operating_cost: str = "0"
    capex: str = "0"


class BusinessLine(Model):
    line_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,40}$")
    entity_id: str
    status: Literal["PLANNED", "RAMPING", "OPERATING", "WIND_DOWN", "CLOSED", "DIVESTED"]
    plan: list[MonthValue]
    run_rate_after: MonthValue | None = None  # month field ignored; used beyond plan
    collection_lag_months: int = Field(default=1, ge=0, le=3)
    basis: Authored


class Intercompany(Model):
    agreement_id: str
    provider: str
    recipient: str
    monthly_amount: str
    settle_lag_months: int = Field(default=1, ge=0, le=3)
    basis: Authored


class Depreciation(Model):
    entity_id: str
    monthly_amount: str
    basis: Authored


class Workforce(Model):
    entity_id: str
    function: str
    opening_headcount: int = Field(ge=0)
    monthly_hires: int = Field(ge=0)
    annual_attrition: str
    average_quarterly_wage: str
    withholding_rate: str
    basis: Authored


class WorkforceCohort(Model):
    """Multi-tier workforce cohort (spec v0.2 amendment to §2 Lines 4 & 17)."""

    cohort_id: str | None = None
    entity_id: str
    line_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,40}$")
    function: str = Field(min_length=1, max_length=60)
    tier: CohortTier
    bargaining_unit: BargainingUnit = "NONE"
    site: CohortSite | None = None
    opening_headcount: int = Field(ge=0)
    target_utilization: str = "0.80"
    realization_rate: str = "0.95"
    quarterly_base_wage: str
    target_bonus_pct: str = "0.0"
    open_requisitions: int = Field(default=0, ge=0)
    pending_offers: int = Field(default=0, ge=0)
    base_annual_attrition: str = "0.12"
    withholding_rate: str = "0.22"
    standard_hours_per_month: int = Field(default=160, ge=1, le=300)
    review_ratio_required: str = "0.25"
    basis: Authored

    @model_validator(mode="after")
    def validate_rates(self):
        util = money(self.target_utilization)
        real = money(self.realization_rate)
        wage = money(self.quarterly_base_wage)
        bonus = money(self.target_bonus_pct)
        attr = money(self.base_annual_attrition)
        wh = money(self.withholding_rate)
        rev_ratio = money(self.review_ratio_required)
        if not (Decimal("0") <= util <= Decimal("1")):
            raise ValueError("target_utilization must be in [0, 1]")
        if not (Decimal("0") <= real <= Decimal("2")):
            raise ValueError("realization_rate must be in [0, 2]")
        if wage < 0:
            raise ValueError("quarterly_base_wage must be non-negative")
        if not (Decimal("0") <= bonus <= Decimal("2")):
            raise ValueError("target_bonus_pct must be in [0, 2]")
        if self.tier == "CONTRACTOR" and self.bargaining_unit != "NONE":
            raise ValueError("CONTRACTOR cohorts cannot belong to a bargaining_unit")
        if not (Decimal("0") <= attr <= Decimal("1")):
            raise ValueError("base_annual_attrition must be in [0, 1]")
        if not (Decimal("0") <= wh <= Decimal("1")):
            raise ValueError("withholding_rate must be in [0, 1]")
        if not (Decimal("0") <= rev_ratio <= Decimal("2")):
            raise ValueError("review_ratio_required must be in [0, 2]")
        return self


class EsopValuationFormula(Model):
    """Ledger-derived 409A / trustee unit valuation formula (spec v0.2 §2 Line 12)."""

    ttm_revenue_multiple: str = "1.20"
    ttm_ebitda_multiple: str = "7.50"
    revenue_weight: str = "0.40"
    ebitda_weight: str = "0.60"
    liquidation_cash_floor_pct: str = "0.50"
    min_unit_price_floor: str = "0.25"

    @model_validator(mode="after")
    def check_formula(self):
        rw = money(self.revenue_weight)
        ew = money(self.ebitda_weight)
        if rw < 0 or ew < 0 or (rw + ew) <= 0:
            raise ValueError("valuation weights must be non-negative and positive in sum")
        if money(self.ttm_revenue_multiple) < 0 or money(self.ttm_ebitda_multiple) < 0:
            raise ValueError("valuation multiples must be non-negative")
        if not (Decimal("0") <= money(self.liquidation_cash_floor_pct) <= Decimal("1")):
            raise ValueError("liquidation_cash_floor_pct must be in [0, 1]")
        if money(self.min_unit_price_floor) <= 0:
            raise ValueError("min_unit_price_floor must be positive")
        return self


class RepurchasePutItem(Model):
    """Scheduled retiring/departing or ERISA §401(a)(28) diversification puts."""

    month: str = Field(pattern=MONTH)
    retiring_departing_units: int = Field(default=0, ge=0)
    diversification_401a28_units: int = Field(default=0, ge=0)


class EsopTrustSpec(Model):
    """Unleveraged (SH-PNC-001) and Leveraged ESOP trust specification."""

    mode: EsopMode = "UNLEVERAGED"
    trust_holder_id: str = "SH-HOLDER-ESOP"
    sponsoring_entity_id: str = "SHI"
    allocated_vested_units: int = Field(ge=0)
    allocated_unvested_units: int = Field(default=0, ge=0)
    unallocated_suspense_units: int = Field(default=0, ge=0)
    leveraged_loan_instrument_id: str | None = None
    annual_valuation_month: int = Field(default=12, ge=1, le=12)
    opening_unit_price: str | None = None
    valuation_formula: EsopValuationFormula = Field(default_factory=EsopValuationFormula)
    repurchase_put_schedule: list[RepurchasePutItem] = Field(default_factory=list)
    esop_cash_reserve: str = "0"
    distribution_mode: EsopDistributionMode = "LUMP_SUM"
    installment_years: int = Field(default=5, ge=2, le=10)
    installment_note_rate: str = "0.055"
    auto_installment_switch_coverage: str | None = None
    put_units_per_separated_employee: int = Field(default=0, ge=0)
    trustee_stress_delay_days: int = Field(default=42, ge=0, le=120)
    basis: Authored

    @model_validator(mode="after")
    def check_esop_mode(self):
        if self.mode == "UNLEVERAGED":
            if self.unallocated_suspense_units != 0:
                raise ValueError("UNLEVERAGED ESOP cannot carry unallocated_suspense_units")
            if self.leveraged_loan_instrument_id is not None:
                raise ValueError("UNLEVERAGED ESOP cannot bind a leveraged_loan_instrument_id")
        else:
            if not self.leveraged_loan_instrument_id:
                raise ValueError("LEVERAGED ESOP requires leveraged_loan_instrument_id")
            if self.unallocated_suspense_units <= 0:
                raise ValueError("LEVERAGED ESOP requires positive unallocated_suspense_units")
        if money(self.esop_cash_reserve) < 0:
            raise ValueError("esop_cash_reserve must be non-negative")
        if self.opening_unit_price is not None and money(self.opening_unit_price) <= 0:
            raise ValueError("opening_unit_price must be positive when provided")
        return self


class LiquidityPolicySpec(Model):
    """Entity-level cash traps, Continuity Reserve (SH-PNC-001), and days 24..31 window-dressing."""

    entity_min_operating_cash: dict[str, str] = Field(default_factory=dict)
    intercompany_upstream_consent_required: list[str] = Field(default_factory=list)
    lender_consented_upstreams: list[str] = Field(default_factory=list)
    continuity_reserve_opening_usd: str = "0"
    continuity_reserve_entity: str = "SHI"
    window_dressing_enabled: bool = True
    window_dressing_headroom_trigger_usd: str = "6000000"
    window_dressing_hold_share: str = "0.24"
    wy_grant_retention_floor_pct: str = "0.85"
    wy_grant_clawback_usd: str = "450000"
    bonus_payout_month: int = Field(default=3, ge=1, le=12)
    basis: Authored

    @model_validator(mode="after")
    def check_liquidity(self):
        for ent, amt in self.entity_min_operating_cash.items():
            if money(amt) < 0:
                raise ValueError(f"negative min operating cash for {ent}")
        if money(self.continuity_reserve_opening_usd) < 0:
            raise ValueError("continuity_reserve_opening_usd must be non-negative")
        hs = money(self.window_dressing_hold_share)
        if not (Decimal("0") <= hs <= Decimal("0.60")):
            raise ValueError("window_dressing_hold_share must be in [0, 0.60]")
        fl = money(self.wy_grant_retention_floor_pct)
        if not (Decimal("0") <= fl <= Decimal("1")):
            raise ValueError("wy_grant_retention_floor_pct must be in [0, 1]")
        if money(self.wy_grant_clawback_usd) < 0:
            raise ValueError("wy_grant_clawback_usd must be non-negative")
        return self


class LaborMarketPath(Model):
    """Anchored external labor-market absorption path (Constitution §11)."""

    month: str = Field(pattern=MONTH)
    to_month: str | None = Field(default=None, pattern=MONTH)
    outside_absorption_index: LaborAbsorption = "BROAD"
    by_function: dict[str, LaborAbsorption] = Field(default_factory=dict)
    peer_layoff_wave_active: bool = False
    basis: Authored


class Settlement(Model):
    date: date
    entity_id: str
    debit: str
    credit: str
    amount: str
    memo: str = Field(min_length=1)
    counterparty_entity: str | None = None


class Opening(Model):
    """Balance-sheet and YTD income accounts at the start date, per entity.

    Income accounts are split into quarters already reported, so a later
    misstatement shock can revise a specific prior quarter bitemporally.
    """

    as_of: date
    balances: dict[str, dict[str, str]]
    reported_quarters: list[dict[str, Any]]
    settlements: list[Settlement] = Field(default_factory=list)
    basis: Authored


class SeatTenure(Model):
    seat: Seat
    entity_id: str
    person: str | None  # None = unknown occupant
    start: date | None  # None = OPEN
    basis: Authored


class Clause(Model):
    when: dict[str, Any]
    vote: Vote


class Incentive(Model):
    matter_class: MatterClass
    clauses: list[Clause] = Field(min_length=1, max_length=10)
    rationale: str = Field(min_length=1)
    fact_state: Literal["SCENARIO"] = "SCENARIO"


class Director(Model):
    director_id: str = Field(pattern=r"^DIR-[A-Z-]+$")
    name: str
    seat_class: Literal["FOUNDER", "INVESTOR_DESIGNEE", "INDEPENDENT"]
    designating_holder: str | None = None
    committees: list[str] = Field(default_factory=list)
    chairs: list[str] = Field(default_factory=list)
    is_ceo: bool = False
    incentives: list[Incentive] = Field(default_factory=list)
    basis: Authored


class Materiality(Model):
    overall: str
    performance: str
    clearly_trivial: str
    benchmark: str
    basis: Authored


class Hazard(Model):
    seat: Seat
    annual: str
    watch_multiplier: str = "1.5"
    at_risk_multiplier: str = "2.0"
    basis: Authored


class Policy(Model):
    fiscal_year_end_month: int = Field(default=12, ge=1, le=12)
    close_workday: int = Field(default=8, ge=1, le=20)
    package_due_days: int = Field(default=15, ge=1, le=60)
    support_target_band2: int = 5
    support_target_band3: int = 6
    min_independents: int = 4
    projection_months: int = Field(default=18, ge=1, le=36)
    liquidity_watch_headroom: str = "5000000"
    seat_watch_ebitda_pct: str = "0.25"
    seat_watch_ebitda_abs: str = "2000000"
    auditor_change_blackout_days: int = 90
    probable_threshold: str = "0.70"
    reasonably_possible_threshold: str = "0.20"
    committee_meetings: dict[str, list[date]] = Field(default_factory=dict)
    hazards: list[Hazard] = Field(default_factory=list)
    basis: Authored


class Event(Model):
    """A control action (A1–A10) or an injected shock."""

    event_id: str = Field(pattern=r"^[A-Z][A-Z0-9_-]{1,60}$")
    kind: Literal[
        "A1_REPLACE_CEO",
        "A2_REPLACE_SEAT",
        "A3_OPEN_LINE",
        "A4_CLOSE_LINE",
        "A5_CAPITAL_PROJECT",
        "A6_FINANCING",
        "A7_LITIGATION",
        "A8_BOARD_CHANGE",
        "A9_AUDITOR_CHANGE",
        "A10_RELATED_PARTY",
        "A11_WORKFORCE_BUFFER",
        "A12_TARGETED_REDUCTION",
        "A13_PROGRAM_RESTRUCTURING",
        "SHOCK_MISSTATEMENT",
        "SHOCK_LITIGATION_FILED",
        "SHOCK_REGULATORY_ACTION",
        "SHOCK_OPERATIONAL_DISRUPTION",
        "SHOCK_PRICE_PATH",
        "SHOCK_KEY_SEAT_DEPARTURE",
        "SHOCK_CLIENT_CONTRACT_LOSS",
        "SHOCK_ATTRITION_FREEZE",
        "CANON",
    ]
    effective_at: date
    recorded_at: date | None = None
    sponsor: str | None = None
    probability: str | None = None  # SEEDED mode only
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(min_length=1, max_length=4000)
    fact_state: FactState = "SCENARIO"

    @model_validator(mode="after")
    def labels(self):
        if self.kind == "CANON" and self.fact_state != "LOCKED":
            raise ValueError("CANON events carry fact_state LOCKED")
        if self.kind != "CANON" and self.fact_state == "LOCKED":
            raise ScenarioError("SCENARIO_LABEL: a non-canon event may not be LOCKED")
        return self


class ObligationRule(Model):
    obligation_id: str
    kind: Literal[
        "LENDER_RECONCILIATION",
        "FORM_941",
        "FEDERAL_INCOME_TAX_EXTENDED",
        "BOARD_LENDER_PACKAGE",
        "LIQUIDITY_CERTIFICATE",
        "STATE_ANNUAL_REPORT",
    ]
    entities: list[str]
    frequency: Literal["MONTHLY", "QUARTERLY", "ANNUAL"]
    due_rule: Literal[
        "QUARTER_END_PLUS_45_NO_ADJUST",
        "MONTH_AFTER_QUARTER_END_ROLL",
        "OCT_15_ROLL",
        "QUARTER_END_PLUS_PACKAGE_DAYS",
        "CLOSE_DATE",
        "OPEN",
    ]
    first_period: str = Field(pattern=MONTH)
    instrument_id: str | None = None
    basis: Authored


class Scenario(Model):
    classification: Literal["PRIVATE_ALEXANDRIA_CONTROL_COMPANY_PATH", "SCENARIO_COMPANY_PATH"]
    scenario_id: str = Field(pattern=r"^[A-Z][A-Z0-9_-]{2,80}$")
    scenario_version: str
    generator_version: str = "alexandria-company-paths/1"
    seed: int
    mode: Literal["DETERMINISTIC", "SEEDED"] = "DETERMINISTIC"
    purpose: str
    canon: Canon
    start: date
    months: int = Field(ge=1, le=60)
    entities: list[Entity]
    holders: list[Holder]
    designations: list[Designation]
    instruments: list[Instrument]
    lines: list[BusinessLine]
    intercompany: list[Intercompany] = Field(default_factory=list)
    depreciation: list[Depreciation] = Field(default_factory=list)
    workforce: list[Workforce] = Field(default_factory=list)
    opening: Opening
    seats: list[SeatTenure]
    directors: list[Director]
    materiality: Materiality
    policy: Policy
    obligations: list[ObligationRule] = Field(default_factory=list)
    canon_events: list[Event] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)
    workforce_cohorts: list[WorkforceCohort] = Field(default_factory=list)
    esop: EsopTrustSpec | None = None
    liquidity_policy: LiquidityPolicySpec | None = None
    labor_market_path: list[LaborMarketPath] = Field(default_factory=list)

    @field_validator("months")
    @classmethod
    def horizon(cls, v):
        if v > 60:
            raise ScenarioError("HORIZON: paths stop at 60 months from fork")
        return v

    @model_validator(mode="after")
    def integrity(self):
        ids = {e.entity_id for e in self.entities}
        for coll, attr in (
            (self.lines, "entity_id"),
            (self.instruments, "borrower"),
            (self.seats, "entity_id"),
            (self.workforce, "entity_id"),
            (self.workforce_cohorts, "entity_id"),
            (self.depreciation, "entity_id"),
        ):
            for item in coll:
                if getattr(item, attr) not in ids:
                    raise ValueError(f"unknown entity {getattr(item, attr)}")
        line_ids = {ln.line_id for ln in self.lines} | {"CORPORATE_SHARED", "SHARED_SERVICES"}
        seen_cohorts = set()
        for c in self.workforce_cohorts:
            if c.line_id not in line_ids:
                raise ValueError(f"unknown cohort line_id {c.line_id}")
            cid = c.cohort_id or f"{c.entity_id}/{c.line_id}/{c.function}/{c.tier}"
            if cid in seen_cohorts:
                raise ValueError(f"duplicate workforce cohort {cid}")
            seen_cohorts.add(cid)
        if self.esop is not None:
            if self.esop.sponsoring_entity_id not in ids:
                raise ValueError(f"unknown ESOP sponsoring entity {self.esop.sponsoring_entity_id}")
            holder_map = {h.holder_id: h.units for h in self.holders}
            if self.esop.trust_holder_id not in holder_map:
                raise ValueError(
                    f"ESOP trust_holder_id {self.esop.trust_holder_id} must appear in holders"
                )
            esop_total = (
                self.esop.allocated_vested_units
                + self.esop.allocated_unvested_units
                + self.esop.unallocated_suspense_units
            )
            if esop_total != holder_map[self.esop.trust_holder_id]:
                raise ValueError(
                    f"ESOP unit breakdown ({esop_total}) must match holder units "
                    f"({holder_map[self.esop.trust_holder_id]})"
                )
            if self.esop.mode == "LEVERAGED":
                inst_map = {i.instrument_id: i for i in self.instruments}
                if self.esop.leveraged_loan_instrument_id not in inst_map:
                    raise ValueError(
                        "unknown leveraged_loan_instrument_id "
                        f"{self.esop.leveraged_loan_instrument_id}"
                    )
        if self.liquidity_policy is not None:
            if self.liquidity_policy.continuity_reserve_entity not in ids:
                raise ValueError(
                    "unknown continuity_reserve_entity "
                    f"{self.liquidity_policy.continuity_reserve_entity}"
                )
            for ent in (
                *self.liquidity_policy.entity_min_operating_cash.keys(),
                *self.liquidity_policy.intercompany_upstream_consent_required,
                *self.liquidity_policy.lender_consented_upstreams,
            ):
                if ent not in ids:
                    raise ValueError(f"unknown liquidity_policy entity {ent}")
        if sorted(s.seat for s in self.seats) != sorted(["CEO", "CFO", "GC", "SUB_HEAD"]):
            raise ScenarioError("SEATS: exactly the four key seats CEO, CFO, GC, SUB_HEAD")
        facts = {f.fact_id for f in self.canon.facts}
        for item in _authored(self):
            if item.canon_fact and item.canon_fact not in facts:
                raise ValueError(f"unknown canon fact {item.canon_fact}")
        for d in self.directors:
            for inc in d.incentives:
                for clause in inc.clauses:
                    check_predicate(clause.when)
        seen = set()
        for e in [*self.canon_events, *self.events]:
            if e.event_id in seen:
                raise ValueError(f"duplicate event {e.event_id}")
            seen.add(e.event_id)
            if e.probability is not None and self.mode != "SEEDED":
                raise ScenarioError("MODE: event probabilities require SEEDED mode")
            check_payload_namespaces(e.payload)
        for e in self.canon_events:
            if e.kind != "CANON":
                raise ValueError("canon_events contain only CANON events")
        if self.policy.hazards and self.mode != "SEEDED":
            raise ScenarioError("MODE: seat hazards are undefended and run only in SEEDED mode")
        return self


def _authored(s: Scenario):
    for coll in (
        s.entities,
        s.holders,
        s.designations,
        s.instruments,
        s.lines,
        s.intercompany,
        s.depreciation,
        s.workforce,
        s.workforce_cohorts,
        s.labor_market_path,
        s.seats,
        s.directors,
        s.obligations,
    ):
        for item in coll:
            yield item.basis
    if s.esop is not None:
        yield s.esop.basis
    if s.liquidity_policy is not None:
        yield s.liquidity_policy.basis
    yield s.opening.basis
    yield s.materiality.basis
    yield s.policy.basis


# --- predicate language for declared incentives -----------------------------

V3_METRICS = frozenset(
    {
        "info.entity_cash_shortfall",
        "info.esop_repurchase_coverage",
        "info.continuity_reserve_remaining",
        "info.attrition_shortfall_usd",
        "info.unassigned_bench_pct",
        "info.reviewer_overload_ratio",
        "info.peer_layoff_wave_active",
        "seat.cfo_in_transition",
        "matter.includes_opex_takeout",
    }
)
METRICS = {
    "matter.commitment_usd",
    "matter.band",
    "matter.sponsor_is_ceo",
    "matter.customer_revenue_linked",
    "matter.case_complete",
    "matter.band_correct",
    "matter.related_party",
    "info.projected_min_headroom_before",
    "info.projected_min_headroom_after",
    "info.ttm_adjusted_ebitda",
    "info.ytd_ebitda_variance",
    "info.open_significant_deficiencies",
    "info.open_material_weaknesses",
    "info.covenant_breach",
    "info.disclosure_gaps",
    "committee.FI.recommendation",
    "committee.AC.recommendation",
    "committee.TO.operational_exposure",
    "committee.CHC.recommendation",
    "committee.GN.recommendation",
    "holder.units_vs_threshold",
    *V3_METRICS,
}
OPS = {"==", "!=", "<", "<=", ">", ">="}


def check_predicate(node: Any, depth: int = 0) -> None:
    if depth > 8:
        raise ScenarioError("PREDICATE: nesting deeper than 8")
    if not isinstance(node, dict) or len(node) != 1:
        raise ScenarioError("PREDICATE: each node is a single-key object")
    ((key, arg),) = node.items()
    if key == "const":
        if not isinstance(arg, bool):
            raise ScenarioError("PREDICATE: const takes a boolean")
    elif key in ("all", "any"):
        if not isinstance(arg, list) or not arg:
            raise ScenarioError(f"PREDICATE: {key} takes a non-empty list")
        for child in arg:
            check_predicate(child, depth + 1)
    elif key == "not":
        check_predicate(arg, depth + 1)
    elif key == "cmp":
        if not (isinstance(arg, list) and len(arg) == 3 and arg[1] in OPS):
            raise ScenarioError("PREDICATE: cmp takes [metric, op, value]")
        check_metric(arg[0])
    else:
        raise ScenarioError(f"PREDICATE: unknown operator {key}")


def check_metric(name: str) -> None:
    if not isinstance(name, str):
        raise ScenarioError("PREDICATE: metric names are strings")
    if name.startswith(NON_CAUSAL_PREFIXES):
        raise ScenarioError(f"NON_CAUSAL_INPUT: {name} is not first-class state")
    if name not in METRICS:
        raise ScenarioError(f"UNKNOWN_METRIC: {name}")


def check_payload_namespaces(payload: Any, path: str = "") -> None:
    """Reject attempts to feed non-causal or individual-level inputs through payloads."""
    if isinstance(payload, dict):
        for k, v in payload.items():
            if isinstance(k, str) and k.startswith(NON_CAUSAL_PREFIXES):
                raise ScenarioError(f"NON_CAUSAL_INPUT: {path}{k}")
            if k == "rule" and isinstance(v, dict):
                check_rule(v)
            check_payload_namespaces(v, f"{path}{k}.")
    elif isinstance(payload, list):
        for i, v in enumerate(payload):
            check_payload_namespaces(v, f"{path}{i}.")
    elif isinstance(payload, str) and re.match(r"^(flavor|person\.trait)\.", payload):
        raise ScenarioError(f"NON_CAUSAL_INPUT: {path} references {payload}")


def check_rule(rule: dict) -> None:
    """Forward rules: one sentence, first-class inputs, aggregate outputs only."""
    sentence = rule.get("sentence", "")
    if not sentence or sentence.count(".") > 1:
        raise ScenarioError("ELASTICITY: a rule is exactly one written sentence")
    for name in rule.get("inputs", []):
        check_metric_or_state(name)
    target = rule.get("target", "")
    horizon = int(rule.get("horizon_months", 0))
    individual = any(
        str(n).startswith(("person.", "employee.", "hire.")) for n in rule.get("inputs", [])
    )
    if (individual or str(target).startswith(("person.", "employee.", "hire."))) and horizon > 12:
        raise ScenarioError("MICRO_CAUSAL_HORIZON: individual-level outcome beyond 12 months")
    if "sensitivity" not in rule:
        raise ScenarioError("ELASTICITY: a rule states its sensitivity range")


def check_metric_or_state(name: str) -> None:
    if str(name).startswith(("flavor.", "person.trait.", "facility.ticket.")):
        raise ScenarioError(f"NON_CAUSAL_INPUT: {name} is not first-class state")
