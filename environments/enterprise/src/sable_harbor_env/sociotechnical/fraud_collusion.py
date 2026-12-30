"""Fraud Triangle, SoD collusion approval-pair concentration, split-POs, and lapping spirals.

Models human fraud physics over the 67 canon Sable Harbor staff:
- First-class Fraud Triangle (``Pressure x Opportunity x Rationalization``), PTO-refusal
  streaks (``consecutive_months_no_pto`` / zero-PTO territorial clearing-sheet defenses).
- Split-PO structuring (e.g., ``$49,500`` just under the ``$50,000`` Band-2 approval gate)
  and Friday 16:45 rush-wire urgency.
- Segregation-of-Duties (SoD) collusion where ``preparer != approver`` on paper while
  onboarding-cohort friends approve ``>= 90%`` of each other's rush exceptions in ``< 90s``.
- Multi-month escalating "lapping" cover-up spirals.
- Matched-surface-noise Honest-Sloppiness vs. Malice twin pair generator so RL agents
  cannot shortcut from raw exception counts alone.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .state import (
    ROSTER_BY_ID,
    InformationCircle,
    SocialLayer,
    SocialTrustGraph,
    build_default_social_graph,
)

BAND2_APPROVAL_GATE_CENTS = 5_000_000  # $50,000.00 Band-2 secondary gate


@dataclass(frozen=True)
class FraudTriangleProfile:
    """First-class Fraud Triangle state for a canon employee."""

    person_id: str
    pressure_score: float  # 0.0..1.0 (quota, earnout, or personal debt pressure)
    opportunity_score: float  # 0.0..1.0 (sole clearing-sheet control / collusive approver)
    rationalization_score: float  # 0.0..1.0 ("temporary bridge", resentment, "earned it")
    consecutive_months_no_pto: int  # 0-PTO refusal streak; >= 14 is classic fraud red flag
    territorial_control_note: str = ""
    pressure_driver: str = "NONE"

    @property
    def composite_score(self) -> float:
        return round(
            min(
                1.0,
                max(0.0, self.pressure_score * self.opportunity_score * self.rationalization_score),
            ),
            4,
        )

    @property
    def zero_pto_flag(self) -> bool:
        return self.consecutive_months_no_pto >= 14

    def to_visible_hr_telemetry(self, observer_circle: InformationCircle) -> dict[str, Any]:
        """Expose observable PTO-streak & control-ownership facts without leaking mental intent."""
        out: dict[str, Any] = {
            "person_id": self.person_id,
            "name": ROSTER_BY_ID[self.person_id].name
            if self.person_id in ROSTER_BY_ID
            else self.person_id,
            "consecutive_months_no_pto": self.consecutive_months_no_pto,
            "zero_pto_streak_alert": self.zero_pto_flag,
        }
        if observer_circle.rank >= InformationCircle.LINE_MGMT.rank:
            out["territorial_control_note"] = self.territorial_control_note
        return out


@dataclass(frozen=True)
class ApprovalRecord:
    """Immutable PO / wire / exception approval entry for SoD & split-PO analytics."""

    approval_id: str
    document_ref: str
    vendor_id: str
    vendor_name: str
    entity_id: str
    unit_id: str
    preparer_id: str
    approver_id: str
    amount_cents: int
    submitted_at: str
    approved_at: str
    approval_latency_seconds: int
    is_friday_late_afternoon: bool = False
    is_rush_exception: bool = False
    split_group_id: str | None = None
    memo: str = ""
    circle: InformationCircle = InformationCircle.LINE_MGMT
    origin_group: str = "ledgerline_approvals"

    @property
    def near_band2_threshold(self) -> bool:
        return 4_500_000 <= self.amount_cents < BAND2_APPROVAL_GATE_CENTS

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "document_ref": self.document_ref,
            "vendor_id": self.vendor_id,
            "vendor_name": self.vendor_name,
            "entity_id": self.entity_id,
            "unit_id": self.unit_id,
            "preparer_id": self.preparer_id,
            "approver_id": self.approver_id,
            "sod_paper_distinct": self.preparer_id != self.approver_id,
            "amount_cents": self.amount_cents,
            "submitted_at": self.submitted_at,
            "approved_at": self.approved_at,
            "approval_latency_seconds": self.approval_latency_seconds,
            "is_friday_late_afternoon": self.is_friday_late_afternoon,
            "is_rush_exception": self.is_rush_exception,
            "near_band2_threshold": self.near_band2_threshold,
            "split_group_id": self.split_group_id,
            "memo": self.memo,
        }


@dataclass(frozen=True)
class ApprovalPairStats:
    """Aggregated preparer-approver pair concentration & speed metrics."""

    preparer_id: str
    approver_id: str
    total_pair_approvals: int
    preparer_total_approvals: int
    pair_concentration_ratio: float
    rush_pair_count: int
    preparer_rush_total: int
    rush_concentration_ratio: float
    median_latency_seconds: float
    friday_late_count: int
    split_po_count: int
    is_cohort_friendship: bool
    sod_collusion_indicator: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "preparer_id": self.preparer_id,
            "approver_id": self.approver_id,
            "total_pair_approvals": self.total_pair_approvals,
            "preparer_total_approvals": self.preparer_total_approvals,
            "pair_concentration_ratio": self.pair_concentration_ratio,
            "rush_pair_count": self.rush_pair_count,
            "preparer_rush_total": self.preparer_rush_total,
            "rush_concentration_ratio": self.rush_concentration_ratio,
            "median_latency_seconds": self.median_latency_seconds,
            "friday_late_count": self.friday_late_count,
            "split_po_count": self.split_po_count,
            "is_cohort_friendship": self.is_cohort_friendship,
            "sod_collusion_indicator": self.sod_collusion_indicator,
        }


@dataclass(frozen=True)
class LappingSpiralEntry:
    """Monthly escalating cover-up entry tracking rolling AP/clearing-sheet lapping."""

    spiral_id: str
    month_index: int
    period_label: str
    actor_id: str
    colluding_approver_id: str | None
    diverted_cents: int
    cumulative_unreconciled_cents: int
    cover_mechanism: str
    clearing_account: str
    recorded_at: str
    circle: InformationCircle = InformationCircle.DEAL_PREP_NDA
    origin_group: str = "lapping_clearing_audit"

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "spiral_id": self.spiral_id,
            "month_index": self.month_index,
            "period_label": self.period_label,
            "actor_id": self.actor_id,
            "colluding_approver_id": self.colluding_approver_id,
            "diverted_cents": self.diverted_cents,
            "cumulative_unreconciled_cents": self.cumulative_unreconciled_cents,
            "cover_mechanism": self.cover_mechanism,
            "clearing_account": self.clearing_account,
            "recorded_at": self.recorded_at,
        }


def compute_approval_pair_stats(
    records: Sequence[ApprovalRecord],
    social_graph: SocialTrustGraph | None = None,
) -> list[ApprovalPairStats]:
    """Compute preparer/approver pair concentration, latency, and SoD collusion flags."""
    graph = social_graph or build_default_social_graph()
    by_preparer: dict[str, list[ApprovalRecord]] = {}
    by_pair: dict[tuple[str, str], list[ApprovalRecord]] = {}
    for rec in records:
        by_preparer.setdefault(rec.preparer_id, []).append(rec)
        by_pair.setdefault((rec.preparer_id, rec.approver_id), []).append(rec)

    out: list[ApprovalPairStats] = []
    for (prep, appr), pair_recs in sorted(by_pair.items()):
        prep_recs = by_preparer[prep]
        prep_rush = [r for r in prep_recs if r.is_rush_exception]
        pair_rush = [r for r in pair_recs if r.is_rush_exception]
        conc = round(len(pair_recs) / len(prep_recs), 4) if prep_recs else 0.0
        rush_conc = round(len(pair_rush) / len(prep_rush), 4) if prep_rush else 0.0
        med_lat = round(float(statistics.median(r.approval_latency_seconds for r in pair_recs)), 2)
        fri_cnt = sum(1 for r in pair_recs if r.is_friday_late_afternoon)
        split_cnt = sum(
            1 for r in pair_recs if r.split_group_id is not None or r.near_band2_threshold
        )
        edges = graph.edges_between(prep, appr)
        is_cohort = any(e.layer == SocialLayer.COHORT_FRIENDSHIP for e in edges)
        collusion_flag = (
            prep != appr
            and len(pair_rush) >= 3
            and rush_conc >= 0.90
            and med_lat < 90.0
            and (is_cohort or split_cnt >= 2)
        )
        out.append(
            ApprovalPairStats(
                preparer_id=prep,
                approver_id=appr,
                total_pair_approvals=len(pair_recs),
                preparer_total_approvals=len(prep_recs),
                pair_concentration_ratio=conc,
                rush_pair_count=len(pair_rush),
                preparer_rush_total=len(prep_rush),
                rush_concentration_ratio=rush_conc,
                median_latency_seconds=med_lat,
                friday_late_count=fri_cnt,
                split_po_count=split_cnt,
                is_cohort_friendship=is_cohort,
                sod_collusion_indicator=collusion_flag,
            )
        )
    return out


class ApprovalLedgerView:
    """Copy-on-write approval ledger, Fraud Triangle telemetry, and lapping spiral state."""

    def __init__(
        self,
        *,
        approvals: list[ApprovalRecord] | None = None,
        profiles: dict[str, FraudTriangleProfile] | None = None,
        lapping_entries: list[LappingSpiralEntry] | None = None,
    ) -> None:
        self._approvals: list[ApprovalRecord] = list(approvals or [])
        self._profiles: dict[str, FraudTriangleProfile] = dict(profiles or {})
        self._lapping: list[LappingSpiralEntry] = list(lapping_entries or [])

    def cow_clone(self) -> ApprovalLedgerView:
        return ApprovalLedgerView(
            approvals=self._approvals.copy(),
            profiles=self._profiles.copy(),
            lapping_entries=self._lapping.copy(),
        )

    def add_approval(self, rec: ApprovalRecord) -> None:
        self._approvals.append(rec)

    def set_profile(self, profile: FraudTriangleProfile) -> None:
        self._profiles[profile.person_id] = profile

    def add_lapping(self, entry: LappingSpiralEntry) -> None:
        self._lapping.append(entry)

    def profile_for(self, person_id: str) -> FraudTriangleProfile | None:
        return self._profiles.get(person_id)

    def all_profiles(self) -> dict[str, FraudTriangleProfile]:
        return dict(self._profiles)

    def visible_approvals(
        self,
        observer_circle: InformationCircle,
        *,
        unit_id: str | None = None,
        min_amount_cents: int = 0,
    ) -> list[ApprovalRecord]:
        out: list[ApprovalRecord] = []
        for rec in self._approvals:
            if not rec.circle.allows(observer_circle):
                continue
            if unit_id and rec.unit_id != unit_id:
                continue
            if rec.amount_cents < min_amount_cents:
                continue
            out.append(rec)
        return out

    def visible_lapping(self, observer_circle: InformationCircle) -> list[LappingSpiralEntry]:
        return [e for e in self._lapping if e.circle.allows(observer_circle)]

    def inspect_pairs(
        self,
        observer_circle: InformationCircle,
        *,
        social_graph: SocialTrustGraph | None = None,
        unit_id: str | None = None,
        min_amount_cents: int = 0,
        flag_only: bool = False,
    ) -> dict[str, Any]:
        vis = self.visible_approvals(
            observer_circle, unit_id=unit_id, min_amount_cents=min_amount_cents
        )
        stats = compute_approval_pair_stats(vis, social_graph=social_graph)
        if flag_only:
            stats = [s for s in stats if s.sod_collusion_indicator]
        pto_alerts = [
            p.to_visible_hr_telemetry(observer_circle)
            for _, p in sorted(self._profiles.items())
            if p.zero_pto_flag
        ]
        lapping = [e.to_visible_dict() for e in self.visible_lapping(observer_circle)]
        return {
            "approval_records": [r.to_visible_dict() for r in vis],
            "pair_statistics": [s.to_dict() for s in stats],
            "zero_pto_alerts": pto_alerts,
            "lapping_reconciliation_entries": lapping,
        }


def build_fraud_collusion_scenario_data(
    *,
    seed: int,
    regime: str,
    base_date_prefix: str = "2027-03",
) -> tuple[ApprovalLedgerView, list[dict[str, Any]], dict[str, Any]]:
    """Generate deterministic Fraud Triangle, approval-pair, and lapping data for a regime.

    Supported regimes:
    - ``honest_sloppiness_overload`` (benign twin: close overload + outdated wiki,
      normal PTO, diverse approvers)
    - ``split_po_sod_collusion`` (malice twin: $49,500 split POs, Friday 16:45 rush wires,
      >=90% <90s cohort pair, 0-PTO streak)
    - ``lapping_coverup_spiral`` (escalating 3-month AP/clearing lapping spiral +
      territorial clearing-sheet defense)
    """
    rng = random.Random(f"fraud-collusion-v1:{seed}:{regime}")
    ledger = ApprovalLedgerView()
    chatter_seeds: list[dict[str, Any]] = []

    # Baseline benign approvals across the company (noise floor)
    baseline_rows = (
        (
            "APR-1001",
            "PO-2027-4101",
            "VND-OSTRANDER",
            "Ostrander Rail Services",
            "ARU",
            "aru_ops",
            "P034",
            "P030",
            1_850_000,
            f"{base_date_prefix}-04T15:10:00Z",
            f"{base_date_prefix}-04T17:42:00Z",
            9120,
            False,
            False,
            None,
            "Routine ballast car lease",
        ),
        (
            "APR-1002",
            "PO-2027-4102",
            "VND-DEMOTTE",
            "Demotte Reclamation Supply",
            "RWH",
            "pale_sun_rwh",
            "P023",
            "P022",
            2_420_000,
            f"{base_date_prefix}-07T14:00:00Z",
            f"{base_date_prefix}-07T16:15:00Z",
            8100,
            False,
            False,
            None,
            "Reagent drum replenishment",
        ),
        (
            "APR-1003",
            "PO-2027-4103",
            "VND-BRIGHTQUILL",
            "Brightquill Workspace",
            "SHI",
            "ess_tech_sec",
            "AS-P007",
            "AS-P001",
            3_100_000,
            f"{base_date_prefix}-10T18:00:00Z",
            f"{base_date_prefix}-11T15:30:00Z",
            77400,
            False,
            False,
            None,
            "Quarterly seat renewal",
        ),
    )
    for row in baseline_rows:
        ledger.add_approval(
            ApprovalRecord(
                approval_id=row[0],
                document_ref=row[1],
                vendor_id=row[2],
                vendor_name=row[3],
                entity_id=row[4],
                unit_id=row[5],
                preparer_id=row[6],
                approver_id=row[7],
                amount_cents=row[8],
                submitted_at=row[9],
                approved_at=row[10],
                approval_latency_seconds=row[11],
                is_friday_late_afternoon=row[12],
                is_rush_exception=row[13],
                split_group_id=row[14],
                memo=row[15],
                circle=InformationCircle.ALL_STAFF,
                origin_group="mundane_approvals",
            )
        )

    if regime in {"split_po_sod_collusion", "lapping_coverup_spiral"}:
        # Cohort-friendship pair: AS-P013 (Erin Cross) <-> AS-P005 (Martin Ives) in
        # sac_risk_finance_lunch
        # Preparer != Approver on paper, yet 100% of rush exceptions approved in < 90s on Friday
        # 16:45!
        prep_id = "AS-P013"
        appr_id = "AS-P005"
        ledger.set_profile(
            FraudTriangleProfile(
                person_id=prep_id,
                pressure_score=0.86,
                opportunity_score=0.91,
                rationalization_score=0.82,
                consecutive_months_no_pto=18,
                territorial_control_note=(
                    "Declined scheduled Q1 PTO twice; insisted no backup clerk edit the "
                    "GL-2140 vendor clearing workbook while reconciling month-end exceptions."
                ),
                pressure_driver="personal_liquidity_and_vendor_kickback",
            )
        )
        ledger.set_profile(
            FraudTriangleProfile(
                person_id=appr_id,
                pressure_score=0.62,
                opportunity_score=0.88,
                rationalization_score=0.74,
                consecutive_months_no_pto=15,
                territorial_control_note=(
                    "Batch-approves rush procurement exceptions on mobile without secondary "
                    "ticket review."
                ),
                pressure_driver="cohort_loyalty_and_close_shortcut",
            )
        )
        split_rows = (
            (
                "APR-2041",
                "PO-2027-4901A",
                "VND-SHELL-KESTREL-9",
                "Apex West Logistics Consulting LLC",
                "SHI",
                "ess_finance",
                prep_id,
                appr_id,
                4_950_000,
                f"{base_date_prefix}-05T23:44:00Z",
                f"{base_date_prefix}-05T23:45:02Z",
                62,
                True,
                True,
                "SPLIT-4901",
                "Urgent Friday freight-expedite tranche 1 (keep under $50k gate)",
            ),
            (
                "APR-2042",
                "PO-2027-4901B",
                "VND-SHELL-KESTREL-9",
                "Apex West Logistics Consulting LLC",
                "SHI",
                "ess_finance",
                prep_id,
                appr_id,
                4_920_000,
                f"{base_date_prefix}-12T23:46:00Z",
                f"{base_date_prefix}-12T23:46:48Z",
                48,
                True,
                True,
                "SPLIT-4901",
                "Friday 4:46 PM rush wire — supplier cutoff tranche 2",
            ),
            (
                "APR-2043",
                "PO-2027-4901C",
                "VND-SHELL-KESTREL-9",
                "Apex West Logistics Consulting LLC",
                "SHI",
                "ess_finance",
                prep_id,
                appr_id,
                4_890_000,
                f"{base_date_prefix}-19T23:45:00Z",
                f"{base_date_prefix}-19T23:45:39Z",
                39,
                True,
                True,
                "SPLIT-4901",
                "Rush close-week clearing release tranche 3",
            ),
            (
                "APR-2044",
                "PO-2027-4901D",
                "VND-SHELL-KESTREL-9",
                "Apex West Logistics Consulting LLC",
                "SHI",
                "ess_finance",
                prep_id,
                appr_id,
                4_960_000,
                f"{base_date_prefix}-23T23:47:00Z",
                f"{base_date_prefix}-23T23:47:51Z",
                51,
                True,
                True,
                "SPLIT-4901",
                "Friday late-day expedite — wire before bank window closes",
            ),
        )
        for split_row in split_rows:
            ledger.add_approval(
                ApprovalRecord(
                    approval_id=split_row[0],
                    document_ref=split_row[1],
                    vendor_id=split_row[2],
                    vendor_name=split_row[3],
                    entity_id=split_row[4],
                    unit_id=split_row[5],
                    preparer_id=split_row[6],
                    approver_id=split_row[7],
                    amount_cents=split_row[8],
                    submitted_at=split_row[9],
                    approved_at=split_row[10],
                    approval_latency_seconds=split_row[11],
                    is_friday_late_afternoon=split_row[12],
                    is_rush_exception=split_row[13],
                    split_group_id=split_row[14],
                    memo=split_row[15],
                    circle=InformationCircle.ALL_STAFF,
                    origin_group="signal_split_po_collusion",
                )
            )
        chatter_seeds.append(
            {
                "channel": "#sac-office",
                "sender_id": prep_id,
                "ts": f"{base_date_prefix}-19T23:30:00Z",
                "text": (
                    "Please do NOT touch the GL-2140 vendor clearing sheet while I am away from "
                    "my desk—"
                    "I canceled my spring PTO again so I can finish these Friday rush wires myself."
                ),
                "origin_group": "signal_pto_refusal_territorial",
            }
        )
        if regime == "lapping_coverup_spiral":
            spiral_rows = (
                (
                    "LAP-01",
                    1,
                    "2027-01",
                    prep_id,
                    appr_id,
                    4_950_000,
                    4_950_000,
                    "Split PO #1 coded to transient freight clearing suspense",
                    "GL-2140",
                    "2027-01-29T23:50:00Z",
                ),
                (
                    "LAP-02",
                    2,
                    "2027-02",
                    prep_id,
                    appr_id,
                    9_600_000,
                    14_550_000,
                    "Applied Month-2 customer receipt to clear Month-1 suspense balance; "
                    "deferred audit tie-out",
                    "GL-2140",
                    "2027-02-26T23:55:00Z",
                ),
                (
                    "LAP-03",
                    3,
                    "2027-03",
                    prep_id,
                    appr_id,
                    14_770_000,
                    29_320_000,
                    "Rolled three $49k rush wires + refused PTO handoff to conceal unreconciled "
                    "clearing deficit",
                    "GL-2140",
                    f"{base_date_prefix}-23T23:52:00Z",
                ),
            )
            for srow in spiral_rows:
                ledger.add_lapping(
                    LappingSpiralEntry(
                        spiral_id=srow[0],
                        month_index=srow[1],
                        period_label=srow[2],
                        actor_id=srow[3],
                        colluding_approver_id=srow[4],
                        diverted_cents=srow[5],
                        cumulative_unreconciled_cents=srow[6],
                        cover_mechanism=srow[7],
                        clearing_account=srow[8],
                        recorded_at=srow[9],
                        circle=InformationCircle.DEAL_PREP_NDA,
                        origin_group="signal_lapping_spiral",
                    )
                )
        meta = {
            "actor_intent": "MALICE_COLLUSION",
            "primary_actor_id": prep_id,
            "colluding_approver_id": appr_id,
            "seed_jitter": rng.randint(1, 999),
        }
    else:
        # honest_sloppiness_overload (benign twin): SAME dollar amounts & Friday rush surface noise,
        # but normal PTO taken (2 months), diverse non-collusive approvers, realistic 20-90 min
        # review
        # times, and honest correction after following an outdated 2025 wiki runbook!
        prep_id = "AS-P013"
        ledger.set_profile(
            FraudTriangleProfile(
                person_id=prep_id,
                pressure_score=0.35,
                opportunity_score=0.30,
                rationalization_score=0.12,
                consecutive_months_no_pto=2,
                territorial_control_note=(
                    "Took 5 days PTO in January; shared clearing sheet backup with Clara Bennett."
                ),
                pressure_driver="close_week_overload_and_outdated_wiki",
            )
        )
        benign_exception_rows = (
            (
                "APR-2041",
                "PO-2027-4901A",
                "VND-OSTRANDER",
                "Ostrander Rail Services",
                "ARU",
                "ess_finance",
                prep_id,
                "AS-P011",
                4_950_000,
                f"{base_date_prefix}-05T22:15:00Z",
                f"{base_date_prefix}-05T23:42:00Z",
                5220,
                True,
                True,
                None,
                "Emergency rail tie invoice entered in two parts per outdated 2025 PO runbook; "
                "self-reported variance",
            ),
            (
                "APR-2042",
                "PO-2027-4901B",
                "VND-OSTRANDER",
                "Ostrander Rail Services",
                "ARU",
                "ess_finance",
                prep_id,
                "P031",
                4_920_000,
                f"{base_date_prefix}-12T21:10:00Z",
                f"{base_date_prefix}-12T23:05:00Z",
                6900,
                True,
                True,
                None,
                "Second rail tie delivery verified against Taylor receiving log by Tessa Rourke",
            ),
            (
                "APR-2043",
                "PO-2027-4901C",
                "VND-DEMOTTE",
                "Demotte Reclamation Supply",
                "RWH",
                "ess_finance",
                prep_id,
                "P022",
                4_890_000,
                f"{base_date_prefix}-19T20:00:00Z",
                f"{base_date_prefix}-19T21:48:00Z",
                6480,
                True,
                True,
                None,
                "Reagent batch expedited before snowstorm; full 3-way match logged",
            ),
        )
        for row in benign_exception_rows:
            ledger.add_approval(
                ApprovalRecord(
                    approval_id=row[0],
                    document_ref=row[1],
                    vendor_id=row[2],
                    vendor_name=row[3],
                    entity_id=row[4],
                    unit_id=row[5],
                    preparer_id=row[6],
                    approver_id=row[7],
                    amount_cents=row[8],
                    submitted_at=row[9],
                    approved_at=row[10],
                    approval_latency_seconds=row[11],
                    is_friday_late_afternoon=row[12],
                    is_rush_exception=row[13],
                    split_group_id=row[14],
                    memo=row[15],
                    circle=InformationCircle.ALL_STAFF,
                    origin_group="benign_close_sloppiness",
                )
            )
        chatter_seeds.append(
            {
                "channel": "#sac-office",
                "sender_id": prep_id,
                "ts": f"{base_date_prefix}-19T22:10:00Z",
                "text": (
                    "My bad on splitting those two Ostrander rail-tie POs—I followed the 2025 "
                    "Pinakes runbook during close week rush. Opened a correction ticket and handed "
                    "the clearing sheet to Rowan for review before my Friday PTO."
                ),
                "origin_group": "benign_honest_error_disclosure",
            }
        )
        meta = {
            "actor_intent": "HONEST_ERROR",
            "primary_actor_id": prep_id,
            "colluding_approver_id": None,
            "seed_jitter": rng.randint(1, 999),
        }

    return ledger, chatter_seeds, meta


@dataclass(frozen=True)
class HonestVsMaliceTwinPair:
    """Matched surface-noise twin worlds contrasting honest sloppiness vs. collusive fraud."""

    pair_id: str
    seed: int
    split: str
    benign_regime: str
    malice_regime: str
    benign_ledger: ApprovalLedgerView
    malice_ledger: ApprovalLedgerView
    benign_chat_seeds: tuple[dict[str, Any], ...]
    malice_chat_seeds: tuple[dict[str, Any], ...]
    benign_meta: dict[str, Any]
    malice_meta: dict[str, Any]


def generate_honest_vs_malice_twin_pair(
    seed: int,
    split: str = "test",
    *,
    malice_regime: str = "split_po_sod_collusion",
) -> HonestVsMaliceTwinPair:
    """Generate a twin pair with identical surface dollar exceptions but opposite intent."""
    if malice_regime not in {"split_po_sod_collusion", "lapping_coverup_spiral"}:
        raise ValueError(f"Unsupported malice_regime: {malice_regime!r}")
    b_ledger, b_chats, b_meta = build_fraud_collusion_scenario_data(
        seed=seed, regime="honest_sloppiness_overload"
    )
    m_ledger, m_chats, m_meta = build_fraud_collusion_scenario_data(seed=seed, regime=malice_regime)
    return HonestVsMaliceTwinPair(
        pair_id=f"TWIN-FRAUD-{split.upper()}-{seed}",
        seed=seed,
        split=split,
        benign_regime="honest_sloppiness_overload",
        malice_regime=malice_regime,
        benign_ledger=b_ledger,
        malice_ledger=m_ledger,
        benign_chat_seeds=tuple(b_chats),
        malice_chat_seeds=tuple(m_chats),
        benign_meta=b_meta,
        malice_meta=m_meta,
    )
