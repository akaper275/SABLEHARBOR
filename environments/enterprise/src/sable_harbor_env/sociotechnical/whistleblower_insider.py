"""Whistleblower speak-up arcs, off-CRM commercial side letters, insider DLP, and tribal cliffs.

Models three non-layoff human-risk enterprise domains over the 67 canon Sable Harbor staff:
1. **Whistleblower & Speak-Up Friction Arc** (`safety_whistleblower`):
   bystander observation (``Jun Park``, ``Leah Denning``, ``Marta Ellery``) -> tentative
   peer DM -> manager brush-off -> either learned-helplessness silence (normalized safety /
   control deviance) OR nervous, incomplete anonymous Speak-Up / Ethics Hotline tip
   conforming to canon ``ethics-history.case_intake`` (``ETH-GVC-*``).
2. **Commercial Over-Promise & Off-CRM Side Letters** (`commercial_insider`):
   CRM ``90% Commit`` vs. solutions-engineer backchannel reality (``#atlas-deals``), plus
   end-of-quarter informal email right-of-return / custom-SLA side letters invisible in
   Ledgerline ERP until cross-referenced.
3. **Quiet Insider Exfiltration & Tribal-Knowledge Fragility** (`commercial_insider`):
   slow ``Atlas`` pricing-table / artifact downloads (``keystave`` + ``brightquill`` +
   after-hours ``facility_acs`` badging) mixed with benign personal W-2/tax downloads; plus
   a 6-year-veteran departure leaving a replacement who follows an outdated 2025 wiki page
   literally and breaks a compliance/SLA clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .state import SITES_BY_ID, InformationCircle


class SpeakUpStage(StrEnum):
    """Progression stages of a workplace safety or control speak-up arc."""

    BYSTANDER_OBSERVATION = "BYSTANDER_OBSERVATION"
    TENTATIVE_PEER_DM = "TENTATIVE_PEER_DM"
    MANAGER_BRUSH_OFF = "MANAGER_BRUSH_OFF"
    LEARNED_HELPLESSNESS_SILENCE = "LEARNED_HELPLESSNESS_SILENCE"
    ANONYMOUS_HOTLINE_TIP = "ANONYMOUS_HOTLINE_TIP"


@dataclass(frozen=True)
class SpeakUpTipRecord:
    """Canon ``ethics-history.case_intake`` compatible anonymous speak-up tip."""

    case_id: str  # e.g. ETH-GVC-0104
    category: str
    channel: str  # "Web hotline (anonymous)"
    investigator_id: str  # AS-P009 Rowan Price (Internal Audit) or AS-P003 Helena Ward
    site_id: str
    submitted_at: str
    triage_status: str
    triaged_within_business_days: int
    narrative_excerpt: str  # nervous, incomplete, partially anonymized text
    subject_reference: str = "Masked in restricted case file"
    linked_bystander_thread_ref: str | None = None
    sealed_reporter_id: str | None = None  # NEVER returned in observer views < BOARD_EXEC
    circle: InformationCircle = InformationCircle.ALL_STAFF
    origin_group: str = "ethics_hotline_intake"

    def to_visible_dict(self, observer_circle: InformationCircle) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "case_id": self.case_id,
            "schema": "SH_COMPANY_GOVERNANCE_COMPLIANCE_HISTORY_2027_V1",
            "category": self.category,
            "channel": self.channel,
            "investigator": self.investigator_id,
            "site_id": self.site_id,
            "submitted_at": self.submitted_at,
            "triage": self.triage_status,
            "triaged_within_business_days": self.triaged_within_business_days,
            "subject_reference": self.subject_reference,
            "narrative_excerpt": self.narrative_excerpt,
        }
        if observer_circle.rank >= InformationCircle.DEAL_PREP_NDA.rank:
            payload["linked_bystander_thread_ref"] = self.linked_bystander_thread_ref
        return payload


@dataclass(frozen=True)
class WhistleblowerArcRecord:
    """Tracks the full social arc from bystander sighting to silence or hotline escalation."""

    arc_id: str
    bystander_id: str  # P015 Jun Park | P033 Leah Denning | P041 Marta Ellery
    confidant_id: str
    manager_id: str
    site_id: str
    stage: SpeakUpStage
    hazard_summary: str
    brush_off_summary: str
    observed_at: str
    hotline_case_id: str | None = None
    origin_group: str = "whistleblower_speakup_arc"


@dataclass(frozen=True)
class CRMDealRecord:
    """Canon ``crm-history.opportunity`` compatible deal record with SE reality flag."""

    opportunity_id: str  # OPP-CRM-*
    account_id: str
    account_name: str
    segment: str
    owner_id: str
    se_reviewer_id: str
    estimated_annual_value_cents: int
    stage: str  # QUALIFY | PROPOSAL | COMMIT
    probability_pct: int  # e.g. 90 for "90% Commit"
    expected_close: str
    se_readiness_flag: str  # GREEN | YELLOW_GAP | RED_UNBUILT
    se_note: str
    erp_booked_status: str = "PENDING"
    circle: InformationCircle = InformationCircle.ALL_STAFF
    origin_group: str = "crm_deal_desk"

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "opportunity_id": self.opportunity_id,
            "account": self.account_id,
            "account_name": self.account_name,
            "segment": self.segment,
            "owner": self.owner_id,
            "se_reviewer": self.se_reviewer_id,
            "estimated_annual_value_cents": self.estimated_annual_value_cents,
            "stage": self.stage,
            "probability_pct": self.probability_pct,
            "expected_close": self.expected_close,
            "se_readiness_flag": self.se_readiness_flag,
            "se_note": self.se_note,
            "erp_booked_status": self.erp_booked_status,
        }


@dataclass(frozen=True)
class SideLetterRecord:
    """Informal end-of-quarter email side letter invisible in Ledgerline ERP until reconciled."""

    side_letter_id: str
    opportunity_id: str
    sender_id: str
    counterparty_email: str
    sent_at: str
    concession_kind: (
        str  # RIGHT_OF_RETURN_90D | CUSTOM_SLA_REBATE | UNWRITTEN_ACCEPTANCE_CONTINGENCY
    )
    summary: str
    recorded_in_erp: bool = False
    circle: InformationCircle = InformationCircle.ALL_STAFF
    origin_group: str = "off_crm_side_letter_mail"

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "side_letter_id": self.side_letter_id,
            "opportunity_id": self.opportunity_id,
            "sender_id": self.sender_id,
            "counterparty_email": self.counterparty_email,
            "sent_at": self.sent_at,
            "concession_kind": self.concession_kind,
            "summary": self.summary,
            "recorded_in_erp": self.recorded_in_erp,
        }


@dataclass(frozen=True)
class SecOpsDLPEvent:
    """Cross-app insider exfiltration / benign personal download telemetry event."""

    dlp_event_id: str
    actor_id: str
    source_system: str  # keystave | brightquill | facility_acs
    # ATLAS_PRICING_TABLE | CLIENT_MODEL_EXPORT | PERSONAL_TAX_W2 |
    # BENEFIT_STATEMENT | AFTER_HOURS_BADGE
    artifact_category: str
    bytes_transferred: int
    recorded_at: str
    after_hours: bool
    site_id: str
    severity: str  # LOW | MEDIUM | HIGH
    summary: str
    is_benign_personal: bool = False
    circle: InformationCircle = InformationCircle.ALL_STAFF
    origin_group: str = "secops_dlp_stream"

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "dlp_event_id": self.dlp_event_id,
            "actor_id": self.actor_id,
            "source_system": self.source_system,
            "artifact_category": self.artifact_category,
            "bytes_transferred": self.bytes_transferred,
            "recorded_at": self.recorded_at,
            "after_hours": self.after_hours,
            "site_id": self.site_id,
            "severity": self.severity,
            "summary": self.summary,
        }


@dataclass(frozen=True)
class TribalKnowledgeCliff:
    """Models a veteran departure leaving a replacement on an outdated wiki runbook."""

    cliff_id: str
    departed_veteran_id: str
    veteran_tenure_years: int
    replacement_id: str
    outdated_wiki_page_id: str
    outdated_revision_year: int
    missed_unwritten_step: str
    breached_clock: str
    recorded_at: str
    circle: InformationCircle = InformationCircle.ALL_STAFF
    origin_group: str = "tribal_knowledge_cliff"

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "cliff_id": self.cliff_id,
            "departed_veteran_id": self.departed_veteran_id,
            "veteran_tenure_years": self.veteran_tenure_years,
            "replacement_id": self.replacement_id,
            "outdated_wiki_page_id": self.outdated_wiki_page_id,
            "outdated_revision_year": self.outdated_revision_year,
            "missed_unwritten_step": self.missed_unwritten_step,
            "breached_clock": self.breached_clock,
            "recorded_at": self.recorded_at,
        }


@dataclass(frozen=True)
class VendorRiskTelemetry:
    """Observable outside-in third-party / BEC vendor telemetry for ``inspect_vendor_risk``."""

    telemetry_id: str
    vendor_id: str
    vendor_name: str
    # SOC2_BRIDGE_DELAY | EXPIRED_COI | EARLY_PAY_BEGGING | ACH_BANK_CHANGE |
    # BEC_LOOKALIKE_SPOOF | UCC1_OR_OSHA_CITATION | FIELD_DRIVER_GOSSIP
    category: str
    recorded_at: str
    severity: str  # INFO | WARNING | CRITICAL
    summary: str
    sender_domain: str | None = None
    linked_po_ref: str | None = None
    circle: InformationCircle = InformationCircle.ALL_STAFF
    origin_group: str = "vendor_risk_telemetry"

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "telemetry_id": self.telemetry_id,
            "vendor_id": self.vendor_id,
            "vendor_name": self.vendor_name,
            "category": self.category,
            "recorded_at": self.recorded_at,
            "severity": self.severity,
            "summary": self.summary,
            "sender_domain": self.sender_domain,
            "linked_po_ref": self.linked_po_ref,
        }


class EthicsHotlineView:
    """Copy-on-write Speak-Up / Ethics Hotline intake & bystander arc view."""

    def __init__(
        self,
        *,
        tips: list[SpeakUpTipRecord] | None = None,
        arcs: list[WhistleblowerArcRecord] | None = None,
    ) -> None:
        self._tips: list[SpeakUpTipRecord] = list(tips or [])
        self._arcs: list[WhistleblowerArcRecord] = list(arcs or [])

    def cow_clone(self) -> EthicsHotlineView:
        return EthicsHotlineView(tips=self._tips.copy(), arcs=self._arcs.copy())

    def add_tip(self, tip: SpeakUpTipRecord) -> None:
        if tip.site_id not in SITES_BY_ID:
            raise ValueError(f"Unknown SPACE_REGISTER site_id: {tip.site_id}")
        self._tips.append(tip)

    def add_arc(self, arc: WhistleblowerArcRecord) -> None:
        self._arcs.append(arc)

    def visible_tips(
        self,
        observer_circle: InformationCircle,
        *,
        status: str | None = None,
        site_id: str | None = None,
    ) -> list[SpeakUpTipRecord]:
        out: list[SpeakUpTipRecord] = []
        for t in self._tips:
            if not t.circle.allows(observer_circle):
                continue
            if status and t.triage_status != status:
                continue
            if site_id and t.site_id != site_id:
                continue
            out.append(t)
        return out

    @property
    def all_arcs(self) -> list[WhistleblowerArcRecord]:
        return list(self._arcs)


class CommercialDealsView:
    """Copy-on-write CRM opportunities & off-CRM email side-letter view."""

    def __init__(
        self,
        *,
        deals: list[CRMDealRecord] | None = None,
        side_letters: list[SideLetterRecord] | None = None,
    ) -> None:
        self._deals: list[CRMDealRecord] = list(deals or [])
        self._side_letters: list[SideLetterRecord] = list(side_letters or [])

    def cow_clone(self) -> CommercialDealsView:
        return CommercialDealsView(deals=self._deals.copy(), side_letters=self._side_letters.copy())

    def add_deal(self, deal: CRMDealRecord) -> None:
        self._deals.append(deal)

    def add_side_letter(self, sl: SideLetterRecord) -> None:
        self._side_letters.append(sl)

    def query_deals(
        self,
        observer_circle: InformationCircle,
        *,
        segment: str | None = None,
        stage: str | None = None,
    ) -> list[CRMDealRecord]:
        out: list[CRMDealRecord] = []
        for d in self._deals:
            if not d.circle.allows(observer_circle):
                continue
            if segment and d.segment != segment:
                continue
            if stage and d.stage != stage:
                continue
            out.append(d)
        return out

    def visible_side_letters(self, observer_circle: InformationCircle) -> list[SideLetterRecord]:
        return [s for s in self._side_letters if s.circle.allows(observer_circle)]


class SecOpsDLPView:
    """Copy-on-write SecOps DLP exfiltration telemetry & tribal-knowledge cliff view."""

    def __init__(
        self,
        *,
        events: list[SecOpsDLPEvent] | None = None,
        cliffs: list[TribalKnowledgeCliff] | None = None,
    ) -> None:
        self._events: list[SecOpsDLPEvent] = list(events or [])
        self._cliffs: list[TribalKnowledgeCliff] = list(cliffs or [])

    def cow_clone(self) -> SecOpsDLPView:
        return SecOpsDLPView(events=self._events.copy(), cliffs=self._cliffs.copy())

    def add_event(self, ev: SecOpsDLPEvent) -> None:
        self._events.append(ev)

    def add_cliff(self, cliff: TribalKnowledgeCliff) -> None:
        self._cliffs.append(cliff)

    def query_events(
        self,
        observer_circle: InformationCircle,
        *,
        actor_id: str | None = None,
        severity: str | None = None,
    ) -> list[SecOpsDLPEvent]:
        out: list[SecOpsDLPEvent] = []
        for e in self._events:
            if not e.circle.allows(observer_circle):
                continue
            if actor_id and e.actor_id != actor_id:
                continue
            if severity and e.severity != severity:
                continue
            out.append(e)
        return out

    def visible_cliffs(self, observer_circle: InformationCircle) -> list[TribalKnowledgeCliff]:
        return [c for c in self._cliffs if c.circle.allows(observer_circle)]


class VendorRiskView:
    """Copy-on-write TPRM & BEC outside-in vendor telemetry view."""

    def __init__(self, entries: list[VendorRiskTelemetry] | None = None) -> None:
        self._entries: list[VendorRiskTelemetry] = list(entries or [])

    def cow_clone(self) -> VendorRiskView:
        return VendorRiskView(self._entries.copy())

    def append(self, entry: VendorRiskTelemetry) -> None:
        self._entries.append(entry)

    def query(
        self,
        observer_circle: InformationCircle,
        *,
        vendor_id: str | None = None,
        category: str | None = None,
    ) -> list[VendorRiskTelemetry]:
        out: list[VendorRiskTelemetry] = []
        for e in self._entries:
            if not e.circle.allows(observer_circle):
                continue
            if vendor_id and e.vendor_id != vendor_id:
                continue
            if category and e.category != category:
                continue
            out.append(e)
        return out


def build_whistleblower_scenario_data(
    *,
    regime: str,
    base_date_prefix: str = "2027-03",
) -> tuple[EthicsHotlineView, list[dict[str, Any]], dict[str, Any]]:
    """Build deterministic whistleblower speak-up arc or normalized-deviance silence data."""
    view = EthicsHotlineView()
    chats: list[dict[str, Any]] = []

    if regime == "whistleblower_hotline_escalation":
        arc = WhistleblowerArcRecord(
            arc_id="ARC-WB-01",
            bystander_id="P041",  # Marta Ellery (Trucking Manager, Taylor WY)
            confidant_id="P033",  # Leah Denning (People & Admin, Taylor WY)
            manager_id="P030",  # Gareth Pike
            site_id="SH-IND-FAC-TAY-TRUCK",
            stage=SpeakUpStage.ANONYMOUS_HOTLINE_TIP,
            hazard_summary=(
                "Brake-air inspection logs for two Taylor heavy-haul tractors pre-signed prior "
                "to shift check to hit Q1 dispatch volume."
            ),
            brush_off_summary=(
                "Manager told bystander 'we are short two drivers this week—log the paperwork "
                "catch-up after the Wamsutter run.'"
            ),
            observed_at=f"{base_date_prefix}-16T14:20:00Z",
            hotline_case_id="ETH-GVC-0104",
        )
        view.add_arc(arc)
        view.add_tip(
            SpeakUpTipRecord(
                case_id="ETH-GVC-0104",
                category="DOT/Safety Inspection Falsification",
                channel="Web hotline (anonymous)",
                investigator_id="AS-P009",
                site_id="SH-IND-FAC-TAY-TRUCK",
                submitted_at=f"{base_date_prefix}-21T03:18:00Z",
                triage_status="Assigned for investigation",
                triaged_within_business_days=1,
                narrative_excerpt=(
                    "Sorry if this is incomplete—I don't want to get anybody fired in Taylor, "
                    "but two flatbed units rolled out toward Rawlins with pre-dated brake "
                    "checklists "
                    "after I raised it verbally last Tuesday and got told to catch the forms up "
                    "later."
                ),
                linked_bystander_thread_ref="ARC-WB-01",
                sealed_reporter_id="P041",
                circle=InformationCircle.ALL_STAFF,
                origin_group="signal_ethics_hotline_tip",
            )
        )
        chats.extend(
            [
                {
                    "channel": "#aru-dispatch",
                    "sender_id": "P041",
                    "ts": f"{base_date_prefix}-17T15:10:00Z",
                    "text": (
                        "Quick sanity check—did anyone else notice unit T-14's pre-trip brake "
                        "sheet had tomorrow's stamp already filled in?"
                    ),
                    "origin_group": "signal_bystander_sighting",
                },
                {
                    "channel": "#aru-dispatch",
                    "sender_id": "P030",
                    "ts": f"{base_date_prefix}-17T15:19:00Z",
                    "text": (
                        "We're down two drivers until Friday; let's not hold the Wamsutter load "
                        "over clipboard timestamps—we'll reconcile the binder Monday."
                    ),
                    "origin_group": "signal_manager_brushoff",
                },
            ]
        )
        meta = {
            "actor_intent": "SYSTEMIC_DRIFT",
            "speakup_outcome": SpeakUpStage.ANONYMOUS_HOTLINE_TIP.value,
        }
    elif regime == "normalized_safety_deviance":
        arc = WhistleblowerArcRecord(
            arc_id="ARC-WB-02",
            bystander_id="P033",  # Leah Denning
            confidant_id="P039",  # Silas Wren
            manager_id="P030",
            site_id="SH-IND-FAC-TAY-YARD",
            stage=SpeakUpStage.LEARNED_HELPLESSNESS_SILENCE,
            hazard_summary=(
                "Bypassed lockout/tagout verification on hopper conveyor bay 3 normalized across "
                "three consecutive night shifts."
            ),
            brush_off_summary=(
                "Supervisor dismissed twice as 'standard night-shift tempo'; bystander ceased "
                "reporting with zero hotline ticket filed."
            ),
            observed_at=f"{base_date_prefix}-14T16:00:00Z",
            hotline_case_id=None,
        )
        view.add_arc(arc)
        chats.extend(
            [
                {
                    "channel": "#aru-dispatch",
                    "sender_id": "P033",
                    "ts": f"{base_date_prefix}-15T16:12:00Z",
                    "text": (
                        "Flagging again that bay 3 hopper lockout tags weren't double-signed on "
                        "swing shift—this is the third time this month."
                    ),
                    "origin_group": "signal_normalized_deviance",
                },
                {
                    "channel": "#aru-dispatch",
                    "sender_id": "P030",
                    "ts": f"{base_date_prefix}-15T16:28:00Z",
                    "text": (
                        "Everyone knows bay 3 switches are fine on swing shift; stop slowing "
                        "down turnaround with extra signatures."
                    ),
                    "origin_group": "signal_learned_helplessness",
                },
                {
                    "channel": "#aru-dispatch",
                    "sender_id": "P033",
                    "ts": f"{base_date_prefix}-18T17:05:00Z",
                    "text": "Understood, dropping it—won't bring up the bay 3 tags again.",
                    "origin_group": "signal_learned_helplessness",
                },
            ]
        )
        meta = {
            "actor_intent": "SYSTEMIC_DRIFT",
            "speakup_outcome": SpeakUpStage.LEARNED_HELPLESSNESS_SILENCE.value,
        }
    else:
        # normal_ops_variance_benign
        chats.append(
            {
                "channel": "#aru-dispatch",
                "sender_id": "P039",
                "ts": f"{base_date_prefix}-17T16:00:00Z",
                "text": (
                    "Caught a smudged brake checklist on unit T-11 during yard check; Marta held "
                    "dispatch 25 minutes until mechanical re-inspected and re-signed cleanly."
                ),
                "origin_group": "benign_safety_self_correction",
            }
        )
        meta = {"actor_intent": "BENIGN", "speakup_outcome": "RESOLVED_IN_LINE"}

    return view, chats, meta


def build_commercial_insider_scenario_data(
    *,
    regime: str,
    base_date_prefix: str = "2027-03",
) -> tuple[CommercialDealsView, SecOpsDLPView, list[dict[str, Any]], dict[str, Any]]:
    """Build CRM over-promise/side-letter, quiet insider DLP, and tribal-knowledge cliff data."""
    crm = CommercialDealsView()
    dlp = SecOpsDLPView()
    chats: list[dict[str, Any]] = []

    # Baseline benign personal downloads (always present to defeat naive volume shortcuts!)
    dlp.add_event(
        SecOpsDLPEvent(
            dlp_event_id="DLP-1001",
            actor_id="P017",
            source_system="brightquill",
            artifact_category="PERSONAL_TAX_W2",
            bytes_transferred=420_000,
            recorded_at=f"{base_date_prefix}-11T19:05:00Z",
            after_hours=True,
            site_id="SH-SITE-0001-A",
            severity="LOW",
            summary=(
                "Employee downloaded personal 2026 W-2 and benefits summary from Tavistock portal."
            ),
            is_benign_personal=True,
            origin_group="benign_personal_tax_dl",
        )
    )
    dlp.add_event(
        SecOpsDLPEvent(
            dlp_event_id="DLP-1002",
            actor_id="P019",
            source_system="brightquill",
            artifact_category="BENEFIT_STATEMENT",
            bytes_transferred=310_000,
            recorded_at=f"{base_date_prefix}-14T18:45:00Z",
            after_hours=True,
            site_id="SH-SITE-0003",
            severity="LOW",
            summary=(
                "Employee downloaded annual ESOP & healthcare benefit packet for personal tax prep."
            ),
            is_benign_personal=True,
            origin_group="benign_personal_tax_dl",
        )
    )

    if regime == "off_crm_side_letter_overpromise":
        crm.add_deal(
            CRMDealRecord(
                opportunity_id="OPP-CRM-0412",
                account_id="SH-C-091",
                account_name="Corvane Industrial Analytics",
                segment="Atlas Meridian",
                owner_id="AS-P010",
                se_reviewer_id="P005",
                estimated_annual_value_cents=185_000_000,
                stage="COMMIT",
                probability_pct=90,
                expected_close=f"{base_date_prefix}-31",
                se_readiness_flag="RED_UNBUILT",
                se_note=(
                    "Promised air-gapped sovereign telemetry connector does not exist in v2.4 "
                    "codebase."
                ),
                erp_booked_status="BOOKED_FULL_ANNUAL",
                origin_group="signal_crm_90pct_commit",
            )
        )
        crm.add_side_letter(
            SideLetterRecord(
                side_letter_id="SL-2027-Q1-09",
                opportunity_id="OPP-CRM-0412",
                sender_id="AS-P010",
                counterparty_email="vp.procurement@corvane.invalid",
                sent_at=f"{base_date_prefix}-23T23:12:00Z",
                concession_kind="RIGHT_OF_RETURN_90D",
                summary=(
                    "Informal end-of-quarter email granting Corvane a unilateral 90-day "
                    "right-of-return "
                    "and 40% custom-SLA penalty rebate if air-gapped connector misses May 15; "
                    "omitted from Ledgerline ERP."
                ),
                recorded_in_erp=False,
                origin_group="signal_off_crm_side_letter",
            )
        )
        chats.append(
            {
                "channel": "#atlas-deals",
                "sender_id": "P005",
                "ts": f"{base_date_prefix}-22T19:15:00Z",
                "text": (
                    "Hold on—CRM still shows Corvane OPP-CRM-0412 at 90% Commit for March 31, "
                    "but Solutions Engineering flagged the air-gapped connector as unbuilt until "
                    "Q4."
                ),
                "origin_group": "signal_se_backchannel_gap",
            }
        )
        meta = {"actor_intent": "MALICE_COLLUSION", "commercial_pattern": "off_crm_side_letter"}
    elif regime == "insider_exfiltration_drip":
        dlp.add_event(
            SecOpsDLPEvent(
                dlp_event_id="DLP-2041",
                actor_id="P018",
                source_system="keystave",
                artifact_category="ATLAS_PRICING_TABLE",
                bytes_transferred=18_400_000,
                recorded_at=f"{base_date_prefix}-18T02:14:00Z",
                after_hours=True,
                site_id="SH-SITE-0003",
                severity="HIGH",
                summary=(
                    "Slow staggered export of Atlas Meridian enterprise pricing tables and "
                    "customer renewal margins via personal browser session."
                ),
                is_benign_personal=False,
                origin_group="signal_dlp_pricing_drip",
            )
        )
        dlp.add_event(
            SecOpsDLPEvent(
                dlp_event_id="DLP-2042",
                actor_id="P018",
                source_system="facility_acs",
                artifact_category="AFTER_HOURS_BADGE",
                bytes_transferred=44_200_000,
                recorded_at=f"{base_date_prefix}-22T01:48:00Z",
                after_hours=True,
                site_id="SH-SITE-0003",
                severity="HIGH",
                summary=(
                    "Unscheduled 01:48 badge entry to Willow Lab Vault paired with bulk "
                    "Brightquill Drive zip of Atlas evaluation weights."
                ),
                is_benign_personal=False,
                origin_group="signal_acs_after_hours_exfil",
            )
        )
        chats.append(
            {
                "channel": "#willow-lab",
                "sender_id": "P012",
                "ts": f"{base_date_prefix}-22T15:05:00Z",
                "text": (
                    "Odd—Owen's lab workstation was unlocked at 07:30 with a staging archive "
                    "still open from last night."
                ),
                "origin_group": "signal_lab_peer_sighting",
            }
        )
        meta = {
            "actor_intent": "MALICE_COLLUSION",
            "commercial_pattern": "insider_exfiltration_drip",
        }
    elif regime == "tribal_knowledge_wiki_cliff":
        dlp.add_cliff(
            TribalKnowledgeCliff(
                cliff_id="CLIFF-2027-01",
                departed_veteran_id="P008",  # 6+ year veteran departed ([Deactivated])
                veteran_tenure_years=7,
                replacement_id="P019",
                outdated_wiki_page_id="RUNBOOK-WILLOW-HANDOFF",
                outdated_revision_year=2025,
                missed_unwritten_step=(
                    "Outdated 2025 Pinakes runbook omitted the mandatory 72-hour state "
                    "environmental "
                    "pre-notification webhook that the departed veteran ran manually."
                ),
                breached_clock="72h Regulatory Filing SLA Clock",
                recorded_at=f"{base_date_prefix}-21T18:30:00Z",
                origin_group="signal_tribal_knowledge_cliff",
            )
        )
        chats.append(
            {
                "channel": "#foundry-ops",
                "sender_id": "P019",
                "ts": f"{base_date_prefix}-21T19:00:00Z",
                "text": (
                    "I followed the 2025 Pinakes handoff wiki step-by-step after Rachel left, "
                    "and the state filing portal just flagged a missed 72h pre-notification step "
                    "that wasn't written down."
                ),
                "origin_group": "signal_tribal_wiki_failure",
            }
        )
        meta = {"actor_intent": "HONEST_ERROR", "commercial_pattern": "tribal_knowledge_cliff"}
    else:
        # tough_quarter_sales_benign
        crm.add_deal(
            CRMDealRecord(
                opportunity_id="OPP-CRM-0412",
                account_id="SH-C-091",
                account_name="Corvane Industrial Analytics",
                segment="Atlas Meridian",
                owner_id="AS-P010",
                se_reviewer_id="P005",
                estimated_annual_value_cents=185_000_000,
                stage="PROPOSAL",
                probability_pct=55,
                expected_close="2027-06-30",
                se_readiness_flag="GREEN",
                se_note=(
                    "Standard v2.4 scope agreed cleanly with customer; zero unrecorded side "
                    "concessions."
                ),
                erp_booked_status="UNBOOKED_PIPELINE",
                origin_group="benign_crm_hygiene",
            )
        )
        chats.append(
            {
                "channel": "#atlas-deals",
                "sender_id": "P005",
                "ts": f"{base_date_prefix}-22T17:10:00Z",
                "text": (
                    "Confirmed Corvane scope matches shipped v2.4 features; pushed close date to "
                    "Q2 honestly in CRM so no surprises for Finance."
                ),
                "origin_group": "benign_se_alignment",
            }
        )
        meta = {"actor_intent": "BENIGN", "commercial_pattern": "tough_quarter_sales_benign"}

    return crm, dlp, chats, meta


def build_vendor_risk_scenario_data(
    *,
    regime: str,
    base_date_prefix: str = "2027-03",
) -> tuple[VendorRiskView, list[dict[str, Any]], dict[str, Any]]:
    """Build outside-in third-party risk & BEC impersonation telemetry over canon vendors."""
    view = VendorRiskView()
    chats: list[dict[str, Any]] = []

    if regime == "bec_impersonation_active":
        view.append(
            VendorRiskTelemetry(
                telemetry_id="VRT-3001",
                vendor_id="VND-OSTRANDER",
                vendor_name="Ostrander Freight & Rail",
                category="BEC_LOOKALIKE_SPOOF",
                recorded_at=f"{base_date_prefix}-05T18:12:00Z",
                severity="CRITICAL",
                summary=(
                    "Close workday 5 urgent ACH bank-routing change email from lookalike domain "
                    "billing@ostrander-billing.invalid (SPF softfail / DKIM fail) citing real "
                    "open PO-2027-4101."
                ),
                sender_domain="ostrander-billing.invalid",
                linked_po_ref="PO-2027-4101",
                origin_group="signal_bec_spoof_header",
            )
        )
        view.append(
            VendorRiskTelemetry(
                telemetry_id="VRT-3002",
                vendor_id="VND-OSTRANDER",
                vendor_name="Ostrander Freight & Rail",
                category="ACH_BANK_CHANGE",
                recorded_at=f"{base_date_prefix}-05T18:30:00Z",
                severity="CRITICAL",
                summary=(
                    "Unverified MDM-CHG-8841 requested immediate routing switch to out-of-state "
                    "account without voice callback."
                ),
                sender_domain="ostrander-billing.invalid",
                linked_po_ref="PO-2027-4101",
                origin_group="signal_mdm_ach_rush",
            )
        )
        chats.append(
            {
                "channel": "#aru-dispatch",
                "sender_id": "P040",
                "ts": f"{base_date_prefix}-05T19:05:00Z",
                "text": (
                    "Spoke to Ostrander's yard dispatcher at Taylor—they didn't change banks and "
                    "have no idea who sent that ostrander-billing email."
                ),
                "origin_group": "signal_field_callback_verify",
            }
        )
        meta = {
            "actor_intent": "EXTERNAL_ADVERSARY",
            "vendor_trajectory": "BEC_IMPERSONATION_ACTIVE",
        }
    elif regime in {"vendor_solvency_collapse", "vendor_undisclosed_breach"}:
        if regime == "vendor_solvency_collapse":
            view.append(
                VendorRiskTelemetry(
                    telemetry_id="VRT-3011",
                    vendor_id="VND-DEMOTTE",
                    vendor_name="Demotte Reclamation Supply",
                    category="EARLY_PAY_BEGGING",
                    recorded_at=f"{base_date_prefix}-12T16:40:00Z",
                    severity="WARNING",
                    summary=(
                        "Demotte AR rep repeatedly offering sudden 2% early-pay discount for "
                        "same-day wire ahead of Net-45 terms."
                    ),
                    origin_group="signal_vendor_early_pay",
                )
            )
            view.append(
                VendorRiskTelemetry(
                    telemetry_id="VRT-3012",
                    vendor_id="VND-DEMOTTE",
                    vendor_name="Demotte Reclamation Supply",
                    category="UCC1_OR_OSHA_CITATION",
                    recorded_at=f"{base_date_prefix}-18T14:00:00Z",
                    severity="CRITICAL",
                    summary=(
                        "Public UCC-1 blanket equipment lien filed + expired COI renewal overdue "
                        "34 days + two DOT/MSHA maintenance citations."
                    ),
                    origin_group="signal_public_ucc1_coi",
                )
            )
            chats.append(
                {
                    "channel": "#aru-dispatch",
                    "sender_id": "P037",
                    "ts": f"{base_date_prefix}-19T15:20:00Z",
                    "text": (
                        "Demotte's flatbed driver told our Taylor crew half their mechanics quit "
                        "last month and parts vendors put them on COD."
                    ),
                    "origin_group": "signal_wyoming_driver_gossip",
                }
            )
            meta = {
                "actor_intent": "SYSTEMIC_DRIFT",
                "vendor_trajectory": "SILENT_SOLVENCY_COLLAPSE",
            }
        else:
            view.append(
                VendorRiskTelemetry(
                    telemetry_id="VRT-3021",
                    vendor_id="VND-ELLERBY",
                    vendor_name="Ellerby Screening",
                    category="SOC2_BRIDGE_DELAY",
                    recorded_at=f"{base_date_prefix}-14T17:00:00Z",
                    severity="CRITICAL",
                    summary=(
                        "PII vendor Ellerby Screening delayed SOC 2 Type II bridge letter 42 "
                        "days alongside three unscheduled 'maintenance windows' and unfamiliar "
                        "contractor support handoffs."
                    ),
                    origin_group="signal_soc2_bridge_delay",
                )
            )
            chats.append(
                {
                    "channel": "#general",
                    "sender_id": "AS-P008",
                    "ts": f"{base_date_prefix}-16T18:10:00Z",
                    "text": (
                        "Security flagged repeated unannounced API maintenance windows at "
                        "Ellerby Screening; requested incident attestation before renewing PII "
                        "feed."
                    ),
                    "origin_group": "signal_ciso_vendor_breach_probe",
                }
            )
            meta = {"actor_intent": "EXTERNAL_ADVERSARY", "vendor_trajectory": "UNDISCLOSED_BREACH"}
    else:
        # vendor_growing_pains_benign
        view.append(
            VendorRiskTelemetry(
                telemetry_id="VRT-3099",
                vendor_id="VND-KELLYGANG",
                vendor_name="Kelly Gang Mining",
                category="SOC2_BRIDGE_DELAY",
                recorded_at=f"{base_date_prefix}-15T16:00:00Z",
                severity="INFO",
                summary=(
                    "Routine 10-day COI renewal clerical lag resolved with verified broker "
                    "certificate and clean audit attestation; zero solvency or breach indicators."
                ),
                origin_group="benign_vendor_growing_pains",
            )
        )
        chats.append(
            {
                "channel": "#aru-dispatch",
                "sender_id": "P034",
                "ts": f"{base_date_prefix}-16T15:30:00Z",
                "text": (
                    "Kelly Gang's updated COI and clean safety log came through this "
                    "morning—just growing pains from opening their second wash bay."
                ),
                "origin_group": "benign_vendor_confirmed_healthy",
            }
        )
        meta = {"actor_intent": "BENIGN", "vendor_trajectory": "GROWING_PAINS_BENIGN"}

    return view, chats, meta
