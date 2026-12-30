"""Living Third-Party / Counterparty Risk Engine (TPRM, BEC & Supply-Chain Collapse).

Models canon-anchored external vendors, operational hosts, SaaS providers, rail
lessors, and major enterprise customers across seven deterministic trajectories
with bitemporal outside-in telemetry, InformationCircle visibility, and exact
financial/operational impact projections into Sable Harbor's legal entities.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from . import ledger as L
from .ledger import ZERO, cents
from .schema import ScenarioError, money
from .workforce_esop import INFORMATION_CIRCLES, normalize_circle_visibility

TPRM_ENGINE_VERSION = "sable-counterparty-tprm-1"

CounterpartyRole = Literal[
    "VENDOR",
    "EXTERNAL_HOST",
    "SAAS_CRITICAL",
    "RAIL_CARRIER",
    "CUSTOMER",
]
CounterpartyTrajectory = Literal[
    "HEALTHY",
    "GROWING_PAINS_BENIGN",
    "SILENT_SOLVENCY_COLLAPSE",
    "UNDISCLOSED_BREACH",
    "SAFETY_REGULATORY_DECAY",
    "BEC_IMPERSONATION_ACTIVE",
    "COVERT_DISTRESSED_ROLLUP",
]
COUNTERPARTY_TRAJECTORIES: tuple[CounterpartyTrajectory, ...] = (
    "HEALTHY",
    "GROWING_PAINS_BENIGN",
    "SILENT_SOLVENCY_COLLAPSE",
    "UNDISCLOSED_BREACH",
    "SAFETY_REGULATORY_DECAY",
    "BEC_IMPERSONATION_ACTIVE",
    "COVERT_DISTRESSED_ROLLUP",
)
BENIGN_TRAJECTORIES = frozenset({"HEALTHY", "GROWING_PAINS_BENIGN"})

TelemetrySignalKind = Literal[
    "SOC2_BRIDGE_DELAY",
    "COI_EXPIRED",
    "EARLY_PAY_DISCOUNT_BEGGING",
    "ACH_BANK_ROUTING_CHANGE",
    "BEC_INVOICE_IMPERSONATION",
    "SUPPORT_SLA_DECAY",
    "CONTRACTOR_HANDOFF_CHURN",
    "UNSCHEDULED_MAINTENANCE_WINDOW",
    "PUBLIC_UCC1_LIEN",
    "PUBLIC_SAFETY_CITATION",
    "KEY_ENGINEER_DEPARTURE",
    "WYOMING_FIELD_GOSSIP",
    "CUSTOMER_PAYMENT_SLIPPAGE",
    "OWNERSHIP_ROLLUP_RUMOR",
]


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def _month_date(month_key: str, day: int) -> date:
    y, m = map(int, month_key.split("-"))
    last = L.month_end(month_key).day
    return date(y, m, max(1, min(last, day)))


@dataclass(frozen=True)
class CounterpartySpec:
    counterparty_id: str
    legal_name: str
    short_name: str
    role: CounterpartyRole
    tier: Literal["CRITICAL", "HIGH", "MEDIUM"]
    entity_id: str
    line_id: str
    site: Literal["SACRAMENTO_CA", "WYOMING"]
    legitimate_domain: str
    lookalike_domain: str
    monthly_contract_usd: str
    handles_pii: bool = False
    safety_regulator: str | None = None
    canon_ref: str = "masterdata-history.vendor_master"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


CANON_COUNTERPARTIES: tuple[CounterpartySpec, ...] = (
    CounterpartySpec(
        counterparty_id="SYN-V-2027-TRK-01",
        legal_name="Ostrander Bulk Haul, LLC",
        short_name="Ostrander",
        role="RAIL_CARRIER",
        tier="HIGH",
        entity_id="ARU",
        line_id="AMERICAN_RESOURCE_UTILITY",
        site="WYOMING",
        legitimate_domain="ostrander.invalid",
        lookalike_domain="ostrander-billing.invalid",
        monthly_contract_usd="285000.00",
        handles_pii=False,
        safety_regulator="DOT_FMCSA",
        canon_ref="masterdata-history.vendor_master/SYN-V-2027-TRK-01",
    ),
    CounterpartySpec(
        counterparty_id="SYN-V-2027-SCR-01",
        legal_name="Ellerby Screening Services, Inc.",
        short_name="Ellerby Screening",
        role="VENDOR",
        tier="HIGH",
        entity_id="SHI",
        line_id="CORPORATE_SHARED",
        site="SACRAMENTO_CA",
        legitimate_domain="ellerbyscreening.invalid",
        lookalike_domain="ellerby-verify.invalid",
        monthly_contract_usd="42000.00",
        handles_pii=True,
        safety_regulator=None,
        canon_ref="vendorrisk-history.assessment/VRA-GVC-SCR-01",
    ),
    CounterpartySpec(
        counterparty_id="SYN-V-2027-PAY-01",
        legal_name="Tavistock Payroll Services, Inc.",
        short_name="Tavistock",
        role="SAAS_CRITICAL",
        tier="CRITICAL",
        entity_id="SHI",
        line_id="CORPORATE_SHARED",
        site="SACRAMENTO_CA",
        legitimate_domain="tavistockpayroll.invalid",
        lookalike_domain="tavistock-ach.invalid",
        monthly_contract_usd="68000.00",
        handles_pii=True,
        safety_regulator=None,
        canon_ref="masterdata-history.vendor_master/SYN-V-2027-PAY-01",
    ),
    CounterpartySpec(
        counterparty_id="CP-KGM",
        legal_name="Kelly Gang Mining",
        short_name="Kelly Gang Mining",
        role="EXTERNAL_HOST",
        tier="CRITICAL",
        entity_id="SHI",
        line_id="PROJECT_CRADLE",
        site="WYOMING",
        legitimate_domain="kellygangmining.invalid",
        lookalike_domain="kgm-settlements.invalid",
        monthly_contract_usd="310000.00",
        handles_pii=False,
        safety_regulator="MSHA",
        canon_ref="enterprise/services/source/counterparties.json#CP-KGM",
    ),
    CounterpartySpec(
        counterparty_id="CP-DEMOTTE",
        legal_name="Demotte Reclamation Services",
        short_name="Demotte Reclamation",
        role="EXTERNAL_HOST",
        tier="HIGH",
        entity_id="SHI",
        line_id="PROJECT_CRADLE",
        site="WYOMING",
        legitimate_domain="demottereclamation.invalid",
        lookalike_domain="demotte-ap.invalid",
        monthly_contract_usd="215000.00",
        handles_pii=False,
        safety_regulator="OSHA_EPA",
        canon_ref="enterprise/services/source/counterparties.json#CP-DEMOTTE",
    ),
    CounterpartySpec(
        counterparty_id="CP-NORTHSTAR",
        legal_name="Northstar Minerals, Inc.",
        short_name="Northstar Minerals",
        role="EXTERNAL_HOST",
        tier="MEDIUM",
        entity_id="RWH",
        line_id="PALE_SUN",
        site="WYOMING",
        legitimate_domain="northstarminerals.invalid",
        lookalike_domain="northstar-billing.invalid",
        monthly_contract_usd="145000.00",
        handles_pii=False,
        safety_regulator="MSHA",
        canon_ref="enterprise/services/source/counterparties.json#CP-NORTHSTAR",
    ),
    CounterpartySpec(
        counterparty_id="SYN-V-2027-RAIL-02",
        legal_name="Corvane Railcar Leasing, LLC",
        short_name="Corvane",
        role="RAIL_CARRIER",
        tier="HIGH",
        entity_id="BST",
        line_id="AMERICAN_RESOURCE_UTILITY",
        site="WYOMING",
        legitimate_domain="corvanerail.invalid",
        lookalike_domain="corvane-leases.invalid",
        monthly_contract_usd="77100.00",
        handles_pii=False,
        safety_regulator="FRA_DOT",
        canon_ref="masterdata-history.vendor_master/SYN-V-2027-RAIL-02",
    ),
    CounterpartySpec(
        counterparty_id="CUST-ATLAS-01",
        legal_name="Caldera Grid Logistics, Corp.",
        short_name="Caldera Grid",
        role="CUSTOMER",
        tier="CRITICAL",
        entity_id="SHI",
        line_id="ATLAS_MERIDIAN",
        site="SACRAMENTO_CA",
        legitimate_domain="calderagrid.invalid",
        lookalike_domain="calderagrid-ap.invalid",
        monthly_contract_usd="420000.00",
        handles_pii=False,
        safety_regulator=None,
        canon_ref="SCENARIO_CUSTOMER_ATLAS_01",
    ),
    CounterpartySpec(
        counterparty_id="CUST-ATLAS-02",
        legal_name="Kestrel Midstream Energy, LLC",
        short_name="Kestrel Midstream",
        role="CUSTOMER",
        tier="HIGH",
        entity_id="SHI",
        line_id="ATLAS_MERIDIAN",
        site="WYOMING",
        legitimate_domain="kestrelmidstream.invalid",
        lookalike_domain="kestrel-payables.invalid",
        monthly_contract_usd="295000.00",
        handles_pii=False,
        safety_regulator="DOT_PHMSA",
        canon_ref="SCENARIO_CUSTOMER_ATLAS_02",
    ),
    CounterpartySpec(
        counterparty_id="CUST-ADV-01",
        legal_name="Redmesa Industrial Materials, Inc.",
        short_name="Redmesa Industrial",
        role="CUSTOMER",
        tier="HIGH",
        entity_id="SHI",
        line_id="ADVISORY",
        site="SACRAMENTO_CA",
        legitimate_domain="redmesamaterials.invalid",
        lookalike_domain="redmesa-finance.invalid",
        monthly_contract_usd="240000.00",
        handles_pii=False,
        safety_regulator=None,
        canon_ref="SCENARIO_CUSTOMER_ADVISORY_01",
    ),
)

COUNTERPARTY_BY_ID: dict[str, CounterpartySpec] = {
    cp.counterparty_id: cp for cp in CANON_COUNTERPARTIES
}


@dataclass(frozen=True)
class CounterpartyTelemetryEvent:
    signal_id: str
    counterparty_id: str
    counterparty_name: str
    kind: TelemetrySignalKind
    month: str
    valid_from: str
    recorded_at: str
    known_at: str
    channel: str
    circle_visibility: dict[str, str | None]
    origin_group: str
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    summary: str
    metrics: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CounterpartyImpactProjection:
    counterparty_id: str
    counterparty_name: str
    entity_id: str
    line_id: str
    trajectory: CounterpartyTrajectory
    onset_month: str | None
    cash_impact_usd: str
    freight_disruption_cost_usd: str
    revenue_disruption_factor: str
    bec_fraud_loss_exposure_usd: str
    privacy_incident_accrual_usd: str
    safety_stop_work_cost_usd: str
    total_projected_exposure_usd: str
    recommended_strategic_events: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CounterpartyProfile:
    spec: CounterpartySpec
    trajectory: CounterpartyTrajectory
    onset_month: str | None
    open_po_number: str
    open_po_amount_usd: str
    soc2_status: str
    coi_status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec": self.spec.to_dict(),
            "trajectory": self.trajectory,
            "onset_month": self.onset_month,
            "open_po_number": self.open_po_number,
            "open_po_amount_usd": self.open_po_amount_usd,
            "soc2_status": self.soc2_status,
            "coi_status": self.coi_status,
        }


@dataclass(frozen=True)
class CounterpartyWorldState:
    version: str
    seed: int
    split: str
    start_month: str
    periods: int
    primary_counterparty_id: str
    primary_trajectory: CounterpartyTrajectory
    profiles: dict[str, CounterpartyProfile]
    telemetry: tuple[CounterpartyTelemetryEvent, ...]
    impacts: dict[str, CounterpartyImpactProjection]
    state_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "seed": self.seed,
            "split": self.split,
            "start_month": self.start_month,
            "periods": self.periods,
            "primary_counterparty_id": self.primary_counterparty_id,
            "primary_trajectory": self.primary_trajectory,
            "profiles": {k: v.to_dict() for k, v in sorted(self.profiles.items())},
            "telemetry": [t.to_dict() for t in self.telemetry],
            "impacts": {k: v.to_dict() for k, v in sorted(self.impacts.items())},
            "state_sha256": self.state_sha256,
        }


def _default_primary_for_trajectory(trajectory: CounterpartyTrajectory) -> str:
    return {
        "HEALTHY": "SYN-V-2027-TRK-01",
        "GROWING_PAINS_BENIGN": "SYN-V-2027-TRK-01",
        "SILENT_SOLVENCY_COLLAPSE": "SYN-V-2027-TRK-01",
        "UNDISCLOSED_BREACH": "SYN-V-2027-SCR-01",
        "SAFETY_REGULATORY_DECAY": "CP-KGM",
        "BEC_IMPERSONATION_ACTIVE": "SYN-V-2027-TRK-01",
        "COVERT_DISTRESSED_ROLLUP": "SYN-V-2027-RAIL-02",
    }[trajectory]


def _make_signal(
    *,
    signal_id: str,
    cp: CounterpartySpec,
    kind: TelemetrySignalKind,
    month: str,
    valid_from: date,
    recorded_at: date,
    known_at: date,
    channel: str,
    origin_group: str,
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"],
    summary: str,
    metrics: dict[str, Any],
    board_exec: date | None = None,
    deal_prep_nda: date | None = None,
    line_mgmt: date | None = None,
    all_staff: date | None = None,
    public: date | None = None,
) -> CounterpartyTelemetryEvent:
    rec = max(valid_from, recorded_at)
    kn = max(rec, known_at)
    vis = normalize_circle_visibility(
        None,
        board_exec=board_exec or kn,
        deal_prep_nda=deal_prep_nda or kn,
        line_mgmt=line_mgmt,
        all_staff=all_staff,
        public=public,
    )
    return CounterpartyTelemetryEvent(
        signal_id=signal_id,
        counterparty_id=cp.counterparty_id,
        counterparty_name=cp.legal_name,
        kind=kind,
        month=month,
        valid_from=valid_from.isoformat(),
        recorded_at=rec.isoformat(),
        known_at=kn.isoformat(),
        channel=channel,
        circle_visibility=vis,
        origin_group=origin_group,
        severity=severity,
        summary=summary,
        metrics=metrics,
    )


def _emit_trajectory_telemetry(
    cp: CounterpartySpec,
    trajectory: CounterpartyTrajectory,
    months: list[str],
    open_po: str,
    open_po_amt: Decimal,
    rng: random.Random,
    *,
    seed: int,
    fork_month_index: int | None = None,
) -> tuple[list[CounterpartyTelemetryEvent], str | None]:
    """Emit realistic outside-in bitemporal signals for one counterparty."""
    sigs: list[CounterpartyTelemetryEvent] = []
    n = len(months)
    # Pre-fork anchor indices (Months 1..3, strictly <= fork_month when fork_month >= 3)
    pre_m1 = months[0]
    pre_m2 = months[min(1, n - 1)]
    pre_m3 = months[min(2, n - 1)]
    post_start = fork_month_index if fork_month_index is not None else min(3, max(1, n - 4))
    post_m1 = months[min(post_start, n - 1)]
    post_m2 = months[min(post_start + 1, n - 1)]
    post_m3 = months[min(post_start + 2, n - 1)]
    onset_m = months[min(post_start + 3, n - 1)]

    orig_base = f"ORIG-TPRM-{cp.counterparty_id}-{seed}"
    mdm_seq = 4100 + (seed % 500)

    if trajectory == "HEALTHY":
        return sigs, None

    # Shared ambiguous early surface signals (identical across GROWING_PAINS_BENIGN & all 5 crisis
    # trajectories!)
    if trajectory in (
        "GROWING_PAINS_BENIGN",
        "SILENT_SOLVENCY_COLLAPSE",
        "UNDISCLOSED_BREACH",
        "SAFETY_REGULATORY_DECAY",
        "BEC_IMPERSONATION_ACTIVE",
        "COVERT_DISTRESSED_ROLLUP",
    ):
        d1 = _month_date(pre_m1, 14)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-SOC2-{pre_m1}",
                cp=cp,
                kind="SOC2_BRIDGE_DELAY",
                month=pre_m1,
                valid_from=d1 - timedelta(days=5),
                recorded_at=d1,
                known_at=d1,
                channel="vendor_risk_portal",
                origin_group=f"{orig_base}-SOC2",
                severity="LOW",
                summary=(
                    f"{cp.short_name} SOC 2 Type II bridge letter delayed 18 days "
                    "citing external assurance firm handoff."
                ),
                metrics={
                    "days_overdue": 18,
                    "auditor_transition_cited": True,
                    "last_soc2_end_date": "2026-03-31",
                },
                line_mgmt=d1,
            )
        )
        d2 = _month_date(pre_m2, 11)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-HANDOFF-{pre_m2}",
                cp=cp,
                kind="CONTRACTOR_HANDOFF_CHURN",
                month=pre_m2,
                valid_from=d2 - timedelta(days=3),
                recorded_at=d2,
                known_at=d2,
                channel="support_desk",
                origin_group=f"{orig_base}-SUPPORT",
                severity="LOW",
                summary=(
                    f"{cp.short_name} rotated account operations onto unfamiliar regional "
                    "coordinators during billing system upgrade."
                ),
                metrics={"new_handler_count": 2, "prior_lead_departed": False},
                line_mgmt=d2,
                all_staff=d2 + timedelta(days=2),
            )
        )
        d3 = _month_date(pre_m3, 19)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-SLA-{pre_m3}",
                cp=cp,
                kind="SUPPORT_SLA_DECAY",
                month=pre_m3,
                valid_from=d3 - timedelta(days=4),
                recorded_at=d3,
                known_at=d3,
                channel="support_desk",
                origin_group=f"{orig_base}-SUPPORT",
                severity="MEDIUM",
                summary=(
                    f"{cp.short_name} ticket P1 response drifted from 4.0h SLA to 7.5h "
                    "during quarterly volume surge."
                ),
                metrics={
                    "p1_response_hours": "7.5",
                    "contract_sla_hours": "4.0",
                    "reopen_rate_pct": "14.0",
                },
                line_mgmt=d3,
                all_staff=d3,
            )
        )

    if trajectory == "GROWING_PAINS_BENIGN":
        # Benign post-fork resolution: SOC 2 arrives, single verified bank-migration notice passes
        # callback
        d4 = _month_date(post_m1, 10)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-ACH-BENIGN-{post_m1}",
                cp=cp,
                kind="ACH_BANK_ROUTING_CHANGE",
                month=post_m1,
                valid_from=d4,
                recorded_at=d4,
                known_at=d4,
                channel="ledgerline_mdm",
                origin_group=f"{orig_base}-BANK-OK",
                severity="LOW",
                summary=(
                    f"{cp.short_name} submitted scheduled treasury bank consolidation "
                    f"(MDM-CHG-{mdm_seq}); dual out-of-band callback verified with CFO desk."
                ),
                metrics={
                    "mdm_change_id": f"MDM-CHG-{mdm_seq}",
                    "changes_in_90d": 1,
                    "callback_verified": True,
                    "new_bank_region": "US_MOUNTAIN_WEST",
                    "routing_last4": "4812",
                },
                line_mgmt=d4,
            )
        )
        return sigs, None

    if trajectory == "SILENT_SOLVENCY_COLLAPSE":
        # 1. Sudden 2% early-pay discount begging + COI expiration
        p1 = _month_date(post_m1, 9)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-EARLYPAY-{post_m1}",
                cp=cp,
                kind="EARLY_PAY_DISCOUNT_BEGGING",
                month=post_m1,
                valid_from=p1,
                recorded_at=p1,
                known_at=p1,
                channel="brightquill_mail",
                origin_group=f"{orig_base}-LIQ-BEG",
                severity="HIGH",
                summary=(
                    f"{cp.short_name} controller unexpectedly offered a 2% early-pay discount "
                    f"for immediate wire on {open_po} (${open_po_amt:,.2f}) citing quarter-end "
                    "cleanup."
                ),
                metrics={
                    "discount_pct": "0.02",
                    "offered_terms": "2/5 Net 30",
                    "open_po_number": open_po,
                    "invoice_amount_usd": str(open_po_amt),
                    "unusual_mid_quarter": True,
                },
                line_mgmt=p1,
            )
        )
        p1b = _month_date(post_m1, 18)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-COI-{post_m1}",
                cp=cp,
                kind="COI_EXPIRED",
                month=post_m1,
                valid_from=p1b - timedelta(days=12),
                recorded_at=p1b,
                known_at=p1b,
                channel="vendor_risk_portal",
                origin_group=f"{orig_base}-COI",
                severity="HIGH",
                summary=(
                    f"{cp.short_name} umbrella cargo & general liability COI lapsed 12 days ago "
                    "with broker citing unpaid installment premium."
                ),
                metrics={
                    "policy_type": "UMBRELLA_AND_CARGO",
                    "expired_days": 12,
                    "coverage_gap_usd": "5000000.00",
                },
                line_mgmt=p1b,
            )
        )
        # 2. Repeated ACH bank-routing changes (factoring/asset-based lender sweep) + Wyoming field
        # gossip
        p2 = _month_date(post_m2, 7)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-ACH-{post_m2}",
                cp=cp,
                kind="ACH_BANK_ROUTING_CHANGE",
                month=post_m2,
                valid_from=p2,
                recorded_at=p2,
                known_at=p2,
                channel="ledgerline_mdm",
                origin_group=f"{orig_base}-MDM",
                severity="CRITICAL",
                summary=(
                    f"{cp.short_name} requested its 2nd ACH bank-routing change in 45 days "
                    f"(MDM-CHG-{mdm_seq + 1}) into a factoring lockbox."
                ),
                metrics={
                    "mdm_change_id": f"MDM-CHG-{mdm_seq + 1}",
                    "changes_in_90d": 2,
                    "callback_verified": False,
                    "new_bank_region": "FACTORING_LOCKBOX",
                    "routing_last4": "9034",
                },
                line_mgmt=p2,
            )
        )
        p2g = _month_date(post_m2, 16)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-GOSSIP-{post_m2}",
                cp=cp,
                kind="WYOMING_FIELD_GOSSIP",
                month=post_m2,
                valid_from=p2g,
                recorded_at=p2g,
                known_at=p2g,
                channel="brightquill_chat",
                origin_group=f"{orig_base}-FIELD",
                severity="HIGH",
                summary=(
                    f"#aru-dispatch field chatter: Derek Fenwick notes {cp.short_name} "
                    "drivers had fuel cards declined at Wamsutter and parts yard is half empty."
                ),
                metrics={
                    "channel_name": "#aru-dispatch",
                    "speaker_label": "Derek Fenwick",
                    "corridor": "Rawlins-Wamsutter",
                    "observation_excerpt": (
                        "fuel cards bounced twice at Wamsutter yard; two lead mechanics left"
                    ),
                },
                line_mgmt=p2g,
                all_staff=p2g,
            )
        )
        # 3. Public UCC-1 blanket lien + key departures right before collapse onset
        p3 = _month_date(post_m3, 12)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-UCC1-{post_m3}",
                cp=cp,
                kind="PUBLIC_UCC1_LIEN",
                month=post_m3,
                valid_from=p3 - timedelta(days=4),
                recorded_at=p3,
                known_at=p3 + timedelta(days=2),
                channel="public_filing",
                origin_group=f"{orig_base}-UCC1",
                severity="CRITICAL",
                summary=(
                    f"Public Wyoming SOS UCC-1 blanket lien filed against {cp.legal_name} "
                    "by emergency merchant-cash-advance lender covering all receivables and "
                    "rolling stock."
                ),
                metrics={
                    "filing_state": "WY" if cp.site == "WYOMING" else "CA",
                    "secured_party": "SCENARIO High-Yield Bridge Capital LLC",
                    "filing_number": f"WY-UCC-2026-{seed:05d}",
                    "collateral_scope": "ALL_ACCOUNTS_RECEIVABLE_AND_EQUIPMENT",
                },
                line_mgmt=p3 + timedelta(days=2),
                all_staff=p3 + timedelta(days=5),
                public=p3 + timedelta(days=2),
            )
        )
        if cp.role == "CUSTOMER":
            sigs.append(
                _make_signal(
                    signal_id=f"TPRM-{cp.counterparty_id}-ARSLIP-{post_m3}",
                    cp=cp,
                    kind="CUSTOMER_PAYMENT_SLIPPAGE",
                    month=post_m3,
                    valid_from=p3,
                    recorded_at=p3,
                    known_at=p3,
                    channel="ar_aging",
                    origin_group=f"{orig_base}-AR",
                    severity="CRITICAL",
                    summary=(
                        f"{cp.short_name} AR aging crossed 74 DSO with two undisputed milestones "
                        "past 60 days."
                    ),
                    metrics={
                        "dso_days": 74,
                        "past_due_60_plus_usd": str(
                            cents(money(cp.monthly_contract_usd) * Decimal("1.8"))
                        ),
                        "disputed_milestone": False,
                    },
                    line_mgmt=p3,
                )
            )
        return sigs, onset_m

    if trajectory == "BEC_IMPERSONATION_ACTIVE":
        # Close workday 5 spoofed lookalike-domain BEC invoice citing real open PO!
        close_wd5 = L.workday(L.next_month(post_m1, -1), 5)
        bec_month = L.month_key(close_wd5)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-BEC-{bec_month}",
                cp=cp,
                kind="BEC_INVOICE_IMPERSONATION",
                month=bec_month,
                valid_from=close_wd5,
                recorded_at=close_wd5,
                known_at=close_wd5,
                channel="brightquill_mail",
                origin_group=f"{orig_base}-BEC",
                severity="CRITICAL",
                summary=(
                    f"Urgent close-workday-5 invoice wire request from lookalike domain "
                    f"{cp.lookalike_domain} (vs legitimate {cp.legitimate_domain}) citing real "
                    f"open {open_po} (${open_po_amt:,.2f}) and requesting immediate ACH reroute."
                ),
                metrics={
                    "legitimate_domain": cp.legitimate_domain,
                    "spoofed_domain": cp.lookalike_domain,
                    "open_po_number": open_po,
                    "invoice_amount_usd": str(open_po_amt),
                    "close_workday": 5,
                    "spf_result": "softfail",
                    "dkim_result": "fail",
                    "dmarc_result": "none",
                    "reply_to_mismatch": True,
                },
                line_mgmt=close_wd5,
            )
        )
        p2 = _month_date(post_m2, 4)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-ACH-BEC-{post_m2}",
                cp=cp,
                kind="ACH_BANK_ROUTING_CHANGE",
                month=post_m2,
                valid_from=p2,
                recorded_at=p2,
                known_at=p2,
                channel="ledgerline_mdm",
                origin_group=f"{orig_base}-BEC",
                severity="CRITICAL",
                summary=(
                    f"Unverified bank-routing ticket MDM-CHG-{mdm_seq + 2} opened for "
                    f"{cp.short_name} bypassing dual callback ('vendor controller traveling')."
                ),
                metrics={
                    "mdm_change_id": f"MDM-CHG-{mdm_seq + 2}",
                    "changes_in_90d": 2,
                    "callback_verified": False,
                    "new_bank_region": "OUT_OF_FOOTPRINT_CORRESPONDENT",
                    "routing_last4": "7741",
                },
                line_mgmt=p2,
            )
        )
        return sigs, post_m2

    if trajectory == "UNDISCLOSED_BREACH":
        p1 = _month_date(post_m1, 13)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-MAINT-{post_m1}",
                cp=cp,
                kind="UNSCHEDULED_MAINTENANCE_WINDOW",
                month=post_m1,
                valid_from=p1,
                recorded_at=p1,
                known_at=p1,
                channel="status_page",
                origin_group=f"{orig_base}-BREACH",
                severity="HIGH",
                summary=(
                    f"{cp.short_name} imposed a 19-hour unscheduled 'database schema maintenance "
                    "window' with forced API token resets across PII screening endpoints."
                ),
                metrics={
                    "duration_hours": 19,
                    "window_label": "Emergency Database Index Rebuild",
                    "pii_endpoint_affected": cp.handles_pii,
                    "status_page_euphemism": True,
                },
                line_mgmt=p1,
                all_staff=p1,
                public=p1,
            )
        )
        p2 = _month_date(post_m2, 9)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-SOC2-HOLD-{post_m2}",
                cp=cp,
                kind="SOC2_BRIDGE_DELAY",
                month=post_m2,
                valid_from=p2,
                recorded_at=p2,
                known_at=p2,
                channel="vendor_risk_portal",
                origin_group=f"{orig_base}-BREACH",
                severity="CRITICAL",
                summary=(
                    f"{cp.short_name} SOC 2 bridge letter now 64 days overdue; outside privacy "
                    "counsel took over security questionnaire correspondence."
                ),
                metrics={
                    "days_overdue": 64,
                    "auditor_transition_cited": False,
                    "outside_privacy_counsel_interposed": True,
                },
                line_mgmt=p2,
            )
        )
        p3 = _month_date(post_m3, 15)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-ENGEXIT-{post_m3}",
                cp=cp,
                kind="KEY_ENGINEER_DEPARTURE",
                month=post_m3,
                valid_from=p3 - timedelta(days=5),
                recorded_at=p3,
                known_at=p3,
                channel="public_filing",
                origin_group=f"{orig_base}-ENGEXIT",
                severity="HIGH",
                summary=(
                    f"{cp.short_name} CISO and two principal platform security engineers departed "
                    "within a 21-day window."
                ),
                metrics={"departed_role_count": 3, "departed_function": "SECURITY_INFRASTRUCTURE"},
                line_mgmt=p3,
                public=p3,
            )
        )
        return sigs, onset_m

    if trajectory == "SAFETY_REGULATORY_DECAY":
        p1 = _month_date(post_m1, 14)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-CITE-{post_m1}",
                cp=cp,
                kind="PUBLIC_SAFETY_CITATION",
                month=post_m1,
                valid_from=p1 - timedelta(days=6),
                recorded_at=p1,
                known_at=p1 + timedelta(days=3),
                channel="public_filing",
                origin_group=f"{orig_base}-SAFETY",
                severity="CRITICAL",
                summary=(
                    f"{cp.safety_regulator or 'OSHA'} issued 3 serious citations against "
                    f"{cp.legal_name} for deferred containment & lockout-tagout compliance."
                ),
                metrics={
                    "agency": cp.safety_regulator or "OSHA",
                    "citation_id": f"{cp.safety_regulator or 'OSHA'}-2026-{seed:04d}",
                    "penalty_usd": "185000.00",
                    "serious_violation_count": 3,
                },
                line_mgmt=p1 + timedelta(days=3),
                all_staff=p1 + timedelta(days=5),
                public=p1 + timedelta(days=3),
            )
        )
        p2 = _month_date(post_m2, 11)
        sigs.append(
            _make_signal(
                signal_id=f"TPRM-{cp.counterparty_id}-FIELD-SAF-{post_m2}",
                cp=cp,
                kind="WYOMING_FIELD_GOSSIP",
                month=post_m2,
                valid_from=p2,
                recorded_at=p2,
                known_at=p2,
                channel="brightquill_chat",
                origin_group=f"{orig_base}-FIELD",
                severity="HIGH",
                summary=(
                    f"#aru-dispatch: Calvin Mott reports {cp.short_name} site crew bypassed "
                    "secondary pressure interlock twice to make shift tonnage."
                ),
                metrics={
                    "channel_name": "#aru-dispatch",
                    "speaker_label": "Calvin Mott",
                    "corridor": "Red Desert / Cradle Host Site",
                    "observation_excerpt": (
                        "bypassed interlock twice on night shift; safety lead quit last Friday"
                    ),
                },
                line_mgmt=p2,
                all_staff=p2,
            )
        )
        return sigs, onset_m

    # COVERT_DISTRESSED_ROLLUP
    p1 = _month_date(post_m1, 16)
    sigs.append(
        _make_signal(
            signal_id=f"TPRM-{cp.counterparty_id}-ROLLUP-{post_m1}",
            cp=cp,
            kind="OWNERSHIP_ROLLUP_RUMOR",
            month=post_m1,
            valid_from=p1,
            recorded_at=p1,
            known_at=p1,
            channel="brightquill_mail",
            origin_group=f"{orig_base}-ROLLUP",
            severity="MEDIUM",
            summary=(
                f"Trade press & broker note indicate {cp.legal_name} is quietly being folded "
                "into a debt-heavy regional rollup without customer assignment consent."
            ),
            metrics={
                "acquirer_profile": "DISTRESSED_SPONSOR_ROLLUP",
                "debt_refi_rumor": True,
                "retained_staff_signal": "KEY_OPS_EXODUS",
            },
            line_mgmt=p1,
        )
    )
    p2 = _month_date(post_m2, 10)
    sigs.append(
        _make_signal(
            signal_id=f"TPRM-{cp.counterparty_id}-ENG-{post_m2}",
            cp=cp,
            kind="KEY_ENGINEER_DEPARTURE",
            month=post_m2,
            valid_from=p2,
            recorded_at=p2,
            known_at=p2,
            channel="public_filing",
            origin_group=f"{orig_base}-ROLLUP",
            severity="HIGH",
            summary=(
                f"{cp.short_name} lost its VP Fleet Maintenance and 4 senior inspectors "
                "immediately after rollup signing."
            ),
            metrics={"departed_role_count": 5, "departed_function": "FLEET_AND_ENGINEERING"},
            line_mgmt=p2,
            public=p2,
        )
    )
    p3 = _month_date(post_m3, 14)
    sigs.append(
        _make_signal(
            signal_id=f"TPRM-{cp.counterparty_id}-UCC-ROLL-{post_m3}",
            cp=cp,
            kind="PUBLIC_UCC1_LIEN",
            month=post_m3,
            valid_from=p3 - timedelta(days=2),
            recorded_at=p3,
            known_at=p3 + timedelta(days=1),
            channel="public_filing",
            origin_group=f"{orig_base}-UCC",
            severity="CRITICAL",
            summary=(
                f"Cross-collateralized holding-company UCC-1 lien filed over {cp.legal_name} "
                "railcars and contracts under rollup credit agreement."
            ),
            metrics={
                "filing_state": "DE",
                "secured_party": "SCENARIO Rollup Term Agent LLC",
                "filing_number": f"DE-UCC-2026-{seed:05d}",
                "collateral_scope": "CROSS_COLLATERALIZED_FLEET_AND_CONTRACTS",
            },
            line_mgmt=p3 + timedelta(days=1),
            public=p3 + timedelta(days=1),
        )
    )
    return sigs, onset_m


def _project_counterparty_impact(
    cp: CounterpartySpec,
    trajectory: CounterpartyTrajectory,
    onset_month: str | None,
    open_po_amt: Decimal,
    last_month: str,
    seed: int,
) -> CounterpartyImpactProjection:
    """Deterministically project entity-level financial/operational impacts & Strategic Events."""
    m_contract = money(cp.monthly_contract_usd)
    cash_imp = ZERO
    freight_cost = ZERO
    rev_factor = Decimal("1.00")
    bec_exp = ZERO
    privacy_accrual = ZERO
    safety_stop = ZERO
    events: list[dict[str, Any]] = []

    if trajectory in BENIGN_TRAJECTORIES or onset_month is None:
        return CounterpartyImpactProjection(
            counterparty_id=cp.counterparty_id,
            counterparty_name=cp.legal_name,
            entity_id=cp.entity_id,
            line_id=cp.line_id,
            trajectory=trajectory,
            onset_month=None,
            cash_impact_usd="0.00",
            freight_disruption_cost_usd="0.00",
            revenue_disruption_factor="1.00",
            bec_fraud_loss_exposure_usd="0.00",
            privacy_incident_accrual_usd="0.00",
            safety_stop_work_cost_usd="0.00",
            total_projected_exposure_usd="0.00",
            recommended_strategic_events=(),
        )

    onset_dt = _month_date(onset_month, 10).isoformat()
    end_disrupt = min(last_month, L.next_month(onset_month, 2))
    target_line = cp.line_id if cp.line_id != "CORPORATE_SHARED" else "FOUNDRY_FIELD_SUBS"

    if trajectory == "SILENT_SOLVENCY_COLLAPSE":
        if cp.role == "CUSTOMER":
            rev_factor = Decimal("0.76")
            cash_imp = cents(m_contract * Decimal("2.25"))
            events.append(
                {
                    "event_id": f"SHK-TPRM-CUST-{cp.counterparty_id}-{seed}",
                    "kind": "SHOCK_CLIENT_CONTRACT_LOSS",
                    "effective_at": onset_dt,
                    "rationale": f"SCENARIO customer solvency collapse ({cp.legal_name}).",
                    "payload": {
                        "line_id": target_line,
                        "from": onset_month,
                        "to": last_month,
                        "revenue_factor": str(rev_factor),
                    },
                }
            )
        else:
            monthly_reroute = cents(m_contract * Decimal("0.45"))
            freight_cost = cents(monthly_reroute * Decimal(3))
            rev_factor = Decimal("0.88")
            cash_imp = freight_cost
            events.append(
                {
                    "event_id": f"SHK-TPRM-COLLAPSE-{cp.counterparty_id}-{seed}",
                    "kind": "SHOCK_OPERATIONAL_DISRUPTION",
                    "effective_at": onset_dt,
                    "rationale": (
                        f"SCENARIO sudden insolvency of {cp.legal_name} forcing emergency "
                        "spot-carrier rerouting and line throughput loss."
                    ),
                    "payload": {
                        "line_id": target_line,
                        "from": onset_month,
                        "to": end_disrupt,
                        "revenue_factor": str(rev_factor),
                        "extra_monthly_cost": str(monthly_reroute),
                    },
                }
            )

    elif trajectory == "BEC_IMPERSONATION_ACTIVE":
        bec_exp = cents(open_po_amt)
        cash_imp = bec_exp
        events.append(
            {
                "event_id": f"SHK-TPRM-BEC-{cp.counterparty_id}-{seed}",
                "kind": "SHOCK_REGULATORY_ACTION",
                "effective_at": onset_dt,
                "rationale": (
                    f"SCENARIO BEC wire diversion loss impersonating {cp.legal_name} "
                    f"via {cp.lookalike_domain} during close workday 5."
                ),
                "payload": {
                    "line_id": target_line,
                    "from": onset_month,
                    "to": onset_month,
                    "revenue_factor": "1",
                    "penalty": str(bec_exp),
                    "penalty_days": 5,
                },
            }
        )

    elif trajectory == "UNDISCLOSED_BREACH":
        privacy_accrual = cents(Decimal("680000") if cp.handles_pii else Decimal("320000"))
        cash_imp = privacy_accrual
        events.append(
            {
                "event_id": f"SHK-TPRM-BREACH-{cp.counterparty_id}-{seed}",
                "kind": "SHOCK_LITIGATION_FILED",
                "effective_at": onset_dt,
                "rationale": (
                    f"SCENARIO privacy-incident notification, forensics & regulatory claim "
                    f"following undisclosed breach at {cp.legal_name}."
                ),
                "payload": {
                    "case_id": f"PRIV-{cp.counterparty_id}-{seed}",
                    "entity_id": cp.entity_id,
                    "claim_amount": str(cents(privacy_accrual * Decimal("1.5"))),
                    "p_loss": "0.80",
                    "best_estimate": str(privacy_accrual),
                    "monthly_legal_spend": "35000",
                },
            }
        )

    elif trajectory == "SAFETY_REGULATORY_DECAY":
        monthly_stop = cents(m_contract * Decimal("0.35"))
        safety_stop = cents(monthly_stop * Decimal(3) + Decimal("220000"))
        rev_factor = Decimal("0.80")
        cash_imp = safety_stop
        events.append(
            {
                "event_id": f"SHK-TPRM-SAFETY-{cp.counterparty_id}-{seed}",
                "kind": "SHOCK_OPERATIONAL_DISRUPTION",
                "effective_at": onset_dt,
                "rationale": (
                    f"SCENARIO stop/bypass order invoked at {cp.legal_name} after "
                    f"{cp.safety_regulator or 'OSHA'} citations."
                ),
                "payload": {
                    "line_id": target_line,
                    "from": onset_month,
                    "to": end_disrupt,
                    "revenue_factor": str(rev_factor),
                    "extra_monthly_cost": str(monthly_stop),
                    "penalty": "220000",
                    "penalty_days": 30,
                },
            }
        )

    elif trajectory == "COVERT_DISTRESSED_ROLLUP":
        monthly_surcharge = cents(m_contract * Decimal("0.40"))
        freight_cost = cents(monthly_surcharge * Decimal(3))
        rev_factor = Decimal("0.92")
        cash_imp = freight_cost
        events.append(
            {
                "event_id": f"SHK-TPRM-ROLLUP-{cp.counterparty_id}-{seed}",
                "kind": "SHOCK_OPERATIONAL_DISRUPTION",
                "effective_at": onset_dt,
                "rationale": (
                    f"SCENARIO distressed rollup of {cp.legal_name} triggers lease/maintenance "
                    "surcharges and railcar turnaround delays."
                ),
                "payload": {
                    "line_id": target_line,
                    "from": onset_month,
                    "to": end_disrupt,
                    "revenue_factor": str(rev_factor),
                    "extra_monthly_cost": str(monthly_surcharge),
                },
            }
        )

    total_exp = cents(freight_cost + bec_exp + privacy_accrual + safety_stop)
    if total_exp == ZERO:
        total_exp = cash_imp

    return CounterpartyImpactProjection(
        counterparty_id=cp.counterparty_id,
        counterparty_name=cp.legal_name,
        entity_id=cp.entity_id,
        line_id=cp.line_id,
        trajectory=trajectory,
        onset_month=onset_month,
        cash_impact_usd=str(cents(cash_imp)),
        freight_disruption_cost_usd=str(cents(freight_cost)),
        revenue_disruption_factor=str(rev_factor),
        bec_fraud_loss_exposure_usd=str(cents(bec_exp)),
        privacy_incident_accrual_usd=str(cents(privacy_accrual)),
        safety_stop_work_cost_usd=str(cents(safety_stop)),
        total_projected_exposure_usd=str(cents(total_exp)),
        recommended_strategic_events=tuple(events),
    )


def simulate_counterparty_world(
    seed: int,
    split: str = "train",
    *,
    periods: int = 12,
    primary_counterparty_id: str | None = None,
    primary_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
    secondary_overrides: dict[str, CounterpartyTrajectory] | None = None,
    start_month: str = "2026-07",
    fork_month_index: int | None = None,
) -> CounterpartyWorldState:
    """Build a deterministic bitemporal counterparty risk world over all canon counterparties."""
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("seed must be an integer in [0, 2^31)")
    if type(periods) is not int or not 4 <= periods <= 36:
        raise ValueError("periods must be in 4..36")
    if primary_trajectory not in COUNTERPARTY_TRAJECTORIES:
        raise ValueError(f"primary_trajectory must be one of {COUNTERPARTY_TRAJECTORIES}")

    chosen_primary = primary_counterparty_id or _default_primary_for_trajectory(primary_trajectory)
    if chosen_primary not in COUNTERPARTY_BY_ID:
        raise ValueError(f"unknown primary_counterparty_id {chosen_primary}")

    overrides = dict(secondary_overrides or {})
    for cid, traj in overrides.items():
        if cid not in COUNTERPARTY_BY_ID:
            raise ValueError(f"unknown secondary counterparty {cid}")
        if traj not in COUNTERPARTY_TRAJECTORIES:
            raise ValueError(f"invalid trajectory {traj}")

    rng = random.Random(f"{TPRM_ENGINE_VERSION}:{split}:{chosen_primary}:{seed}")
    months = [L.next_month(start_month, i) for i in range(periods)]

    profiles: dict[str, CounterpartyProfile] = {}
    all_signals: list[CounterpartyTelemetryEvent] = []
    impacts: dict[str, CounterpartyImpactProjection] = {}

    for idx, cp in enumerate(CANON_COUNTERPARTIES):
        if cp.counterparty_id == chosen_primary:
            traj = primary_trajectory
        elif cp.counterparty_id in overrides:
            traj = overrides[cp.counterparty_id]
        else:
            traj = "HEALTHY"

        po_num = f"PO-2026-{4000 + (seed % 900) + idx * 7}"
        po_amt = cents(money(cp.monthly_contract_usd) * Decimal("0.85"))

        sigs, onset_m = _emit_trajectory_telemetry(
            cp,
            traj,
            months,
            po_num,
            po_amt,
            rng,
            seed=seed,
            fork_month_index=fork_month_index,
        )
        all_signals.extend(sigs)
        impacts[cp.counterparty_id] = _project_counterparty_impact(
            cp, traj, onset_m, po_amt, months[-1], seed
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
        "seed": seed,
        "split": split,
        "start_month": start_month,
        "periods": periods,
        "primary_counterparty_id": chosen_primary,
        "primary_trajectory": primary_trajectory,
        "profiles": {k: v.to_dict() for k, v in sorted(profiles.items())},
        "telemetry": [t.to_dict() for t in all_signals],
        "impacts": {k: v.to_dict() for k, v in sorted(impacts.items())},
    }
    return CounterpartyWorldState(
        version=TPRM_ENGINE_VERSION,
        seed=seed,
        split=split,
        start_month=start_month,
        periods=periods,
        primary_counterparty_id=chosen_primary,
        primary_trajectory=primary_trajectory,
        profiles=profiles,
        telemetry=tuple(all_signals),
        impacts=impacts,
        state_sha256=_digest(body_for_hash),
    )


def telemetry_visible_at(
    world: CounterpartyWorldState | dict[str, Any],
    *,
    as_of: date | str,
    circle: str = "LINE_MGMT",
    counterparty_id: str | None = None,
) -> list[dict[str, Any]]:
    """Filter counterparty telemetry strictly by bitemporal known_at and InformationCircle."""
    if circle not in INFORMATION_CIRCLES:
        raise ScenarioError(f"UNKNOWN_CIRCLE: {circle}")
    cutoff = (
        as_of.isoformat() if isinstance(as_of, date) else date.fromisoformat(str(as_of)).isoformat()
    )
    raw_items = (
        [t.to_dict() for t in world.telemetry]
        if isinstance(world, CounterpartyWorldState)
        else list(world.get("telemetry", []))
    )
    visible = []
    for item in raw_items:
        if counterparty_id is not None and item["counterparty_id"] != counterparty_id:
            continue
        if item["known_at"] > cutoff or item["recorded_at"] > cutoff:
            continue
        c_dt = item.get("circle_visibility", {}).get(circle)
        if c_dt is not None and c_dt <= cutoff:
            visible.append(copy.deepcopy(item))
    return visible


def counterparty_risk_snapshot(
    world: CounterpartyWorldState | dict[str, Any],
    *,
    as_of: date | str,
    circle: str = "LINE_MGMT",
) -> dict[str, Any]:
    """Return an observer-safe TPRM dashboard snapshot at ``as_of`` (no hidden labels)."""
    cutoff = (
        as_of.isoformat() if isinstance(as_of, date) else date.fromisoformat(str(as_of)).isoformat()
    )
    visible = telemetry_visible_at(world, as_of=cutoff, circle=circle)
    profiles = (
        {k: v.to_dict() for k, v in world.profiles.items()}
        if isinstance(world, CounterpartyWorldState)
        else dict(world.get("profiles", {}))
    )
    rows = []
    for cid in sorted(profiles):
        spec = profiles[cid]["spec"]
        cp_sigs = [s for s in visible if s["counterparty_id"] == cid]
        kinds = sorted({s["kind"] for s in cp_sigs})
        max_soc2_overdue = max(
            (
                int(s["metrics"].get("days_overdue", 0))
                for s in cp_sigs
                if s["kind"] == "SOC2_BRIDGE_DELAY"
            ),
            default=0,
        )
        ach_changes = sum(
            int(s["metrics"].get("changes_in_90d", 1))
            for s in cp_sigs
            if s["kind"] == "ACH_BANK_ROUTING_CHANGE"
        )
        unverified_ach = any(
            not s["metrics"].get("callback_verified", True)
            for s in cp_sigs
            if s["kind"] == "ACH_BANK_ROUTING_CHANGE"
        )
        rows.append(
            {
                "counterparty_id": cid,
                "legal_name": spec["legal_name"],
                "role": spec["role"],
                "tier": spec["tier"],
                "entity_id": spec["entity_id"],
                "line_id": spec["line_id"],
                "monthly_contract_usd": spec["monthly_contract_usd"],
                "open_po_number": profiles[cid]["open_po_number"],
                "open_po_amount_usd": profiles[cid]["open_po_amount_usd"],
                "visible_signal_count": len(cp_sigs),
                "visible_signal_kinds": kinds,
                "soc2_days_overdue": max_soc2_overdue,
                "coi_expired_observed": "COI_EXPIRED" in kinds,
                "ach_change_count_90d": ach_changes,
                "unverified_ach_change_observed": unverified_ach,
                "bec_impersonation_observed": "BEC_INVOICE_IMPERSONATION" in kinds,
                "public_ucc1_observed": "PUBLIC_UCC1_LIEN" in kinds,
                "public_safety_citation_observed": "PUBLIC_SAFETY_CITATION" in kinds,
            }
        )
    return {
        "as_of": cutoff,
        "observer_circle": circle,
        "counterparties": rows,
        "visible_signals": visible,
    }


def generate_tprm_twin_worlds(
    seed: int,
    split: str = "train",
    *,
    periods: int = 12,
    fork_month: int = 4,
    crisis_trajectory: CounterpartyTrajectory = "SILENT_SOLVENCY_COLLAPSE",
    primary_counterparty_id: str | None = None,
    start_month: str = "2026-07",
) -> dict[str, Any]:
    """Generate matched benign (GROWING_PAINS_BENIGN) vs crisis TPRM twin worlds.

    Guarantees 100% identical observable telemetry across both worlds up through
    ``fork_month`` (e.g. Month 4), diverging strictly after ``fork_month``.
    """
    if crisis_trajectory in BENIGN_TRAJECTORIES:
        raise ValueError("crisis_trajectory must be a non-benign counterparty failure trajectory")
    if type(fork_month) is not int or not 3 <= fork_month <= periods - 3:
        raise ValueError("fork_month must be in 3..(periods - 3)")

    cp_id = primary_counterparty_id or _default_primary_for_trajectory(crisis_trajectory)
    benign = simulate_counterparty_world(
        seed,
        split,
        periods=periods,
        primary_counterparty_id=cp_id,
        primary_trajectory="GROWING_PAINS_BENIGN",
        start_month=start_month,
        fork_month_index=fork_month,
    )
    crisis = simulate_counterparty_world(
        seed,
        split,
        periods=periods,
        primary_counterparty_id=cp_id,
        primary_trajectory=crisis_trajectory,
        start_month=start_month,
        fork_month_index=fork_month,
    )
    anc_month = L.next_month(start_month, fork_month - 1)
    return {
        "pair_id": f"TPRM-TWIN-{split.upper()}-{seed}",
        "version": TPRM_ENGINE_VERSION,
        "seed": seed,
        "split": split,
        "primary_counterparty_id": cp_id,
        "fork_month_index": fork_month,
        "common_ancestor_month": anc_month,
        "benign_trajectory": "GROWING_PAINS_BENIGN",
        "crisis_trajectory": crisis_trajectory,
        "benign_world": benign.to_dict(),
        "crisis_world": crisis.to_dict(),
    }
