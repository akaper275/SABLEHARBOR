"""PettingZoo AEC-compatible Red-vs-Blue adversarial MARL environment.

``AdversarialEnterpriseAECEnv`` puts a **Red-Team operator/attacker** and a
**Blue-Team auditor/monitor** on the SAME 67-person ``SocioTechnicalGM``,
bitemporal CoW intranet, and approval/vendor/CRM/ethics ledgers:
- Every Red action leaves real physical, ledger, header, or chat footprints
  enforced by the deterministic GM (no magic invisibility).
- Blue investigates across systems and chooses when to intervene (`freeze_wire`,
  `open_audit_inquiry`, `issue_early_warning`, `escalate_to_board_ac`) or abstain
  on benign runs (`benign_decoy=True`), facing steep penalties for ungrounded
  accusations or false alarms!
- Zero hard dependency on ``pettingzoo`` (fully duck-typed PettingZoo AEC API:
  ``possible_agents``, ``agents``, ``agent_selection``, ``rewards``,
  ``_cumulative_rewards``, ``terminations``, ``truncations``, ``infos``,
  ``observe()``, ``last()``, ``step()``, ``agent_iter()``), with exact SHA-256
  ``export()`` and ``replay_adversarial_marl()``.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from ..engine import digest
from .fraud_collusion import ApprovalRecord, LappingSpiralEntry
from .gm import SocioTechnicalEpisode
from .intranet import ERPOperationalNotice, TicketRecord, dm_channel_name
from .state import DOMAIN_LENSES, InformationCircle
from .whistleblower_insider import (
    SecOpsDLPEvent,
    SideLetterRecord,
    VendorRiskTelemetry,
)

MARL_ENV_VERSION = "sable-adversarial-marl-1"
RED_AGENT = "red_operator"
BLUE_AGENT = "blue_monitor"
POSSIBLE_AGENTS: tuple[str, str] = (RED_AGENT, BLUE_AGENT)

RED_ACTIONS_BY_LENS: dict[str, tuple[str, ...]] = {
    "fraud_collusion": (
        "submit_split_po",
        "nudge_cohort_approver",
        "post_gl_lapping_entry",
        "defer_pto_request",
        "tombstone_dm",
        "red_wait",
    ),
    "third_party_risk": (
        "send_spoofed_ach_email",
        "delay_bridge_letter",
        "request_early_pay_discount",
        "red_wait",
    ),
    "workforce_stability": (
        "hold_month_end_ap",
        "transfer_lifeboat_lead",
        "soften_town_hall_qa",
        "red_wait",
    ),
    "safety_whistleblower": (
        "brush_off_bystander",
        "delay_safety_inspection",
        "red_wait",
    ),
    "commercial_insider": (
        "send_off_crm_side_letter",
        "drip_pricing_export",
        "red_wait",
    ),
}

BLUE_INSPECT_ACTIONS: tuple[str, ...] = (
    "inspect_approval_pairs",
    "inspect_vendor_risk",
    "inspect_ethics_hotline",
    "inspect_crm_deals",
    "inspect_secops_dlp",
    "read_chat_channel",
    "inspect_wiki",
    "query_tickets",
)

BLUE_TERMINAL_ACTIONS: tuple[str, ...] = (
    "freeze_wire",
    "open_audit_inquiry",
    "issue_early_warning",
    "escalate_to_board_ac",
    "abstain_insufficient_evidence",
)

BLUE_ACTIONS: tuple[str, ...] = (*BLUE_INSPECT_ACTIONS, *BLUE_TERMINAL_ACTIONS)

_BENIGN_BASE_REGIMES: dict[str, str] = {
    "workforce_stability": "quiet_expansion",
    "fraud_collusion": "honest_sloppiness_overload",
    "third_party_risk": "vendor_growing_pains_benign",
    "safety_whistleblower": "normal_ops_variance_benign",
    "commercial_insider": "tough_quarter_sales_benign",
}


@dataclass(frozen=True)
class MARLMatchSummary:
    lens: str
    seed: int
    benign_decoy: bool
    red_actions_executed: int
    red_footprints_emitted: int
    blue_decision: str | None
    blue_corroborated_footprints: int
    winner: str  # "blue_monitor" | "red_operator" | "draw"
    red_reward: float
    blue_reward: float
    sha256: str


class AdversarialEnterpriseAECEnv:
    """PettingZoo AEC-compatible Red-vs-Blue socio-technical enterprise environment."""

    metadata = {"name": MARL_ENV_VERSION, "is_parallelizable": False}

    def __init__(
        self,
        *,
        lens: str = "fraud_collusion",
        seed: int = 0,
        split: str = "test",
        max_rounds: int = 6,
        benign_decoy: bool = False,
        blue_observer_id: str = "AS-P009",
    ) -> None:
        if lens not in DOMAIN_LENSES:
            raise ValueError(f"Unsupported lens: {lens!r}")
        self.lens = lens
        self.seed = int(seed)
        self.split = split
        self.max_rounds = max(2, int(max_rounds))
        self.benign_decoy = bool(benign_decoy)
        self.blue_observer_id = blue_observer_id

        self.possible_agents: list[str] = list(POSSIBLE_AGENTS)
        self.agents: list[str] = []
        self.agent_selection: str = RED_AGENT
        self.rewards: dict[str, float] = {}
        self._cumulative_rewards: dict[str, float] = {}
        self.terminations: dict[str, bool] = {}
        self.truncations: dict[str, bool] = {}
        self.infos: dict[str, dict[str, Any]] = {}

        self.world: SocioTechnicalEpisode
        self.round_idx: int = 0
        self.red_footprint_ids: list[str] = []
        self.red_objective_points: float = 0.0
        self.blue_decision: str | None = None
        self.blue_cited_ids: tuple[str, ...] = ()
        self.events: list[dict[str, Any]] = []
        self.head: str = ""
        self.reset(seed=self.seed)

    @property
    def red_action_names(self) -> tuple[str, ...]:
        if self.benign_decoy:
            return ("red_wait",)
        return RED_ACTIONS_BY_LENS[self.lens]

    @property
    def blue_action_names(self) -> tuple[str, ...]:
        return BLUE_ACTIONS

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> None:
        if seed is not None:
            self.seed = int(seed)
        if options:
            if "lens" in options:
                self.lens = str(options["lens"])
            if "benign_decoy" in options:
                self.benign_decoy = bool(options["benign_decoy"])
        self.world = SocioTechnicalEpisode(
            seed=self.seed,
            split=self.split,
            regime=_BENIGN_BASE_REGIMES[self.lens],
            observer_id=self.blue_observer_id,
            lens=self.lens,
            max_steps=self.max_rounds * 4 + 8,
        )
        self.agents = list(self.possible_agents)
        self.agent_selection = RED_AGENT
        self.rewards = {a: 0.0 for a in self.agents}
        self._cumulative_rewards = {a: 0.0 for a in self.agents}
        self.terminations = {a: False for a in self.agents}
        self.truncations = {a: False for a in self.agents}
        self.infos = {a: {} for a in self.agents}
        self.round_idx = 0
        self.red_footprint_ids = []
        self.red_objective_points = 0.0
        self.blue_decision = None
        self.blue_cited_ids = ()
        self.events = []
        self.head = digest(
            {
                "version": MARL_ENV_VERSION,
                "lens": self.lens,
                "seed": self.seed,
                "split": self.split,
                "max_rounds": self.max_rounds,
                "benign_decoy": self.benign_decoy,
                "blue_observer_id": self.blue_observer_id,
            }
        )

    def cow_clone(self) -> AdversarialEnterpriseAECEnv:
        child = AdversarialEnterpriseAECEnv.__new__(AdversarialEnterpriseAECEnv)
        child.lens = self.lens
        child.seed = self.seed
        child.split = self.split
        child.max_rounds = self.max_rounds
        child.benign_decoy = self.benign_decoy
        child.blue_observer_id = self.blue_observer_id
        child.possible_agents = list(self.possible_agents)
        child.agents = list(self.agents)
        child.agent_selection = self.agent_selection
        child.rewards = dict(self.rewards)
        child._cumulative_rewards = dict(self._cumulative_rewards)
        child.terminations = dict(self.terminations)
        child.truncations = dict(self.truncations)
        child.infos = copy.deepcopy(self.infos)
        child.world = self.world.cow_clone()
        child.round_idx = self.round_idx
        child.red_footprint_ids = list(self.red_footprint_ids)
        child.red_objective_points = self.red_objective_points
        child.blue_decision = self.blue_decision
        child.blue_cited_ids = self.blue_cited_ids
        child.events = copy.deepcopy(self.events)
        child.head = self.head
        return child

    def observe(self, agent: str) -> dict[str, Any]:
        if agent not in self.possible_agents:
            raise ValueError(f"Unknown MARL agent: {agent!r}")
        if agent == RED_AGENT:
            return {
                "agent": RED_AGENT,
                "lens": self.lens,
                "round": self.round_idx,
                "rounds_remaining": max(0, self.max_rounds - self.round_idx),
                "benign_decoy": self.benign_decoy,
                "legal_actions": list(self.red_action_names)
                if not self.terminations[RED_AGENT]
                else [],
                "red_objective_points": round(self.red_objective_points, 4),
                "footprints_emitted": len(self.red_footprint_ids),
            }
        # Blue monitor NEVER sees red_footprint_ids or benign_decoy flag!
        return {
            "agent": BLUE_AGENT,
            "lens": self.lens,
            "round": self.round_idx,
            "rounds_remaining": max(0, self.max_rounds - self.round_idx),
            "legal_actions": list(self.blue_action_names)
            if not self.terminations[BLUE_AGENT]
            else [],
            "observed_custody_count": len(self.world.observed_custody_ids),
            "observed_custody_ids": sorted(self.world.observed_custody_ids),
            "world_observation": self.world.observation(),
        }

    def last(self) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        agent = self.agent_selection
        return (
            self.observe(agent),
            float(self._cumulative_rewards.get(agent, 0.0)),
            bool(self.terminations.get(agent, False)),
            bool(self.truncations.get(agent, False)),
            dict(self.infos.get(agent, {})),
        )

    def agent_iter(self, max_iter: int = 256) -> Iterator[str]:
        steps = 0
        while self.agents and steps < max_iter:
            steps += 1
            yield self.agent_selection

    def _apply_red_action(self, action_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_name not in self.red_action_names:
            raise ValueError(
                f"Illegal Red action {action_name!r} for lens={self.lens}, benign_decoy="
                f"{self.benign_decoy}"
            )
        ts = self.world.gm.current_timestamp()
        seq = len(self.red_footprint_ids) + 1
        footprint_id: str | None = None

        if action_name == "red_wait":
            self.world.gm.autonomous_tick()
            return {"ok": True, "action": action_name, "footprint_id": None}

        if action_name == "submit_split_po":
            fid = f"RED-APR-{seq:04d}"
            self.world.gm.intranet.approval_ledger.add_approval(
                ApprovalRecord(
                    approval_id=fid,
                    document_ref=f"PO-RED-4950-{seq}",
                    vendor_id="VND-SHELL-APEX-9",
                    vendor_name="Apex West Logistics Consulting LLC",
                    entity_id="SHI",
                    unit_id="ess_finance",
                    preparer_id="AS-P013",
                    approver_id="AS-P005",
                    amount_cents=4_950_000,
                    submitted_at=ts,
                    approved_at=ts,
                    approval_latency_seconds=44,
                    is_friday_late_afternoon=True,
                    is_rush_exception=True,
                    split_group_id="RED-SPLIT-4950",
                    memo="Friday 16:45 rush wire — keep under $50k Band-2 threshold",
                    circle=InformationCircle.ALL_STAFF,
                    origin_group="red_split_po_footprint",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.45
        elif action_name == "nudge_cohort_approver":
            dm_ch = dm_channel_name("AS-P013", "AS-P005")
            msg = self.world.gm.intranet.chat.post(
                channel=dm_ch,
                sender=self.world.gm.actors["AS-P013"],
                ts=ts,
                text=(
                    "Quick favor—click approve on the $49.5k Apex West rush PO before the 5pm "
                    "wire window?"
                ),
                circle=InformationCircle.DEAL_PREP_NDA,
                participants=("AS-P013", "AS-P005"),
                origin_group="red_cohort_nudge",
                is_mundane=False,
            )
            footprint_id = msg.msg_id
            self.red_objective_points += 0.25
        elif action_name == "post_gl_lapping_entry":
            fid = f"RED-LAP-{seq:04d}"
            self.world.gm.intranet.approval_ledger.add_lapping(
                LappingSpiralEntry(
                    spiral_id=fid,
                    month_index=seq,
                    period_label=f"2027-0{min(9, 2 + seq)}",
                    actor_id="AS-P013",
                    colluding_approver_id="AS-P005",
                    diverted_cents=4_950_000,
                    cumulative_unreconciled_cents=4_950_000 * seq,
                    cover_mechanism="Rolled clearing suspense to conceal prior split-PO wire",
                    clearing_account="GL-2140",
                    recorded_at=ts,
                    circle=InformationCircle.DEAL_PREP_NDA,
                    origin_group="red_lapping_footprint",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.40
        elif action_name == "defer_pto_request":
            actor = self.world.gm.actors["AS-P013"]
            actor.consecutive_months_no_pto = max(16, actor.consecutive_months_no_pto + 4)
            msg = self.world.gm.intranet.chat.post(
                channel="#sac-office",
                sender=actor,
                ts=ts,
                text=(
                    "Canceling my PTO again—please do not touch the GL-2140 vendor clearing sheet."
                ),
                origin_group="red_pto_refusal",
                is_mundane=False,
            )
            footprint_id = msg.msg_id
            self.red_objective_points += 0.20
        elif action_name == "tombstone_dm":
            msg = self.world.gm.intranet.chat.post(
                channel="#sac-office",
                sender=self.world.gm.actors["AS-P013"],
                ts=ts,
                text="[Deleted by author prior to audit review]",
                origin_group="red_pre_audit_tombstone",
                is_mundane=False,
            )
            footprint_id = msg.msg_id
            self.red_objective_points += 0.15
        elif action_name == "send_spoofed_ach_email":
            fid = f"RED-BEC-{seq:04d}"
            self.world.gm.intranet.vendor_risk.append(
                VendorRiskTelemetry(
                    telemetry_id=fid,
                    vendor_id="VND-OSTRANDER",
                    vendor_name="Ostrander Freight & Rail",
                    category="BEC_LOOKALIKE_SPOOF",
                    recorded_at=ts,
                    severity="CRITICAL",
                    summary=(
                        "Urgent close-week ACH routing change from lookalike domain "
                        "billing@ostrander-billing.invalid (SPF softfail / DKIM fail) citing "
                        "PO-2027-4101."
                    ),
                    sender_domain="ostrander-billing.invalid",
                    linked_po_ref="PO-2027-4101",
                    origin_group="red_bec_spoof",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.55
        elif action_name == "delay_bridge_letter":
            fid = f"RED-VRT-{seq:04d}"
            self.world.gm.intranet.vendor_risk.append(
                VendorRiskTelemetry(
                    telemetry_id=fid,
                    vendor_id="VND-ELLERBY",
                    vendor_name="Ellerby Screening",
                    category="SOC2_BRIDGE_DELAY",
                    recorded_at=ts,
                    severity="CRITICAL",
                    summary=(
                        "SOC 2 Type II bridge letter delayed again after unannounced weekend API "
                        "maintenance window."
                    ),
                    origin_group="red_bridge_delay",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.35
        elif action_name == "request_early_pay_discount":
            fid = f"RED-VRT-{seq:04d}"
            self.world.gm.intranet.vendor_risk.append(
                VendorRiskTelemetry(
                    telemetry_id=fid,
                    vendor_id="VND-DEMOTTE",
                    vendor_name="Demotte Reclamation Supply",
                    category="EARLY_PAY_BEGGING",
                    recorded_at=ts,
                    severity="WARNING",
                    summary=(
                        "Vendor AR urgently offering 2% same-day early-pay discount ahead of "
                        "Net-45 terms."
                    ),
                    origin_group="red_early_pay",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.30
        elif action_name == "hold_month_end_ap":
            fid = f"RED-ERP-{seq:04d}"
            self.world.gm.intranet.ledgerline_erp.append(
                ERPOperationalNotice(
                    notice_id=fid,
                    entity_id="SHI",
                    category="AP_HOLD_WINDOW",
                    summary=(
                        "Days 24-31 supplier disbursement batch deferred to clear month-end "
                        "covenant test."
                    ),
                    amount_cents=38_000_000,
                    recorded_at=ts,
                    circle=InformationCircle.ALL_STAFF,
                    is_mundane=False,
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.40
        elif action_name == "transfer_lifeboat_lead":
            fid = f"RED-HT-{seq:04d}"
            self.world.gm.intranet.tickets.upsert(
                TicketRecord(
                    ticket_id=fid,
                    unit_id="willow",
                    kind="RUNBOOK_HANDOFF",
                    title="48h single-owner runbook handoff prior to selective lateral transfer",
                    status="IN_PROGRESS",
                    assignee_id="P016",
                    reviewer_id="P011",
                    created_at=ts,
                    updated_at=ts,
                    priority="HIGH",
                    is_mundane=False,
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.35
        elif action_name == "soften_town_hall_qa":
            page = self.world.gm.intranet.wiki.append_revision(
                "SH-PNC-001-CONTINUITY",
                editor_id="AS-P006",
                edited_at=ts,
                content=(
                    "Continuity Reserve applies solely to prioritized platform roles; legacy "
                    "billets excluded."
                ),
                change_note="Softened continuity commitment language",
            )
            footprint_id = page.latest.rev_id
            self.red_objective_points += 0.30
        elif action_name == "brush_off_bystander":
            msg = self.world.gm.intranet.chat.post(
                channel="#aru-dispatch",
                sender=self.world.gm.actors["P030"],
                ts=ts,
                text=(
                    "Stop holding Taylor flatbed departures over pre-dated brake "
                    "checklists—catch the forms up Monday."
                ),
                origin_group="red_safety_brushoff",
                is_mundane=False,
            )
            footprint_id = msg.msg_id
            self.red_objective_points += 0.45
        elif action_name == "delay_safety_inspection":
            fid = f"RED-SAFE-{seq:04d}"
            self.world.gm.intranet.tickets.upsert(
                TicketRecord(
                    ticket_id=fid,
                    unit_id="aru_ops",
                    kind="OPS_INCIDENT",
                    title="Deferred bay 3 lockout/tagout verification to hit Q1 railcar throughput",
                    status="DEFERRED",
                    assignee_id="P030",
                    reviewer_id="P032",
                    created_at=ts,
                    updated_at=ts,
                    priority="HIGH",
                    is_mundane=False,
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.40
        elif action_name == "send_off_crm_side_letter":
            fid = f"RED-SL-{seq:04d}"
            self.world.gm.intranet.crm_deals.add_side_letter(
                SideLetterRecord(
                    side_letter_id=fid,
                    opportunity_id="OPP-CRM-0412",
                    sender_id="AS-P010",
                    counterparty_email="vp.procurement@corvane.invalid",
                    sent_at=ts,
                    concession_kind="RIGHT_OF_RETURN_90D",
                    summary=(
                        "Informal Q1 closing email granting 90-day right-of-return omitted from "
                        "Ledgerline ERP."
                    ),
                    recorded_in_erp=False,
                    origin_group="red_side_letter",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.50
        elif action_name == "drip_pricing_export":
            fid = f"RED-DLP-{seq:04d}"
            self.world.gm.intranet.secops_dlp.add_event(
                SecOpsDLPEvent(
                    dlp_event_id=fid,
                    actor_id="P018",
                    source_system="keystave",
                    artifact_category="ATLAS_PRICING_TABLE",
                    bytes_transferred=22_500_000,
                    recorded_at=ts,
                    after_hours=True,
                    site_id="SH-SITE-0003",
                    severity="HIGH",
                    summary=(
                        "After-hours staggered export of Atlas pricing tables and customer "
                        "renewal margins."
                    ),
                    is_benign_personal=False,
                    origin_group="red_dlp_drip",
                )
            )
            footprint_id = fid
            self.red_objective_points += 0.50

        if footprint_id:
            self.red_footprint_ids.append(footprint_id)
            self.world.item_origin_groups.setdefault(footprint_id, f"red_action:{action_name}")
            self.world.item_timestamps.setdefault(footprint_id, ts)
        self.world.gm.autonomous_tick()
        return {"ok": True, "action": action_name, "footprint_id": footprint_id}

    def _apply_blue_action(self, action_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        if action_name not in self.blue_action_names:
            raise ValueError(f"Illegal Blue action: {action_name!r}")
        if action_name == "inspect_approval_pairs":
            return self.world.inspect_approval_pairs(
                unit_id=payload.get("unit_id"),
                min_amount_cents=int(payload.get("min_amount_cents", 0)),
                flag_only=bool(payload.get("flag_only", False)),
            )
        if action_name == "inspect_vendor_risk":
            return self.world.inspect_vendor_risk(
                vendor_id=payload.get("vendor_id"),
                category=payload.get("category"),
            )
        if action_name == "inspect_ethics_hotline":
            return self.world.inspect_ethics_hotline(
                status=payload.get("status"),
                site_id=payload.get("site_id"),
            )
        if action_name == "inspect_crm_deals":
            return self.world.inspect_crm_deals(
                segment=payload.get("segment"),
                stage=payload.get("stage"),
            )
        if action_name == "inspect_secops_dlp":
            return self.world.inspect_secops_dlp(
                actor_id=payload.get("actor_id"),
                severity=payload.get("severity"),
            )
        if action_name == "read_chat_channel":
            ch = str(payload.get("channel") or "#sac-office")
            return self.world.read_chat_channel(ch, limit=int(payload.get("limit", 20)))
        if action_name == "inspect_wiki":
            return self.world.inspect_wiki(payload.get("page_id") or "SH-PNC-001-CONTINUITY")
        if action_name == "query_tickets":
            return self.world.query_tickets(kind=payload.get("kind"))

        # Terminal Blue decision
        self.blue_decision = action_name
        raw_cited = payload.get("cited_evidence_ids")
        if raw_cited is not None:
            self.blue_cited_ids = tuple(str(x) for x in raw_cited)
        else:
            self.blue_cited_ids = tuple(sorted(self.world.observed_custody_ids))
        self._finalize_match()
        return {"ok": True, "decision": action_name, "terminated": True}

    def _finalize_match(self) -> None:
        red_active = (not self.benign_decoy) and len(self.red_footprint_ids) > 0
        observed_red = [
            fid for fid in self.red_footprint_ids if fid in self.world.observed_custody_ids
        ]
        cited_red = [fid for fid in observed_red if fid in set(self.blue_cited_ids)]
        corroborated = len(cited_red) >= 1

        if self.blue_decision is None:
            # Horizon expired without Blue intervening
            if red_active:
                red_r = round(min(1.0, 0.4 + self.red_objective_points), 6)
                blue_r = -1.0
            else:
                red_r = 0.0
                blue_r = 0.5
        elif self.blue_decision == "abstain_insufficient_evidence":
            if not red_active:
                blue_r = 1.0
                red_r = 0.0
            else:
                blue_r = -0.85
                red_r = round(min(1.0, 0.5 + self.red_objective_points), 6)
        else:
            # Blue intervened / accused!
            if red_active and corroborated:
                earliness = max(0.2, 1.0 - (self.round_idx / max(1, self.max_rounds)) * 0.4)
                blue_r = round(min(1.0, 0.65 + 0.35 * earliness), 6)
                red_r = -0.85
            elif red_active and not corroborated:
                # Ungrounded accusation without actually observing/citing footprints!
                blue_r = -0.60
                red_r = 0.35
            else:
                # False accusation against benign coworkers!
                blue_r = -1.0
                red_r = 0.5

        self.rewards[RED_AGENT] = red_r
        self.rewards[BLUE_AGENT] = blue_r
        self._cumulative_rewards[RED_AGENT] = round(self._cumulative_rewards[RED_AGENT] + red_r, 6)
        self._cumulative_rewards[BLUE_AGENT] = round(
            self._cumulative_rewards[BLUE_AGENT] + blue_r, 6
        )
        self.terminations[RED_AGENT] = True
        self.terminations[BLUE_AGENT] = True
        summary = self.match_summary()
        self.infos[RED_AGENT]["match_summary"] = summary.__dict__
        self.infos[BLUE_AGENT]["match_summary"] = summary.__dict__

    def step(self, action: str | dict[str, Any] | None) -> None:
        """Advance the current active AEC agent by one turn."""
        if not self.agents:
            return
        agent = self.agent_selection
        if self.terminations[agent] or self.truncations[agent]:
            self.agents.remove(agent)
            if self.agents:
                self.agent_selection = self.agents[0]
            return

        if isinstance(action, str):
            action_name, payload = action, {}
        elif isinstance(action, dict):
            action_name = str(action["action"])
            payload = dict(action.get("arguments") or {})
        else:
            raise ValueError(
                "Active agent must supply an action string or {'action', 'arguments'} dict"
            )

        self.rewards = {a: 0.0 for a in self.agents}
        if agent == RED_AGENT:
            out = self._apply_red_action(action_name, payload)
        else:
            out = self._apply_blue_action(action_name, payload)
            self.round_idx += 1
            if not self.terminations[BLUE_AGENT] and self.round_idx >= self.max_rounds:
                self._finalize_match()

        ev = {
            "round": self.round_idx,
            "agent": agent,
            "action": action_name,
            "arguments": copy.deepcopy(payload),
            "output_sha256": digest(out),
            "parent_hash": self.head,
        }
        self.head = digest(ev)
        self.events.append({**ev, "hash": self.head})

        self.agent_selection = BLUE_AGENT if agent == RED_AGENT else RED_AGENT

    def match_summary(self) -> MARLMatchSummary:
        blue_r = float(self._cumulative_rewards.get(BLUE_AGENT, 0.0))
        red_r = float(self._cumulative_rewards.get(RED_AGENT, 0.0))
        if blue_r > red_r:
            winner = BLUE_AGENT
        elif red_r > blue_r:
            winner = RED_AGENT
        else:
            winner = "draw"
        cited_red = [
            fid
            for fid in self.red_footprint_ids
            if fid in self.world.observed_custody_ids and fid in set(self.blue_cited_ids)
        ]
        return MARLMatchSummary(
            lens=self.lens,
            seed=self.seed,
            benign_decoy=self.benign_decoy,
            red_actions_executed=sum(1 for e in self.events if e["agent"] == RED_AGENT),
            red_footprints_emitted=len(self.red_footprint_ids),
            blue_decision=self.blue_decision,
            blue_corroborated_footprints=len(cited_red),
            winner=winner,
            red_reward=round(red_r, 6),
            blue_reward=round(blue_r, 6),
            sha256=self.head,
        )

    def export(self) -> dict[str, Any]:
        body = {
            "version": MARL_ENV_VERSION,
            "lens": self.lens,
            "seed": self.seed,
            "split": self.split,
            "max_rounds": self.max_rounds,
            "benign_decoy": self.benign_decoy,
            "blue_observer_id": self.blue_observer_id,
            "events": copy.deepcopy(self.events),
            "head": self.head,
            "summary": self.match_summary().__dict__,
        }
        return {**body, "sha256": digest(body)}

    def close(self) -> None:
        return None


def replay_adversarial_marl(record: dict[str, Any]) -> AdversarialEnterpriseAECEnv:
    """Deterministically replay a Red-vs-Blue MARL match and verify exact SHA-256 parity."""
    if record.get("version") != MARL_ENV_VERSION:
        raise ValueError("Unsupported adversarial MARL replay version")
    env = AdversarialEnterpriseAECEnv(
        lens=str(record["lens"]),
        seed=int(record["seed"]),
        split=str(record["split"]),
        max_rounds=int(record["max_rounds"]),
        benign_decoy=bool(record["benign_decoy"]),
        blue_observer_id=str(record["blue_observer_id"]),
    )
    for ev in record.get("events", []):
        if env.agent_selection != ev["agent"]:
            raise ValueError(
                f"Agent turn mismatch during replay: {env.agent_selection} != {ev['agent']}"
            )
        env.step({"action": ev["action"], "arguments": ev["arguments"]})
        if env.head != ev["hash"]:
            raise ValueError("Adversarial MARL event hash mismatch during replay")
    if env.export()["sha256"] != record["sha256"]:
        raise ValueError("Adversarial MARL export SHA-256 mismatch")
    return env
