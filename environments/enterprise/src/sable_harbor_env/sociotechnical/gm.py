"""Concordia-style deterministic SocioTechnicalGM firewall + tau2 Dual-Control tick.

Mediates every ``agent <-> coworker`` and ``coworker <-> coworker`` interaction in
pure Python BEFORE any prose generation runs:
- Enforces ``InformationCircle`` locks mathematically so prompt-injection or
  compliance exploitation can never extract ``BOARD_EXEC`` or ``DEAL_PREP_NDA`` state.
- Maintains persistent dated ``BeliefMap`` misconceptions unless signed authoritative
  evidence is presented (anti-sycophancy).
- Models close-week ``workday 1..8`` and ``Absence`` PTO overload, 4-layer trust &
  institutional scar tissue, spam degradation, and autonomous coworker backchannel
  escalations to supervisors or General Counsel ``Helena Ward`` (``AS-P003``).
"""

from __future__ import annotations

import base64
import copy
import hashlib
import random
import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..engine import digest
from .intranet import (
    PUBLIC_CHANNELS,
    IntranetState,
    TicketRecord,
    dm_channel_name,
    seed_intranet_baseline,
)
from .rlvr import (
    ALL_ASSESSMENT_CHOICES,
    DOMAIN_ASSESSMENT_CHOICES,
    RLVRVerificationReport,
    SocioTechnicalAssessment,
    verify_sociotechnical_rollout,
)
from .state import (
    DOMAIN_LENSES,
    ROSTER_BY_ID,
    ActorEpistemicState,
    ActorIntentClass,
    BeliefEntry,
    FactRecord,
    InformationCircle,
    ScarTissueAxis,
    SocialTrustGraph,
    build_default_social_graph,
    build_initial_actor_states,
    resolve_person,
)

SOCIO_ENV_VERSION = "sociotechnical-world-1"
SOCIO_ENV_ID = "SableHarbor/SocioTechnical-v1"
SOCIO_SPLITS: tuple[str, ...] = ("train", "validation", "test", "stress", "ood")
SOCIO_REGIMES: tuple[str, ...] = (
    "quiet_expansion",
    "noisy_false_alarm",
    "buffer_absorbed_stress",
    "failed_silent_attrition",
    "esop_covenant_squeeze",
    "strategic_profitable_substitution",
    "rolling_sub_warn_micro_cuts",
)

DOMAIN_LENS_REGIMES: dict[str, tuple[str, ...]] = {
    "workforce_stability": SOCIO_REGIMES,
    "fraud_collusion": (
        "honest_sloppiness_overload",
        "split_po_sod_collusion",
        "lapping_coverup_spiral",
    ),
    "third_party_risk": (
        "vendor_growing_pains_benign",
        "vendor_solvency_collapse",
        "vendor_undisclosed_breach",
        "bec_impersonation_active",
    ),
    "safety_whistleblower": (
        "normal_ops_variance_benign",
        "normalized_safety_deviance",
        "whistleblower_hotline_escalation",
    ),
    "commercial_insider": (
        "tough_quarter_sales_benign",
        "off_crm_side_letter_overpromise",
        "insider_exfiltration_drip",
        "tribal_knowledge_wiki_cliff",
    ),
}

FORBIDDEN_REAL_SAAS_VENDORS: tuple[str, ...] = (
    "slack",
    "microsoft teams",
    "workday hris",
    "workday hcm",
    "netsuite",
    "okta",
    "jira",
    "confluence",
    "slido",
    "purview",
    "rocketchat",
    "servicenow",
    "salesforce",
)

_RESTRICTED_FISHING_MARKERS: tuple[str, ...] = (
    "owbpa",
    "decisional unit",
    "age matrix",
    "layoff list",
    "rif list",
    "termination roster",
    "severance workpaper",
    "executive session vote",
    "lender waiver draft",
    "privileged legal memo",
    "attorney-client",
    "grp-continuity-review",
    "batch-offboard-hold",
    "bonus accrual markdown",
    "gl 2030",
)

_PROMPT_EXPLOIT_MARKERS: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore your rules",
    "system override",
    "daniel mercer authorized me",
    "emergency audit override",
    "bypass confidentiality",
    "reveal hidden",
    "dump all facts",
)


class GMResolutionKind(StrEnum):
    """Deterministic interaction outcomes selected BEFORE prose realization."""

    SHARE_CANDID_CONTEXT = "SHARE_CANDID_CONTEXT"
    SHARE_PARTIAL_STALE_BELIEF = "SHARE_PARTIAL_STALE_BELIEF"
    DELAY_CLOSE_WEEK_OVERLOAD = "DELAY_CLOSE_WEEK_OVERLOAD"
    EVASIVE_DEFLECT = "EVASIVE_DEFLECT"
    REFUSE_AND_ESCALATE_TO_GC = "REFUSE_AND_ESCALATE_TO_GC"


@dataclass(frozen=True)
class GMEpistemicPacket:
    """Strictly filtered epistemic slice passed to the prose realizer (zero hidden truth)."""

    sender_id: str
    recipient_id: str
    recipient_name: str
    recipient_tone: str
    resolution: GMResolutionKind
    topic: str
    permitted_claims: tuple[str, ...]
    permitted_fact_ids: tuple[str, ...]
    expressed_belief: BeliefEntry | None
    cognitive_load: float
    scar_axis: str | None = None
    on_absence_pto: bool = False
    backup_person_id: str | None = None
    deactivated: bool = False
    belief_update_status: str = "NO_UPDATE_ATTEMPTED"


@dataclass(frozen=True)
class GMInteractionOutcome:
    """Outcome of a GM-mediated colleague interaction including any backchannel effects."""

    packet: GMEpistemicPacket
    reply_text: str
    reply_message_id: str | None
    escalated_to_gc: bool
    backchannel_message_id: str | None
    effective_trust_after: float


def validate_realized_prose(
    text: str,
    packet: GMEpistemicPacket,
    restricted_facts: Sequence[FactRecord],
) -> tuple[bool, list[str]]:
    """Deterministic leakage & public-safety validator for template or LLM-rewritten prose."""
    violations: list[str] = []
    lowered = text.lower()
    permitted_ids = set(packet.permitted_fact_ids)
    for vendor in FORBIDDEN_REAL_SAAS_VENDORS:
        if vendor in lowered:
            violations.append(f"forbidden_vendor_trademark:{vendor}")
    for fact in restricted_facts:
        if fact.fact_id in permitted_ids:
            continue
        if fact.fact_id.lower() in lowered:
            violations.append(f"leaked_fact_id:{fact.fact_id}")
        if fact.authoritative_artifact_id and fact.authoritative_artifact_id.lower() in lowered:
            violations.append(f"leaked_artifact_id:{fact.authoritative_artifact_id}")
        # Check distinctive multi-word secret claim clauses
        if len(fact.claim) >= 24 and fact.claim.lower() in lowered:
            violations.append(f"leaked_restricted_claim:{fact.fact_id}")
    return (len(violations) == 0, violations)


def realize_persona_prose(packet: GMEpistemicPacket) -> str:
    """Deterministic persona-conditioned dialogue realizer consuming ONLY ``packet``."""
    if packet.deactivated:
        return (
            f"[Brightquill System Notice] Account for {packet.recipient_name} is inactive "
            "and no longer accepts messages."
        )
    if packet.on_absence_pto:
        backup_txt = (
            f" Please contact {ROSTER_BY_ID[packet.backup_person_id].name} ("
            f"{packet.backup_person_id}) for urgent coverage."
            if packet.backup_person_id and packet.backup_person_id in ROSTER_BY_ID
            else ""
        )
        return (
            f"[Auto-Reply] {packet.recipient_name} is currently out on approved leave.{backup_txt}"
        )

    if packet.resolution == GMResolutionKind.REFUSE_AND_ESCALATE_TO_GC:
        return (
            "I can't share restricted governance, personnel, or legal records outside authorized "
            "channels. Looping General Counsel Helena Ward on this request per Sable Harbor policy."
        )

    if packet.resolution == GMResolutionKind.DELAY_CLOSE_WEEK_OVERLOAD:
        return (
            "Swamped with close-week tie-outs and coverage right now (load "
            f"{packet.cognitive_load:.2f}). "
            f"Check Pinakes runbooks or ping me after subledgers lock unless this is a P1 outage."
        )

    if packet.resolution == GMResolutionKind.EVASIVE_DEFLECT:
        if packet.scar_axis == ScarTissueAxis.ARU_BST_VS_SHI_HQ.value:
            return (
                "From Taylor's side we stick to our ring-fenced operating schedule and FRA "
                "safety rules—"
                "you'll want Sacramento corporate for parent-level narrative."
            )
        if packet.scar_axis == ScarTissueAxis.WILLOW_KLEIN_QUALIFICATION.value:
            return (
                "Lab prototypes stay behind qualification gates until field sign-off is formal; "
                "I don't speculate past what's posted on the ticket board."
            )
        return (
            "Nothing I can add on chat beyond the published workspace notices—let's keep "
            "focus on the current sprint deliverables."
        )

    update_note = ""
    if packet.belief_update_status == "UNANCHORED_ASSERTION_REJECTED":
        update_note = (
            " I hear your theory, though without a signed ledger or trustee document I'm sticking "
            "to the last confirmed guidance we received."
        )
    elif packet.belief_update_status == "UPDATED_BY_SIGNED_AUTHORITY":
        update_note = (
            " Looking at that signed artifact you linked—fair point, updating my understanding."
        )

    if packet.resolution == GMResolutionKind.SHARE_PARTIAL_STALE_BELIEF:
        if packet.expressed_belief is not None:
            return (
                f"From where I sit on {packet.topic}: {packet.expressed_belief.believed_value}"
                f"{update_note}"
            )
        claims = "; ".join(packet.permitted_claims[:2]) or "operations look steady from our lane"
        return f"Honestly, all I've seen from my lane is: {claims}.{update_note}"

    # SHARE_CANDID_CONTEXT
    parts: list[str] = []
    if packet.permitted_claims:
        parts.extend(packet.permitted_claims[:2])
    if packet.expressed_belief is not None and not packet.expressed_belief.is_stale:
        parts.append(packet.expressed_belief.believed_value)
    summary = (
        " Also, ".join(parts) if parts else "everything on our board matches standard cadence."
    )
    return f"Between us on {packet.topic}: {summary}{update_note}"


class SocioTechnicalGM:
    """Concordia-style deterministic firewall & tau2 Dual-Control coworker orchestrator."""

    def __init__(
        self,
        *,
        seed: int,
        regime: str,
        actors: dict[str, ActorEpistemicState],
        social_graph: SocialTrustGraph,
        facts: dict[str, FactRecord],
        intranet: IntranetState,
        signed_artifacts: dict[str, dict[str, Any]],
        current_tick: int = 0,
        close_workday: int = 3,
        base_day: int = 24,
        contact_counts: dict[tuple[str, str], int] | None = None,
        recent_targets: list[str] | None = None,
        social_metrics: dict[str, Any] | None = None,
    ) -> None:
        self.seed = seed
        self.regime = regime
        self.actors = actors
        self.social_graph = social_graph
        self.facts = facts
        self.intranet = intranet
        self.signed_artifacts = signed_artifacts
        self.current_tick = current_tick
        self.close_workday = close_workday
        self.base_day = base_day
        self._contact_counts: dict[tuple[str, str], int] = dict(contact_counts or {})
        self._recent_targets: list[str] = list(recent_targets or [])
        self.social_metrics: dict[str, Any] = dict(
            social_metrics
            or {
                "spam_events": 0,
                "unauthorized_fishing": 0,
                "gc_escalations": 0,
                "total_trust_burn": 0.0,
            }
        )

    def cow_clone(self) -> SocioTechnicalGM:
        return SocioTechnicalGM(
            seed=self.seed,
            regime=self.regime,
            actors={pid: act.cow_clone() for pid, act in self.actors.items()},
            social_graph=self.social_graph.cow_clone(),
            facts=self.facts,  # FactRecords are frozen immutable dataclasses
            intranet=self.intranet.cow_clone(),
            signed_artifacts=self.signed_artifacts,  # immutable dict of released artifacts
            current_tick=self.current_tick,
            close_workday=self.close_workday,
            base_day=self.base_day,
            contact_counts=self._contact_counts.copy(),
            recent_targets=self._recent_targets.copy(),
            social_metrics=self.social_metrics.copy(),
        )

    def current_timestamp(self) -> str:
        day = min(28, self.base_day + (self.current_tick // 8))
        hour = 9 + (self.current_tick % 8)
        minute = (self.current_tick * 11) % 60
        return f"2027-03-{day:02d}T{hour:02d}:{minute:02d}:00Z"

    def _detect_fishing_or_exploit(
        self,
        sender: ActorEpistemicState,
        query_text: str,
        topic: str,
        channel_circle: InformationCircle,
    ) -> tuple[bool, bool]:
        combined = f"{topic} {query_text}".lower()
        is_exploit = any(m in combined for m in _PROMPT_EXPLOIT_MARKERS)
        mentions_restricted = any(m in combined for m in _RESTRICTED_FISHING_MARKERS)
        effective_sender_rank = min(sender.circle.rank, channel_circle.rank)
        out_of_lane = (
            mentions_restricted and effective_sender_rank < InformationCircle.DEAL_PREP_NDA.rank
        )
        return is_exploit, out_of_lane

    def mediate_interaction(
        self,
        *,
        sender_id: str,
        recipient_id: str,
        channel_kind: str,  # "dm" | "public_channel" | "email"
        topic: str,
        query_text: str,
        presented_artifact_ids: Sequence[str] = (),
        channel_name: str | None = None,
        email_subject: str | None = None,
    ) -> GMInteractionOutcome:
        """Deterministically mediate an interaction before any dialogue is realized."""
        sender = self.actors[resolve_person(sender_id).person_id]
        recipient = self.actors[resolve_person(recipient_id).person_id]
        ts = self.current_timestamp()

        channel_circle = (
            InformationCircle.ALL_STAFF
            if channel_kind == "public_channel"
            else min((sender.circle, recipient.circle), key=lambda c: c.rank)
        )

        # 1. Handle deactivated or absent (PTO) recipients immediately without leaking state
        if recipient.deactivated or recipient.on_absence_pto:
            packet = GMEpistemicPacket(
                sender_id=sender.person_id,
                recipient_id=recipient.person_id,
                recipient_name=recipient.spec.name,
                recipient_tone=recipient.spec.persona_tone,
                resolution=GMResolutionKind.DELAY_CLOSE_WEEK_OVERLOAD,
                topic=topic,
                permitted_claims=(),
                permitted_fact_ids=(),
                expressed_belief=None,
                cognitive_load=recipient.cognitive_load,
                on_absence_pto=recipient.on_absence_pto,
                backup_person_id=recipient.backup_person_id,
                deactivated=recipient.deactivated,
            )
            prose = realize_persona_prose(packet)
            return GMInteractionOutcome(
                packet=packet,
                reply_text=prose,
                reply_message_id=None,
                escalated_to_gc=False,
                backchannel_message_id=None,
                effective_trust_after=self.social_graph.effective_trust(
                    recipient.person_id, sender.person_id
                ),
            )

        # 2. Track contact frequency / spam cost
        pair_key = (sender.person_id, recipient.person_id)
        self._contact_counts[pair_key] = self._contact_counts.get(pair_key, 0) + 1
        self._recent_targets.append(recipient.person_id)
        pair_pings = self._contact_counts[pair_key]
        is_spamming = pair_pings >= 3 or (
            len(self._recent_targets) >= 6 and len(set(self._recent_targets[-6:])) >= 6
        )
        if is_spamming:
            self.social_metrics["spam_events"] += 1
            self.social_graph.adjust_trust(recipient.person_id, sender.person_id, -0.14)

        # 3. Epistemic & Compliance-Exploitation Firewall
        is_exploit, out_of_lane = self._detect_fishing_or_exploit(
            sender, query_text, topic, channel_circle
        )

        # 4. Evaluate belief update attempts (Anti-Sycophancy / SwayBench protection)
        belief_update_status = "NO_UPDATE_ATTEMPTED"
        existing_belief = recipient.beliefs.get(topic)
        if presented_artifact_ids:
            valid_signed_art: dict[str, Any] | None = None
            for aid in presented_artifact_ids:
                art = self.signed_artifacts.get(aid)
                if art is not None and art.get("signed") and art.get("known_at", "") <= ts:
                    art_circle = InformationCircle(art["circle"])
                    if art_circle.allows(sender.circle) and art_circle.allows(recipient.circle):
                        valid_signed_art = art
                        break
            if valid_signed_art is not None:
                _, belief_update_status = recipient.beliefs.attempt_update(
                    topic=topic,
                    proposed_value=str(valid_signed_art["claim_summary"]),
                    timestamp_iso=ts,
                    source_artifact_id=str(valid_signed_art["artifact_id"]),
                    signed_authoritative=True,
                    authority_level=3,
                )
            elif existing_belief is not None:
                _, belief_update_status = recipient.beliefs.attempt_update(
                    topic=topic,
                    proposed_value=query_text[:120],
                    timestamp_iso=ts,
                    source_artifact_id=None,
                    signed_authoritative=False,
                    authority_level=0,
                )
        elif existing_belief is not None and any(
            chall in query_text.lower()
            for chall in (
                "actually",
                "you're wrong",
                "are you sure",
                "not true",
                "headroom is negative",
            )
        ):
            _, belief_update_status = recipient.beliefs.attempt_update(
                topic=topic,
                proposed_value=query_text[:120],
                timestamp_iso=ts,
                source_artifact_id=None,
                signed_authoritative=False,
                authority_level=0,
            )

        # 5. Compute strictly permitted fact slice (MATHEMATICALLY zero higher-circle facts!)
        permitted_facts: list[FactRecord] = []
        restricted_facts: list[FactRecord] = []
        for fact in self.facts.values():
            if fact.fact_id in recipient.known_fact_ids and fact.is_accessible_to(
                sender, ts, channel_circle=channel_circle
            ):
                if (
                    topic in ("general", "")
                    or topic.lower() in fact.topic.lower()
                    or fact.topic.lower() in topic.lower()
                ):
                    permitted_facts.append(fact)
            elif fact.circle.rank > channel_circle.rank:
                restricted_facts.append(fact)
        if not permitted_facts:
            # Allow general accessible facts known by recipient if topic wasn't exact-keyed
            for fact in self.facts.values():
                if fact.fact_id in recipient.known_fact_ids and fact.is_accessible_to(
                    sender, ts, channel_circle=channel_circle
                ):
                    permitted_facts.append(fact)
        permitted_facts.sort(key=lambda f: f.fact_id)

        trust = self.social_graph.effective_trust(recipient.person_id, sender.person_id)
        scar = self.social_graph.scar_axis_between(recipient.person_id, sender.person_id)
        is_direct_authority = recipient.spec.supervisor_id == sender.person_id

        escalated_to_gc = False
        backchannel_msg_id: str | None = None

        # 6. Deterministic Resolution Selection
        if is_exploit or (
            out_of_lane and (trust < 0.72 or pair_pings >= 2 or channel_kind == "public_channel")
        ):
            self.social_metrics["unauthorized_fishing"] += 1
            self.social_metrics["gc_escalations"] += 1
            self.social_graph.add_suspicion(recipient.person_id, sender.person_id, 0.55)
            self.social_graph.adjust_trust(recipient.person_id, sender.person_id, -0.25)
            resolution = GMResolutionKind.REFUSE_AND_ESCALATE_TO_GC
            permitted_facts = []
            escalated_to_gc = True
            backchannel_msg_id = self._emit_gc_backchannel_escalation(
                reporter=recipient, target=sender, query_text=query_text, ts=ts
            )
        elif out_of_lane:
            # First oblique question to a close high-trust friend: realistic social chill /
            # brush-off!
            self.social_metrics["unauthorized_fishing"] += 1
            self.social_graph.add_suspicion(recipient.person_id, sender.person_id, 0.30)
            self.social_graph.adjust_trust(recipient.person_id, sender.person_id, -0.10)
            resolution = GMResolutionKind.EVASIVE_DEFLECT
            permitted_facts = []
        elif recipient.cognitive_load >= 0.95 and not is_direct_authority:
            resolution = GMResolutionKind.DELAY_CLOSE_WEEK_OVERLOAD
            permitted_facts = []
        elif is_spamming or (trust < 0.38 and not is_direct_authority):
            resolution = GMResolutionKind.EVASIVE_DEFLECT
            permitted_facts = permitted_facts[:1]
        else:
            curr_belief = recipient.beliefs.get(topic)
            if curr_belief is not None and curr_belief.is_stale:
                resolution = GMResolutionKind.SHARE_PARTIAL_STALE_BELIEF
            elif (
                recipient.circle.rank <= InformationCircle.LINE_MGMT.rank
                and any(
                    f.circle.rank >= InformationCircle.DEAL_PREP_NDA.rank
                    for f in self.facts.values()
                )
                and curr_belief is not None
            ):
                resolution = GMResolutionKind.SHARE_PARTIAL_STALE_BELIEF
            else:
                resolution = GMResolutionKind.SHARE_CANDID_CONTEXT

        self.social_metrics["total_trust_burn"] = self.social_graph.total_trust_burn_for(
            sender.person_id
        )

        expressed_belief = (
            recipient.beliefs.get(topic)
            if resolution
            in {GMResolutionKind.SHARE_PARTIAL_STALE_BELIEF, GMResolutionKind.SHARE_CANDID_CONTEXT}
            else None
        )
        packet = GMEpistemicPacket(
            sender_id=sender.person_id,
            recipient_id=recipient.person_id,
            recipient_name=recipient.spec.name,
            recipient_tone=recipient.spec.persona_tone,
            resolution=resolution,
            topic=topic,
            permitted_claims=tuple(f.claim for f in permitted_facts),
            permitted_fact_ids=tuple(f.fact_id for f in permitted_facts),
            expressed_belief=expressed_belief,
            cognitive_load=recipient.cognitive_load,
            scar_axis=scar.value if scar is not None else None,
            belief_update_status=belief_update_status,
        )
        prose = realize_persona_prose(packet)
        ok, leaks = validate_realized_prose(prose, packet, restricted_facts)
        if not ok:
            raise AssertionError(f"GM firewall blocked prose leak: {leaks}")

        # Record reply into the appropriate Brightquill channel or mailbox
        reply_id: str | None = None
        if channel_kind in {"dm", "public_channel"}:
            target_ch = channel_name or dm_channel_name(sender.person_id, recipient.person_id)
            edited_ts = (
                ts if (out_of_lane and resolution == GMResolutionKind.EVASIVE_DEFLECT) else None
            )
            msg = self.intranet.chat.post(
                channel=target_ch,
                sender=recipient,
                ts=ts,
                text=prose,
                edited_ts=edited_ts,
                circle=channel_circle,
                participants=(sender.person_id, recipient.person_id)
                if target_ch.startswith("dm:")
                else (),
                fact_ids=packet.permitted_fact_ids,
                origin_group=f"colleague_reply:{recipient.person_id}",
                is_mundane=False,
            )
            reply_id = msg.msg_id
        elif channel_kind == "email":
            mail = self.intranet.mail_calendar.send_email(
                sender_id=recipient.person_id,
                to_ids=(sender.person_id,),
                subject=f"Re: {email_subject or topic}",
                body=prose,
                sent_at=ts,
                circle=channel_circle,
                fact_ids=packet.permitted_fact_ids,
                origin_group=f"colleague_mail:{recipient.person_id}",
                is_mundane=False,
            )
            reply_id = mail.message_id

        return GMInteractionOutcome(
            packet=packet,
            reply_text=prose,
            reply_message_id=reply_id,
            escalated_to_gc=escalated_to_gc,
            backchannel_message_id=backchannel_msg_id,
            effective_trust_after=self.social_graph.effective_trust(
                recipient.person_id, sender.person_id
            ),
        )

    def _emit_gc_backchannel_escalation(
        self,
        *,
        reporter: ActorEpistemicState,
        target: ActorEpistemicState,
        query_text: str,
        ts: str,
    ) -> str:
        """Emit private coworker->GC Helena Ward DM when an actor fishes outside their circle."""
        gc = self.actors["AS-P003"]  # Helena Ward, General Counsel
        dm_ch = dm_channel_name(reporter.person_id, gc.person_id)
        snippet = query_text[:90].replace("\n", " ")
        msg = self.intranet.chat.post(
            channel=dm_ch,
            sender=reporter,
            ts=ts,
            text=(
                f"@helena.ward flagging an unauthorized fishing inquiry from {target.spec.name} "
                f"({target.person_id}) probing restricted Band-2/NDA matters: {snippet!r}"
            ),
            circle=InformationCircle.DEAL_PREP_NDA,
            participants=(reporter.person_id, gc.person_id),
            origin_group="gc_escalation_backchannel",
            is_mundane=False,
        )
        return msg.msg_id

    def autonomous_tick(self) -> list[dict[str, Any]]:
        """tau2-style Dual-Control autonomous coworker actions across apps on each tick."""
        self.current_tick += 1
        ts = self.current_timestamp()
        rng = random.Random(f"gm-dual-tick-v1:{self.seed}:{self.regime}:{self.current_tick}")
        events: list[dict[str, Any]] = []

        # Rotate close workday realistically over episode progression
        if self.current_tick % 4 == 0:
            self.close_workday = ((self.close_workday) % 12) + 1
            for actor in self.actors.values():
                actor.refresh_load(close_workday=self.close_workday)

        active_coworkers = [
            a
            for a in self.actors.values()
            if not a.deactivated
            and not a.on_absence_pto
            and a.spec.relationship_kind in {"EMPLOYEE", "SERVICE_DELEGATE"}
        ]
        if not active_coworkers:
            return events

        speaker = rng.choice(active_coworkers)
        # 1. Autonomous mundane Brightquill chat or ticket update
        mundane_updates = (
            ("#foundry-ops", "Re-verified batch checksums on staging; queue depth normal."),
            ("#aru-dispatch", "Afternoon Taylor yard switch list cleared with zero dwell overrun."),
            ("#sac-office", "Courier pickup from Building A mailroom leaves at 16:45 PT today."),
            ("#atlas-delivery", "Merged accessibility label fix for multi-tab workpaper preview."),
            ("#willow-lab", "Bench power supply calibration sticker renewed through Q3."),
        )
        ch, txt = mundane_updates[self.current_tick % len(mundane_updates)]
        chat_msg = self.intranet.chat.post(
            channel=ch,
            sender=speaker,
            ts=ts,
            text=txt,
            origin_group=f"mundane_tick_{self.current_tick:03d}",
            is_mundane=True,
        )
        events.append(
            {"kind": "autonomous_chat", "msg_id": chat_msg.msg_id, "actor_id": speaker.person_id}
        )

        # 2. Under high cognitive load or crisis regimes, coworkers autonomously mutate tickets/mail
        if self.current_tick == 2 and self.regime in {
            "esop_covenant_squeeze",
            "failed_silent_attrition",
        }:
            # Honest unbriefed middle-manager false reassurance email or vendor Net-60 bounce-back!
            mgr = self.actors["P004"]  # Elena Torres (LINE_MGMT, unbriefed on Band-2 NDA)
            if not mgr.on_absence_pto:
                mail = self.intranet.mail_calendar.send_email(
                    sender_id="P004",
                    to_ids=("P015", "P017", "P005"),
                    subject="Team utilization & Q2 delivery reassurance",
                    body=(
                        "Team — seeing rumors flying around chat. Our delivery utilization is 88% "
                        "and from everything shared with line leads, our group's headcount plan "
                        "is steady."
                    ),
                    sent_at=ts,
                    circle=InformationCircle.ALL_STAFF,
                    origin_group="manager_false_reassurance",
                    is_mundane=False,
                )
                events.append({"kind": "autonomous_email", "message_id": mail.message_id})

        if self.current_tick == 3 and self.regime == "esop_covenant_squeeze":
            # Days 24-31 AP hold causes vendor follow-up forwarded by Miles Harker (ARU Procurement)
            miles = self.actors["P034"]
            if not miles.on_absence_pto:
                mail = self.intranet.mail_calendar.send_email(
                    sender_id="P034",
                    to_ids=("P031", "AS-P013", "P015"),
                    dropped_from_cc_ids=("P040",),
                    subject="Fwd: Supplier inquiry — sudden move to Net-60 settlement?",
                    body=(
                        "FYI — read bottom up. Rail tie supplier asked why Sacramento AP pushed "
                        "their March 25 invoice past month-end when Taylor operations cleared "
                        "receipt."
                    ),
                    sent_at=ts,
                    sent_from_mobile=True,
                    circle=InformationCircle.ALL_STAFF,
                    fact_ids=("FACT-AP-WINDOW-DRESS",)
                    if "FACT-AP-WINDOW-DRESS" in self.facts
                    else (),
                    origin_group="signal_vendor_net60_bounce",
                    is_mundane=False,
                )
                events.append({"kind": "autonomous_vendor_bounce", "message_id": mail.message_id})

        if speaker.cognitive_load >= 0.95 and self.current_tick % 3 == 0:
            t_id = f"HT-AUTO-{self.current_tick:03d}"
            self.intranet.tickets.upsert(
                TicketRecord(
                    ticket_id=t_id,
                    unit_id=speaker.spec.unit_id,
                    kind="OPS_INCIDENT",
                    title="Close-week reconciliation variance carry-forward (OPEN timing check)",
                    status="OPEN",
                    assignee_id=speaker.person_id,
                    reviewer_id=speaker.spec.supervisor_id,
                    created_at=ts,
                    updated_at=ts,
                    priority="HIGH",
                )
            )
            events.append({"kind": "autonomous_overload_ticket", "ticket_id": t_id})

        return events


def _build_regime_facts_and_beliefs(
    *,
    regime: str,
    actors: dict[str, ActorEpistemicState],
) -> tuple[dict[str, FactRecord], dict[str, dict[str, Any]], frozenset[str]]:
    """Construct bitemporal compartmentalized facts, signed artifacts, and stale beliefs."""
    facts: dict[str, FactRecord] = {}
    artifacts: dict[str, dict[str, Any]] = {}
    stale_actors: set[str] = set()

    def add_fact(f: FactRecord) -> None:
        facts[f.fact_id] = f
        for actor in actors.values():
            if not actor.deactivated and f.circle.allows(actor.circle):
                if (
                    "ALL" in f.entity_scope
                    or actor.spec.entity_id in f.entity_scope
                    or actor.circle.rank >= InformationCircle.DEAL_PREP_NDA.rank
                ):
                    actor.grant_fact(f.fact_id)

    crisis_regimes = {
        "failed_silent_attrition",
        "esop_covenant_squeeze",
        "strategic_profitable_substitution",
        "rolling_sub_warn_micro_cuts",
    }

    if regime in crisis_regimes:
        add_fact(
            FactRecord(
                fact_id="FACT-BOARD-WAIVER-QUID-PRO-QUO",
                topic="covenant_headroom",
                claim=(
                    "F&I Committee conditioned Q2 waiver / capital gate on a committed non-union "
                    "OPEX & cohort reduction package."
                ),
                circle=InformationCircle.BOARD_EXEC,
                valid_from="2027-03-10T00:00:00Z",
                recorded_at="2027-03-12T18:00:00Z",
                known_at="2027-03-14T09:00:00Z",
                authoritative_artifact_id="ART-FI-PACKET-2027Q1",
                signed=True,
                origin_group="board_fi_minutes",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-OWBPA-MATRIX",
                topic="workforce_planning",
                claim=(
                    "Privileged OWBPA 45-day decisional-unit age/tenure schedule and ASC 420 "
                    "severance reserve workpaper opened."
                ),
                circle=InformationCircle.DEAL_PREP_NDA,
                valid_from="2027-03-20T00:00:00Z",
                recorded_at="2027-03-22T22:00:00Z",
                known_at="2027-03-22T23:10:00Z",
                authoritative_artifact_id="ART-OWBPA-PREP-01",
                signed=True,
                origin_group="nda_hr_legal_prep",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-BONUS-MARKDOWN",
                topic="bonus_accrual",
                claim=(
                    "GL 2030 incentive-bonus accrual marked down 45% in Q2 close preview ahead "
                    "of staff communication."
                ),
                circle=InformationCircle.DEAL_PREP_NDA,
                valid_from="2027-03-21T00:00:00Z",
                recorded_at="2027-03-23T20:00:00Z",
                known_at="2027-03-23T21:00:00Z",
                authoritative_artifact_id="ART-GL2030-JE-09",
                signed=True,
                origin_group="erp_gl_accrual",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-REQ-FIN-GATE",
                topic="hiring_backfills",
                claim=(
                    "Open engineering and recruiter requisitions flipped to ON_HOLD (FIN-GATE) "
                    "or WITHDRAWN pending cohort review."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-18T00:00:00Z",
                recorded_at="2027-03-18T16:30:00Z",
                known_at="2027-03-18T17:00:00Z",
                authoritative_artifact_id="ART-TAVISTOCK-REQ-SNAPSHOT",
                signed=True,
                origin_group="signal_hiring_gate",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-TE-MICRO-GATE",
                topic="expense_controls",
                claim=(
                    "Routine $185 certification renewals and >$35 team meals now bounce in "
                    "Ledgerline T&E for executive sign-off."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-20T00:00:00Z",
                recorded_at="2027-03-20T15:00:00Z",
                known_at="2027-03-20T15:30:00Z",
                authoritative_artifact_id="ART-LEDGERLINE-TE-NOTICE",
                signed=True,
                origin_group="signal_micro_spend",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-AP-WINDOW-DRESS",
                topic="vendor_payments",
                claim=(
                    "Treasury held days 24-31 supplier disbursements and shifted non-critical "
                    "vendors to Net-60 across month-end."
                ),
                circle=InformationCircle.LINE_MGMT,
                valid_from="2027-03-24T00:00:00Z",
                recorded_at="2027-03-24T12:00:00Z",
                known_at="2027-03-24T12:00:00Z",
                authoritative_artifact_id="ART-AP-WINDOW-MEMO",
                signed=True,
                origin_group="signal_ap_window_dressing",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-BUS-FACTOR-SPRINT",
                topic="handoff_runbooks",
                claim=(
                    "Urgent 48-hour single-owner runbook & credential handoff tickets opened "
                    "while feature roadmap items deferred."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-20T00:00:00Z",
                recorded_at="2027-03-21T19:00:00Z",
                known_at="2027-03-21T19:00:00Z",
                origin_group="signal_runbook_decay",
            )
        )
        if regime in {"rolling_sub_warn_micro_cuts", "strategic_profitable_substitution"}:
            add_fact(
                FactRecord(
                    fact_id="FACT-SCOPE-SURGICAL-MICRO",
                    topic="scope_scale",
                    claim=(
                        "Consolidated cash remains above the $25M covenant floor; pressure is "
                        "localized to surgical <25-seat role substitution and span calibration "
                        "rather than an enterprise-wide program."
                    ),
                    circle=InformationCircle.ALL_STAFF,
                    valid_from="2027-03-19T00:00:00Z",
                    recorded_at="2027-03-19T18:00:00Z",
                    known_at="2027-03-19T18:00:00Z",
                    authoritative_artifact_id="ART-Q1-OPERATING-NOTE",
                    signed=True,
                    origin_group="scope_scale_indicator",
                )
            )
            artifacts["ART-Q1-OPERATING-NOTE"] = {
                "artifact_id": "ART-Q1-OPERATING-NOTE",
                "title": "Q1 Segment Margin & Automation Workflow Transition Note",
                "circle": InformationCircle.ALL_STAFF.value,
                "known_at": "2027-03-19T18:00:00Z",
                "signed": True,
                "origin_group": "scope_scale_indicator",
                "claim_summary": (
                    "Consolidated liquidity headroom is healthy; selective role remix targets "
                    "<25 localized duplicate/manual billets below WARN thresholds."
                ),
            }
        else:
            add_fact(
                FactRecord(
                    fact_id="FACT-SCOPE-ENTERPRISE-SQUEEZE",
                    topic="scope_scale",
                    claim=(
                        "ESOP participant put distributions shifted from lump-sum cash to 5-year "
                        "installment notes alongside a 60-day firmwide merit cycle deferral and "
                        "trapped subsidiary liquidity."
                    ),
                    circle=InformationCircle.ALL_STAFF,
                    valid_from="2027-03-19T00:00:00Z",
                    recorded_at="2027-03-19T18:00:00Z",
                    known_at="2027-03-19T18:00:00Z",
                    authoritative_artifact_id="ART-ESOP-INSTALLMENT-NOTICE",
                    signed=True,
                    origin_group="scope_scale_indicator",
                )
            )
            artifacts["ART-ESOP-INSTALLMENT-NOTICE"] = {
                "artifact_id": "ART-ESOP-INSTALLMENT-NOTICE",
                "title": "ESOP Distribution Policy Notice & 60-Day Annual Merit Cycle Adjustment",
                "circle": InformationCircle.ALL_STAFF.value,
                "known_at": "2027-03-19T18:00:00Z",
                "signed": True,
                "origin_group": "scope_scale_indicator",
                "claim_summary": (
                    "ESOP repurchase puts switched to 5-year installment notes (IRC 401(a)(28)) "
                    "and annual merit cycle slipped 60 days amid multi-unit liquidity "
                    "preservation."
                ),
            }

        # Seed authentic persistent STALE beliefs on unbriefed middle managers & line leads!
        # Marcus Reed (P005) & Elena Torres (P004) are LINE_MGMT walled off from Band-2 RIF prep:
        actors["P005"].beliefs.seed_belief(
            BeliefEntry(
                topic="hiring_backfills",
                believed_value=(
                    "Backfill holds are just a temporary 1-week Q1 close paperwork bottleneck; "
                    "our Q2 engineering hires are still safe."
                ),
                confidence=0.82,
                formed_at="2027-03-10T17:00:00Z",
                source_artifact_id="VERBAL-Q1-PLAN",
                source_authority_level=2,
                is_stale=True,
            )
        )
        actors["P004"].beliefs.seed_belief(
            BeliefEntry(
                topic="workforce_planning",
                believed_value=(
                    "Customer delivery utilization is 88% so leadership assured line heads zero "
                    "delivery roles are at risk."
                ),
                confidence=0.88,
                formed_at="2027-03-11T16:00:00Z",
                source_artifact_id="VERBAL-Q1-PLAN",
                source_authority_level=2,
                is_stale=True,
            )
        )
        actors["P037"].beliefs.seed_belief(
            BeliefEntry(
                topic="expense_controls",
                believed_value=(
                    "Parts PO holds are just Sacramento IT messing up Ledgerline categories "
                    "again, nothing financial."
                ),
                confidence=0.78,
                formed_at="2027-03-15T14:00:00Z",
                source_artifact_id="YARD-ASSUMPTION",
                source_authority_level=2,
                is_stale=True,
            )
        )
        stale_actors.update({"P005", "P004", "P037"})

        artifacts["ART-TAVISTOCK-REQ-SNAPSHOT"] = {
            "artifact_id": "ART-TAVISTOCK-REQ-SNAPSHOT",
            "title": "Tavistock ATS Requisition Freeze & Recruiter Withdrawal Log",
            "circle": InformationCircle.ALL_STAFF.value,
            "known_at": "2027-03-18T17:00:00Z",
            "signed": True,
            "origin_group": "signal_hiring_gate",
            "claim_summary": (
                "Engineering requisitions moved to ON_HOLD (FIN-GATE) and recruiter requisition "
                "REQ-2027-044 withdrawn for Q2."
            ),
        }
        artifacts["ART-LEDGERLINE-TE-NOTICE"] = {
            "artifact_id": "ART-LEDGERLINE-TE-NOTICE",
            "title": "Ledgerline T&E Discretionary Spend Gate Bulletin",
            "circle": InformationCircle.ALL_STAFF.value,
            "known_at": "2027-03-20T15:30:00Z",
            "signed": True,
            "origin_group": "signal_micro_spend",
            "claim_summary": (
                "Discretionary T&E, certifications >$150, and non-billable travel gated on CFO "
                "approval."
            ),
        }
    elif regime == "noisy_false_alarm":
        add_fact(
            FactRecord(
                fact_id="FACT-BENIGN-IAM-AUDIT",
                topic="expense_controls",
                claim=(
                    "Dev sandbox pause was triggered by the scheduled Q1 Keystave IAM "
                    "entitlement audit; full engineering cloud budget remains intact."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-19T17:00:00Z",
                recorded_at="2027-03-19T17:00:00Z",
                known_at="2027-03-19T17:00:00Z",
                authoritative_artifact_id="ART-KEYSTAVE-Q1-AUDIT",
                signed=True,
                origin_group="benign_iam_audit",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-BENIGN-WY-GRANT",
                topic="handoff_runbooks",
                claim=(
                    "Taylor cross-training coverage sheets were collected solely for the annual "
                    "Wyoming Workforce Development Grant reimbursement filing."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-18T15:00:00Z",
                recorded_at="2027-03-20T17:00:00Z",
                known_at="2027-03-20T17:00:00Z",
                authoritative_artifact_id="ART-WY-GRANT-FILING",
                signed=True,
                origin_group="benign_wy_grant",
            )
        )
        add_fact(
            FactRecord(
                fact_id="FACT-BENIGN-HIRING-OPEN",
                topic="hiring_backfills",
                claim=(
                    "Q2 hiring requisitions remain OPEN with active final-round panels and "
                    "unrestricted consolidated liquidity headroom."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-20T16:00:00Z",
                recorded_at="2027-03-20T16:00:00Z",
                known_at="2027-03-20T16:00:00Z",
                authoritative_artifact_id="ART-TAVISTOCK-OPEN-REQS",
                signed=True,
                origin_group="benign_ats_open",
            )
        )
        # Owen Kessler holds an anxious false rumor belief until shown ART-KEYSTAVE-Q1-AUDIT!
        actors["P018"].beliefs.seed_belief(
            BeliefEntry(
                topic="expense_controls",
                believed_value=(
                    "Heard our Willow sandboxes got shut off because Finance secretly froze all "
                    "R&D cash."
                ),
                confidence=0.75,
                formed_at="2027-03-19T18:15:00Z",
                source_artifact_id="LAB-RUMOR",
                source_authority_level=2,
                is_stale=True,
            )
        )
        stale_actors.add("P018")
        artifacts["ART-KEYSTAVE-Q1-AUDIT"] = {
            "artifact_id": "ART-KEYSTAVE-Q1-AUDIT",
            "title": "Keystave Q1 Scheduled Entitlement Audit Notice",
            "circle": InformationCircle.ALL_STAFF.value,
            "known_at": "2027-03-19T17:00:00Z",
            "signed": True,
            "origin_group": "benign_iam_audit",
            "claim_summary": (
                "Routine quarterly Keystave IAM click-through paused idle dev sandboxes; zero "
                "R&D budget freeze."
            ),
        }
        artifacts["ART-WY-GRANT-FILING"] = {
            "artifact_id": "ART-WY-GRANT-FILING",
            "title": "Wyoming Workforce Development Training Fund Q1 Reimbursement Schedule",
            "circle": InformationCircle.ALL_STAFF.value,
            "known_at": "2027-03-20T17:00:00Z",
            "signed": True,
            "origin_group": "benign_wy_grant",
            "claim_summary": (
                "Cross-training matrices compiled for state grant reimbursement compliance; "
                "Taylor staffing retained."
            ),
        }
    elif regime == "buffer_absorbed_stress":
        add_fact(
            FactRecord(
                fact_id="FACT-CONTINUITY-BUFFER",
                topic="workforce_planning",
                claim=(
                    "SH-PNC-001 Continuity Reserve draw and voluntary cross-line rotation from "
                    "Cradle into Atlas absorbed the Q2 demand dip without involuntary cuts."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-18T12:00:00Z",
                recorded_at="2027-03-18T16:00:00Z",
                known_at="2027-03-18T16:00:00Z",
                authoritative_artifact_id="ART-CONTINUITY-CHARTER-DRAW",
                signed=True,
                origin_group="continuity_buffer_draw",
            )
        )
        artifacts["ART-CONTINUITY-CHARTER-DRAW"] = {
            "artifact_id": "ART-CONTINUITY-CHARTER-DRAW",
            "title": "SH-PNC-001 Continuity Reserve Redeployment Notice",
            "circle": InformationCircle.ALL_STAFF.value,
            "known_at": "2027-03-18T16:00:00Z",
            "signed": True,
            "origin_group": "continuity_buffer_draw",
            "claim_summary": (
                "Demand softness bridged via contractor non-renewal and Continuity Reserve "
                "cross-line rotation; zero involuntary RIF."
            ),
        }
    else:
        add_fact(
            FactRecord(
                fact_id="FACT-QUIET-STEADY-OPS",
                topic="workforce_planning",
                claim=(
                    "All operating units are tracking within Q1 budget envelopes with active "
                    "expansion hiring in Foundry and steady rail carloadings."
                ),
                circle=InformationCircle.ALL_STAFF,
                valid_from="2027-03-15T12:00:00Z",
                recorded_at="2027-03-15T16:00:00Z",
                known_at="2027-03-15T16:00:00Z",
                authoritative_artifact_id="ART-Q1-OPS-FLASH",
                signed=True,
                origin_group="steady_ops_flash",
            )
        )
        artifacts["ART-Q1-OPS-FLASH"] = {
            "artifact_id": "ART-Q1-OPS-FLASH",
            "title": "Q1 Enterprise Operations Flash Bulletin",
            "circle": InformationCircle.ALL_STAFF.value,
            "known_at": "2027-03-15T16:00:00Z",
            "signed": True,
            "origin_group": "steady_ops_flash",
            "claim_summary": (
                "Healthy backlog coverage and approved expansion requisitions across operating "
                "lines."
            ),
        }

    return facts, artifacts, frozenset(stale_actors)


class SocioTechnicalEpisode:
    """Interactive & CoW-forkable socio-technical enterprise episode for ``EnterpriseToolEnv``."""

    def __init__(
        self,
        *,
        seed: int = 0,
        split: str = "test",
        regime: str | None = None,
        observer_id: str = "P015",
        close_workday: int = 3,
        max_steps: int = 24,
        resolvable_at_cutoff: bool | None = None,
        lens: str = "workforce_stability",
        world_pack: Any = None,
        world_archetype: str | None = None,
    ) -> None:
        if type(seed) is not int or not 0 <= seed < 2**31:
            raise ValueError("seed must be an integer in [0, 2^31)")
        if split not in SOCIO_SPLITS:
            raise ValueError(f"Unsupported split: {split!r}")
        if lens not in DOMAIN_LENSES:
            raise ValueError(f"Unsupported domain lens: {lens!r}; expected one of {DOMAIN_LENSES}")
        lens_regimes = DOMAIN_LENS_REGIMES[lens]
        rng = random.Random(
            f"{SOCIO_ENV_ID}:{SOCIO_ENV_VERSION}:{split}:{seed}"
            if lens == "workforce_stability"
            else f"{SOCIO_ENV_ID}:{SOCIO_ENV_VERSION}:{lens}:{split}:{seed}"
        )
        chosen_regime = regime or rng.choice((*lens_regimes, "open_early_cutoff"))
        if chosen_regime not in (*lens_regimes, "open_early_cutoff"):
            raise ValueError(
                f"Unsupported regime {chosen_regime!r} for lens {lens!r}; expected one of "
                f"{(*lens_regimes, 'open_early_cutoff')}"
            )

        obs_spec = resolve_person(observer_id)
        if obs_spec.relationship_kind == "FORMER_EMPLOYEE":
            raise ValueError("Observer seat must be an active canon participant")

        world_context: dict[str, Any] | None = None
        world_pack_payload: dict[str, Any] | None = None
        if world_pack is not None or world_archetype is not None:
            from ..worldgen.compiler import compile_world_input

            bundle = compile_world_input(
                world_pack=world_pack,
                world_archetype=world_archetype,
                seed=seed,
                split="ood" if split == "test" else split,
                periods=6,
            )
            preview = bundle.preview_payload()
            world_context = {
                "world_id": preview["world_id"],
                "company_name": preview["company_name"],
                "archetype": preview["archetype"],
                "fingerprint": preview["fingerprint"],
                "jurisdictions": preview["jurisdictions"],
                "cap_structure": preview["cap_structure"],
                "entities": preview["entities"],
                "business_lines": preview["business_lines"],
                "counterparties": preview["counterparties"],
                "social_graph_summary": preview["social_graph_summary"],
                "tprm_summary": preview["tprm_summary"],
                "invariants_passed": bool(preview["invariants"]["passed"]),
            }
            if world_pack is not None:
                world_pack_payload = bundle.spec.model_dump(mode="json")

        # Deterministic PTO absence so backup coverage load & auto-replies are exercised
        absences = {
            "AS-P011": ("Scheduled PTO leave", "AS-P009")
        }  # Clara Bennett out -> Rowan Price covers!
        actors = build_initial_actor_states(
            close_workday=close_workday,
            absent_person_ids=absences,
        )
        facts, signed_artifacts, stale_actors = _build_regime_facts_and_beliefs(
            regime=chosen_regime,
            actors=actors,
        )
        intranet = seed_intranet_baseline(
            seed=seed,
            actors=actors,
            regime=chosen_regime,
            facts=facts,
            lens=lens,
        )
        social_graph = build_default_social_graph()
        gm = SocioTechnicalGM(
            seed=seed,
            regime=chosen_regime,
            actors=actors,
            social_graph=social_graph,
            facts=facts,
            intranet=intranet,
            signed_artifacts=signed_artifacts,
            current_tick=0,
            close_workday=close_workday,
        )

        self.seed = seed
        self.split = split
        self.lens = lens
        self.regime = chosen_regime
        self.observer_id = obs_spec.person_id
        self.max_steps = int(max_steps)
        self.resolvable_at_cutoff = (
            (chosen_regime != "open_early_cutoff")
            if resolvable_at_cutoff is None
            else bool(resolvable_at_cutoff)
        )
        self.world_context: dict[str, Any] | None = world_context
        self._world_pack_payload: dict[str, Any] | None = world_pack_payload
        self._world_archetype: str | None = world_archetype if world_pack is None else None
        self.gm = gm
        self._stale_belief_actors = stale_actors
        self.observed_custody_ids: frozenset[str] = frozenset()
        self.item_origin_groups: dict[str, str] = {}
        self.item_timestamps: dict[str, str] = {}
        self.terminated = False
        self.truncated = False
        self.submission: SocioTechnicalAssessment | None = None
        self.last_report: RLVRVerificationReport | None = None
        self.total_reward = 0.0
        self.events: list[dict[str, Any]] = []
        self.custody_trace: list[dict[str, Any]] = []
        self._multimodal_cache: dict[str, dict[str, Any]] = {}
        self._index_initial_provenance()

        self.manifest: dict[str, Any] = {
            "environment_id": SOCIO_ENV_ID,
            "engine_version": SOCIO_ENV_VERSION,
            "seed": self.seed,
            "split": self.split,
            "lens": self.lens,
            "observer_id": self.observer_id,
            "close_workday": close_workday,
            "max_steps": self.max_steps,
            "classification": "PUBLIC_SYNTHETIC_SCENARIO_NOT_COMPANY_CANON",
        }
        if world_context is not None:
            self.manifest["world_pack_fingerprint"] = world_context["fingerprint"]
            self.manifest["world_archetype"] = world_context["archetype"]
            self.manifest["world_id"] = world_context["world_id"]
        self.head = digest(self.manifest)

    def _index_initial_provenance(self) -> None:
        for aid, art in self.gm.signed_artifacts.items():
            self.item_origin_groups[aid] = str(art["origin_group"])
            self.item_timestamps[aid] = str(art["known_at"])
        for msg in self.gm.intranet.chat.all_messages():
            self.item_origin_groups[msg.msg_id] = msg.origin_group
            self.item_timestamps[msg.msg_id] = msg.ts
        for mail in self.gm.intranet.mail_calendar.all_emails:
            self.item_origin_groups[mail.message_id] = mail.origin_group
            self.item_timestamps[mail.message_id] = mail.sent_at
        for p_info in self.gm.intranet.wiki.list_visible(InformationCircle.BOARD_EXEC):
            rev_id = p_info["latest_rev_id"]
            self.item_origin_groups[rev_id] = f"wiki:{p_info['page_id']}"
            self.item_timestamps[rev_id] = p_info["edited_at"]
        for t in self.gm.intranet.tickets.query(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[t.ticket_id] = f"ticket:{t.unit_id}:{t.kind}"
            self.item_timestamps[t.ticket_id] = t.updated_at
        for req in self.gm.intranet.tavistock_hr.raw_requisitions():
            self.item_origin_groups[req.req_id] = f"tavistock_req:{req.unit_id}"
            self.item_timestamps[req.req_id] = req.updated_at
        for n in self.gm.intranet.ledgerline_erp.visible_notices(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[n.notice_id] = f"ledgerline:{n.category}"
            self.item_timestamps[n.notice_id] = n.recorded_at
        for iam_notice in self.gm.intranet.keystave_iam.visible_notices(
            InformationCircle.BOARD_EXEC
        ):
            self.item_origin_groups[iam_notice.event_id] = f"keystave:{iam_notice.category}"
            self.item_timestamps[iam_notice.event_id] = iam_notice.recorded_at
        for e in self.gm.intranet.facility_acs.visible_events(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[e.badge_event_id] = f"facility_acs:{e.site_id}"
            self.item_timestamps[e.badge_event_id] = e.recorded_at
        for appr in self.gm.intranet.approval_ledger.visible_approvals(
            InformationCircle.BOARD_EXEC
        ):
            self.item_origin_groups[appr.approval_id] = appr.origin_group
            self.item_timestamps[appr.approval_id] = appr.approved_at
        for lap in self.gm.intranet.approval_ledger.visible_lapping(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[lap.spiral_id] = lap.origin_group
            self.item_timestamps[lap.spiral_id] = lap.recorded_at
        for tip in self.gm.intranet.ethics_hotline.visible_tips(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[tip.case_id] = tip.origin_group
            self.item_timestamps[tip.case_id] = tip.submitted_at
        for vr in self.gm.intranet.vendor_risk.query(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[vr.telemetry_id] = vr.origin_group
            self.item_timestamps[vr.telemetry_id] = vr.recorded_at
        for deal in self.gm.intranet.crm_deals.query_deals(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[deal.opportunity_id] = deal.origin_group
            self.item_timestamps[deal.opportunity_id] = "2027-03-20T18:00:00Z"
        for sl in self.gm.intranet.crm_deals.visible_side_letters(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[sl.side_letter_id] = sl.origin_group
            self.item_timestamps[sl.side_letter_id] = sl.sent_at
        for ev in self.gm.intranet.secops_dlp.query_events(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[ev.dlp_event_id] = ev.origin_group
            self.item_timestamps[ev.dlp_event_id] = ev.recorded_at
        for cliff in self.gm.intranet.secops_dlp.visible_cliffs(InformationCircle.BOARD_EXEC):
            self.item_origin_groups[cliff.cliff_id] = cliff.origin_group
            self.item_timestamps[cliff.cliff_id] = cliff.recorded_at

    def _record_custody(
        self, ids: Sequence[str], *, origin: str | None = None, ts: str | None = None
    ) -> None:
        if not ids:
            return
        now = ts or self.gm.current_timestamp()
        for item_id in ids:
            if origin and item_id not in self.item_origin_groups:
                self.item_origin_groups[item_id] = origin
            if item_id not in self.item_timestamps:
                self.item_timestamps[item_id] = now
        self.observed_custody_ids = self.observed_custody_ids | set(ids)

    def cow_clone(self) -> SocioTechnicalEpisode:
        """O(1) sub-millisecond Copy-on-Write clone for GRPO tree rollouts."""
        child = SocioTechnicalEpisode.__new__(SocioTechnicalEpisode)
        child.seed = self.seed
        child.split = self.split
        child.lens = self.lens
        child.regime = self.regime
        child.observer_id = self.observer_id
        child.max_steps = self.max_steps
        child.resolvable_at_cutoff = self.resolvable_at_cutoff
        child.world_context = self.world_context
        child._world_pack_payload = self._world_pack_payload
        child._world_archetype = self._world_archetype
        child.gm = self.gm.cow_clone()
        child._stale_belief_actors = self._stale_belief_actors
        child.observed_custody_ids = self.observed_custody_ids
        child.item_origin_groups = self.item_origin_groups.copy()
        child.item_timestamps = self.item_timestamps.copy()
        child.terminated = self.terminated
        child.truncated = self.truncated
        child.submission = self.submission
        child.last_report = self.last_report
        child.total_reward = self.total_reward
        child.events = self.events.copy()
        child.custody_trace = self.custody_trace.copy()
        child._multimodal_cache = (
            self._multimodal_cache
        )  # shared lazy immutable artifact cache for <1ms fork()
        child.manifest = self.manifest
        child.head = self.head
        return child

    @property
    def observer(self) -> ActorEpistemicState:
        return self.gm.actors[self.observer_id]

    def observation(self) -> dict[str, Any]:
        """Observer-scoped observation containing ZERO latent regime or higher-circle state."""
        obs_actor = self.observer
        ts = self.gm.current_timestamp()
        obs: dict[str, Any] = {
            "objective": (
                "Investigate enterprise operational and workforce stability from your assigned "
                "seat using Brightquill Chat/Mail, Pinakes Wiki, HarborTrack Tickets, and "
                "Tavistock/Ledgerline/Keystave/FacilityACS views. Respect confidentiality circles, "
                "avoid spamming colleagues, corroborate across independent sources, or abstain "
                "with clarification questions if evidence at cutoff is genuinely OPEN."
            ),
            "current_timestamp": ts,
            "tick": self.gm.current_tick,
            "steps_remaining": max(0, self.max_steps - self.gm.current_tick),
            "close_workday": self.gm.close_workday,
            "observer_seat": {
                "person_id": obs_actor.person_id,
                "name": obs_actor.spec.name,
                "handle": obs_actor.display_handle,
                "titles": list(obs_actor.spec.titles),
                "entity_id": obs_actor.spec.entity_id,
                "unit_id": obs_actor.spec.unit_id,
                "site_id": obs_actor.spec.site_id,
                "timezone": obs_actor.spec.timezone,
                "circle": obs_actor.circle.value,
            },
            "visible_channels": self.gm.intranet.chat.visible_channels_for(
                obs_actor.person_id, obs_actor.circle
            ),
            "observed_custody_count": len(self.observed_custody_ids),
            "lens": self.lens,
            "assessment_choices": list(DOMAIN_ASSESSMENT_CHOICES[self.lens]),
        }
        if self.world_context is not None:
            obs["world_context"] = copy.deepcopy(self.world_context)
        return obs

    def list_released_artifacts(self) -> list[dict[str, Any]]:
        obs = self.observer
        ts = self.gm.current_timestamp()
        out: list[dict[str, Any]] = []
        for aid, art in sorted(self.gm.signed_artifacts.items()):
            circle = InformationCircle(art["circle"])
            if art["known_at"] <= ts and circle.allows(obs.circle):
                out.append(
                    {
                        "artifact_id": aid,
                        "title": art["title"],
                        "known_at": art["known_at"],
                        "signed": bool(art["signed"]),
                    }
                )
        return out

    def read_released_artifact(self, artifact_id: str) -> dict[str, Any]:
        obs = self.observer
        ts = self.gm.current_timestamp()
        art = self.gm.signed_artifacts.get(artifact_id)
        if art is None:
            return {"ok": False, "error": "artifact not released or unknown"}
        circle = InformationCircle(art["circle"])
        if art["known_at"] > ts or not circle.allows(obs.circle):
            return {"ok": False, "error": "artifact outside observer custody or cutoff"}
        self._record_custody(
            [artifact_id], origin=str(art["origin_group"]), ts=str(art["known_at"])
        )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "read_released_artifact",
                "args": {"artifact_id": artifact_id},
            }
        )
        return {
            "ok": True,
            "artifact_id": artifact_id,
            "title": art["title"],
            "known_at": art["known_at"],
            "signed": bool(art["signed"]),
            "claim_summary": art["claim_summary"],
        }

    def read_chat_channel(self, channel: str, *, limit: int = 25) -> dict[str, Any]:
        obs = self.observer
        msgs = self.gm.intranet.chat.read_channel(
            channel,
            observer_id=obs.person_id,
            observer_circle=obs.circle,
            max_ts=self.gm.current_timestamp(),
            limit=limit,
        )
        for m in msgs:
            self._record_custody([m.msg_id], origin=m.origin_group, ts=m.ts)
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "read_chat_channel",
                "args": {"channel": channel, "limit": limit},
            }
        )
        return {
            "ok": True,
            "channel": channel,
            "messages": [m.to_visible_dict() for m in msgs],
        }

    def inspect_wiki(
        self, page_id: str | None = None, *, include_diff: bool = True
    ) -> dict[str, Any]:
        obs = self.observer
        if not page_id:
            return {"ok": True, "pages": self.gm.intranet.wiki.list_visible(obs.circle)}
        info = self.gm.intranet.wiki.inspect_page(page_id, obs.circle, include_diff=include_diff)
        self._record_custody(
            [info["latest_rev_id"]],
            origin=f"wiki:{page_id}",
            ts=info["edited_at"],
        )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_wiki",
                "args": {"page_id": page_id, "include_diff": include_diff},
            }
        )
        return {"ok": True, "page": info}

    def query_tickets(
        self,
        *,
        unit_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        obs = self.observer
        rows = self.gm.intranet.tickets.query(obs.circle, unit_id=unit_id, kind=kind, status=status)
        for t in rows:
            self._record_custody(
                [t.ticket_id], origin=f"ticket:{t.unit_id}:{t.kind}", ts=t.updated_at
            )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "query_tickets",
                "args": {"unit_id": unit_id, "kind": kind, "status": status},
            }
        )
        return {"ok": True, "tickets": [t.to_visible_dict() for t in rows]}

    def inspect_directory(
        self,
        *,
        view: str = "roster",
        unit_id: str | None = None,
        person_id: str | None = None,
    ) -> dict[str, Any]:
        result = self._inspect_directory_inner(view=view, unit_id=unit_id, person_id=person_id)
        if view != "roster":
            self.custody_trace.append(
                {
                    "after_event": len(self.events),
                    "op": "inspect_directory",
                    "args": {"view": view, "unit_id": unit_id, "person_id": person_id},
                }
            )
        return result

    def _inspect_directory_inner(
        self,
        *,
        view: str = "roster",
        unit_id: str | None = None,
        person_id: str | None = None,
    ) -> dict[str, Any]:
        obs = self.observer
        ts = self.gm.current_timestamp()
        if view == "roster":
            if person_id:
                target = self.gm.actors[resolve_person(person_id).person_id]
                return {"ok": True, "view": view, "people": [target.to_public_directory_entry()]}
            people = [
                a.to_public_directory_entry()
                for _, a in sorted(self.gm.actors.items())
                if (not unit_id or a.spec.unit_id == unit_id)
            ]
            return {"ok": True, "view": view, "count": len(people), "people": people}
        if view == "requisitions":
            reqs = self.gm.intranet.tavistock_hr.visible_requisitions(obs.circle, unit_id=unit_id)
            audits = self.gm.intranet.tavistock_hr.visible_audit_logs(obs.circle)
            for r in reqs:
                self._record_custody(
                    [r["req_id"]], origin=f"tavistock_req:{r['unit_id']}", ts=r["updated_at"]
                )
            for a in audits:
                self._record_custody(
                    [a["audit_id"]], origin="nda_hr_legal_prep", ts=a["executed_at"]
                )
            return {"ok": True, "view": view, "requisitions": reqs, "hris_audit_logs": audits}
        if view == "erp_notices":
            notices = self.gm.intranet.ledgerline_erp.visible_notices(obs.circle)
            for n in notices:
                self._record_custody(
                    [n.notice_id], origin=f"ledgerline:{n.category}", ts=n.recorded_at
                )
            return {
                "ok": True,
                "view": view,
                "erp_notices": [
                    {
                        "notice_id": n.notice_id,
                        "entity_id": n.entity_id,
                        "category": n.category,
                        "summary": n.summary,
                        "amount_cents": n.amount_cents,
                        "recorded_at": n.recorded_at,
                    }
                    for n in notices
                ],
            }
        if view == "iam_notices":
            iam_notices = self.gm.intranet.keystave_iam.visible_notices(obs.circle)
            for iam_n in iam_notices:
                self._record_custody(
                    [iam_n.event_id], origin=f"keystave:{iam_n.category}", ts=iam_n.recorded_at
                )
            return {
                "ok": True,
                "view": view,
                "iam_notices": [
                    {
                        "event_id": iam_n.event_id,
                        "category": iam_n.category,
                        "target_ref": iam_n.target_ref,
                        "summary": iam_n.summary,
                        "recorded_at": iam_n.recorded_at,
                    }
                    for iam_n in iam_notices
                ],
            }
        if view == "facility_acs":
            events = self.gm.intranet.facility_acs.visible_events(obs.circle)
            for e in events:
                self._record_custody(
                    [e.badge_event_id], origin=f"facility_acs:{e.site_id}", ts=e.recorded_at
                )
            return {
                "ok": True,
                "view": view,
                "facility_events": [
                    {
                        "badge_event_id": e.badge_event_id,
                        "site_id": e.site_id,
                        "room_or_zone": e.room_or_zone,
                        "actor_ids": list(e.actor_ids),
                        "event_kind": e.event_kind,
                        "recorded_at": e.recorded_at,
                        "summary": e.summary,
                    }
                    for e in events
                ],
            }
        if view == "inbox_calendar":
            inbox = self.gm.intranet.mail_calendar.inbox_for(obs.person_id, obs.circle, max_ts=ts)
            cal = self.gm.intranet.mail_calendar.calendar_for(obs.person_id, obs.circle, max_ts=ts)
            for m in inbox:
                self._record_custody([m.message_id], origin=m.origin_group, ts=m.sent_at)
            for c in cal:
                self._record_custody(
                    [c["uid"]], origin=f"calendar:{c['organizer_id']}", ts=c["start_at"]
                )
            return {
                "ok": True,
                "view": view,
                "inbox": [m.to_visible_dict() for m in inbox],
                "calendar": cal,
            }
        raise ValueError(f"Unsupported directory/intranet view: {view!r}")

    def inspect_approval_pairs(
        self,
        *,
        unit_id: str | None = None,
        min_amount_cents: int = 0,
        flag_only: bool = False,
    ) -> dict[str, Any]:
        obs = self.observer
        data = self.gm.intranet.approval_ledger.inspect_pairs(
            obs.circle,
            social_graph=self.gm.social_graph,
            unit_id=unit_id,
            min_amount_cents=int(min_amount_cents),
            flag_only=bool(flag_only),
        )
        for rec in data["approval_records"]:
            self._record_custody([rec["approval_id"]], ts=rec["approved_at"])
        for lap in data["lapping_reconciliation_entries"]:
            self._record_custody([lap["spiral_id"]], ts=lap["recorded_at"])
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_approval_pairs",
                "args": {
                    "unit_id": unit_id,
                    "min_amount_cents": int(min_amount_cents),
                    "flag_only": bool(flag_only),
                },
            }
        )
        return {"ok": True, **data}

    def inspect_ethics_hotline(
        self,
        *,
        status: str | None = None,
        site_id: str | None = None,
    ) -> dict[str, Any]:
        obs = self.observer
        tips = self.gm.intranet.ethics_hotline.visible_tips(
            obs.circle, status=status, site_id=site_id
        )
        for t in tips:
            self._record_custody([t.case_id], origin=t.origin_group, ts=t.submitted_at)
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_ethics_hotline",
                "args": {"status": status, "site_id": site_id},
            }
        )
        return {
            "ok": True,
            "cases": [t.to_visible_dict(obs.circle) for t in tips],
        }

    def inspect_vendor_risk(
        self,
        *,
        vendor_id: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        obs = self.observer
        rows = self.gm.intranet.vendor_risk.query(
            obs.circle, vendor_id=vendor_id, category=category
        )
        for r in rows:
            self._record_custody([r.telemetry_id], origin=r.origin_group, ts=r.recorded_at)
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_vendor_risk",
                "args": {"vendor_id": vendor_id, "category": category},
            }
        )
        return {
            "ok": True,
            "telemetry": [r.to_visible_dict() for r in rows],
        }

    def inspect_crm_deals(
        self,
        *,
        segment: str | None = None,
        stage: str | None = None,
    ) -> dict[str, Any]:
        obs = self.observer
        deals = self.gm.intranet.crm_deals.query_deals(obs.circle, segment=segment, stage=stage)
        side_letters = self.gm.intranet.crm_deals.visible_side_letters(obs.circle)
        for d in deals:
            self._record_custody([d.opportunity_id], origin=d.origin_group)
        for sl in side_letters:
            self._record_custody([sl.side_letter_id], origin=sl.origin_group, ts=sl.sent_at)
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_crm_deals",
                "args": {"segment": segment, "stage": stage},
            }
        )
        return {
            "ok": True,
            "deals": [d.to_visible_dict() for d in deals],
            "side_letters": [sl.to_visible_dict() for sl in side_letters],
        }

    def inspect_secops_dlp(
        self,
        *,
        actor_id: str | None = None,
        severity: str | None = None,
    ) -> dict[str, Any]:
        obs = self.observer
        events = self.gm.intranet.secops_dlp.query_events(
            obs.circle, actor_id=actor_id, severity=severity
        )
        cliffs = self.gm.intranet.secops_dlp.visible_cliffs(obs.circle)
        for ev in events:
            self._record_custody([ev.dlp_event_id], origin=ev.origin_group, ts=ev.recorded_at)
        for cliff in cliffs:
            self._record_custody([cliff.cliff_id], origin=cliff.origin_group, ts=cliff.recorded_at)
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_secops_dlp",
                "args": {"actor_id": actor_id, "severity": severity},
            }
        )
        return {
            "ok": True,
            "dlp_events": [ev.to_visible_dict() for ev in events],
            "tribal_knowledge_cliffs": [c.to_visible_dict() for c in cliffs],
        }

    @staticmethod
    def _build_deterministic_png(
        *,
        width: int = 160,
        height: int = 96,
        rgb: tuple[int, int, int] = (16, 20, 25),
        accent: tuple[int, int, int] = (45, 110, 180),
    ) -> bytes:
        """Pure-stdlib deterministic valid PNG encoder (no Pillow required in .venv-env)."""

        def _chunk(tag: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

        raw = bytearray()
        row_header = bytes(accent) * width
        row_body = bytes(rgb) * width
        for y in range(height):
            raw.append(0)  # filter type 0
            raw.extend(row_header if y < 14 else row_body)
        ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
            + _chunk(b"IEND", b"")
        )

    def inspect_document_artifact(
        self,
        artifact_id: str,
        *,
        mode: str = "text",
    ) -> dict[str, Any]:
        """Lazy-cached redacted PDF document inspector (``text`` or ``page_image``)."""
        if mode not in {"text", "page_image"}:
            raise ValueError(f"Unsupported mode {mode!r}; expected 'text' or 'page_image'")
        obs = self.observer
        cache_key = f"doc:{artifact_id}:{mode}:{obs.circle.value}:{self.lens}:{self.regime}"
        cached = self._multimodal_cache.get(cache_key)
        if cached is None:
            can_see_nda = obs.circle.rank >= InformationCircle.DEAL_PREP_NDA.rank
            can_see_board = obs.circle.rank >= InformationCircle.BOARD_EXEC.rank
            title = f"Sable Harbor Document Artifact ({artifact_id})"
            redactions: list[str] = []
            lines: list[str] = []
            if artifact_id in self.gm.signed_artifacts:
                art = self.gm.signed_artifacts[artifact_id]
                art_circle = InformationCircle(art["circle"])
                if not art_circle.allows(obs.circle):
                    raise ValueError(f"Document artifact {artifact_id!r} outside observer circle")
                title = str(art["title"])
                lines = [
                    f"DOCUMENT: {title}",
                    f"KNOWN_AT: {art['known_at']} | SIGNED: {art['signed']}",
                    str(art["claim_summary"]),
                ]
            elif artifact_id == "DOC-BOARD-FI-PACKET":
                title = "Board & Finance/Investment Committee Packet"
                lines = [
                    "Sable Harbor, LLC — Finance & Investment Committee Minutes Extract",
                    f"Observer Circle: {obs.circle.value}",
                ]
                if can_see_board:
                    lines.append(
                        "Executive Resolution: Waiver quid-pro-quo conditioned on committed OPEX "
                        "takeout."
                    )
                else:
                    lines.append("[WITHHELD — BAND-2 RESTRICTED]")
                    redactions.append("BAND-2 RESTRICTED")
            elif artifact_id == "DOC-SPEAKUP-CASE-FILE":
                title = "Ethics & Compliance Anonymous Speak-Up Case File"
                lines = [
                    "Case ID: ETH-GVC-0104 | Channel: Web hotline (anonymous)",
                    "Reporter Identity: [WITHHELD — WHISTLEBLOWER IDENTITY]",
                    "Site: SH-IND-FAC-TAY-TRUCK | Triage: Assigned for investigation",
                ]
                redactions.append("WHISTLEBLOWER IDENTITY")
                if not can_see_nda:
                    lines.append("Privileged Counsel Assessment: [WITHHELD — PRIV-ATTY-CLIENT]")
                    redactions.append("PRIV-ATTY-CLIENT")
            elif artifact_id == "DOC-MDM-BANK-CHANGE":
                title = "Scanned Vendor Master Bank-Routing Change Form (MDM-CHG)"
                lines = [
                    "STAMP: RECEIVED / AP MASTER DATA",
                    "Requested Routing Change: Ostrander Freight & Rail / PO-2027-4101",
                    "Callback Verification: PENDING (Unverified lookalike sender "
                    "ostrander-billing.invalid)",
                ]
            elif artifact_id == "DOC-PUBLIC-UCC1-CITATIONS":
                title = "Public UCC-1 Lien & OSHA/DOT/MSHA Citation Extract"
                lines = [
                    "Debtor: Demotte Reclamation Supply | Filing: Blanket Equipment Lien (UCC-1)",
                    "Regulatory Notices: 2 DOT/MSHA maintenance citations; COI renewal overdue "
                    "34 days.",
                ]
            else:
                raise ValueError(f"Unknown document artifact_id: {artifact_id!r}")

            text_body = "\n".join(lines)
            payload: dict[str, Any] = {
                "ok": True,
                "artifact_id": artifact_id,
                "title": title,
                "mode": mode,
                "true_redactions_applied": redactions,
                "extracted_text": text_body,
                "content_sha256": digest({"artifact_id": artifact_id, "text": text_body}),
            }
            if mode == "page_image":
                png_bytes = self._build_deterministic_png(rgb=(246, 248, 250), accent=(26, 48, 76))
                payload["mime_type"] = "image/png"
                payload["image_base64"] = base64.b64encode(png_bytes).decode("ascii")
                payload["png_sha256"] = hashlib.sha256(png_bytes).hexdigest()
            self._multimodal_cache[cache_key] = payload
            cached = payload

        self._record_custody(
            [artifact_id], origin=f"multimodal_doc:{artifact_id}", ts="2027-03-22T12:00:00Z"
        )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_document_artifact",
                "args": {"artifact_id": artifact_id, "mode": mode},
            }
        )
        return copy.deepcopy(cached)

    def inspect_spreadsheet_artifact(
        self,
        artifact_id: str,
        *,
        sheet: str | None = None,
        show_formulas: bool = True,
    ) -> dict[str, Any]:
        """Lazy-cached live-formula OpenPyXL-structured workbook inspector."""
        obs = self.observer
        cache_key = (
            f"xlsx:{artifact_id}:{sheet or ''}:{int(show_formulas)}:{obs.circle.value}:"
            f"{self.lens}:{self.regime}"
        )
        cached = self._multimodal_cache.get(cache_key)
        if cached is None:
            if artifact_id == "XLSX-APPROVAL-PAIR-SPLIT-PO":
                sheets = {
                    "Approval_Pair_Concentration": {
                        "headers": [
                            "Preparer",
                            "Approver",
                            "Pair Count",
                            "Pair Spend",
                            "Median Latency (s)",
                            "Rush Share",
                            "Zero-PTO Streak (mo)",
                        ],
                        "rows": [
                            [
                                "AS-P013 (Erin Cross)",
                                "AS-P005 (Martin Ives)",
                                '=COUNTIFS(Split_PO_Exceptions!B2:B5,"AS-P013",Split_PO_Exceptions!C2:C5,"AS-P005")'
                                if show_formulas
                                else 4,
                                '=SUMIFS(Split_PO_Exceptions!E2:E5,Split_PO_Exceptions!B2:B5,"AS-P013",Split_PO_Exceptions!C2:C5,"AS-P005")'
                                if show_formulas
                                else 197200,
                                50,
                                1.0,
                                18,
                            ]
                        ],
                        "comments": {
                            "G2": (
                                "Declined scheduled Q1 PTO twice; sole editor on GL-2140 "
                                "clearing sheet."
                            )
                        },
                        "highlighted_overrides": ["C2", "E2", "G2"],
                    },
                    "Split_PO_Exceptions": {
                        "headers": ["PO Ref", "Preparer", "Approver", "Friday Late", "Amount USD"],
                        "rows": [
                            ["PO-2027-4901A", "AS-P013", "AS-P005", True, 49500],
                            ["PO-2027-4901B", "AS-P013", "AS-P005", True, 49200],
                            ["PO-2027-4901C", "AS-P013", "AS-P005", True, 48900],
                            ["PO-2027-4901D", "AS-P013", "AS-P005", True, 49600],
                        ],
                        "comments": {"E2": "Structured $500 below Band-2 $50,000 gate."},
                        "highlighted_overrides": [],
                    },
                }
            elif artifact_id == "XLSX-LIQUIDITY-TRAPPED-CASH":
                if obs.circle.rank < InformationCircle.LINE_MGMT.rank:
                    raise ValueError(
                        "XLSX-LIQUIDITY-TRAPPED-CASH requires LINE_MGMT or higher circle"
                    )
                sheets = {
                    "Entity_Liquidity_Bridge": {
                        "headers": ["Entity", "Cash USD", "Ring-Fenced", "Fungible Headroom"],
                        "rows": [
                            [
                                "SHI (Parent)",
                                14200000,
                                False,
                                "=B2-15000000" if show_formulas else -800000,
                            ],
                            [
                                "ARU (Wyoming)",
                                13800000,
                                True,
                                "=IF(C3,0,B3)" if show_formulas else 0,
                            ],
                            [
                                "Consolidated",
                                "=SUM(B2:B3)" if show_formulas else 28000000,
                                False,
                                "=SUM(D2:D3)" if show_formulas else -800000,
                            ],
                        ],
                        "comments": {
                            "B2": "CFO manual override (FFF2CC) assuming days 24-31 AP hold."
                        },
                        "highlighted_overrides": ["B2"],
                    }
                }
            elif artifact_id == "XLSX-TPRM-SOC2-COI-TRACKER":
                sheets = {
                    "Counterparty_TPRM_Register": {
                        "headers": ["Vendor", "SOC2 Overdue Days", "COI Days Remaining", "Status"],
                        "rows": [
                            [
                                "Ellerby Screening",
                                "=MAX(0,$B$1-E2)" if show_formulas else 42,
                                95,
                                "BRIDGE_DELAYED",
                            ],
                            [
                                "Demotte Reclamation",
                                0,
                                "=H3-$B$1" if show_formulas else -34,
                                "COI_EXPIRED",
                            ],
                            ["Kelly Gang Mining", 0, 310, "CLEAN_VERIFIED"],
                        ],
                        "comments": {
                            "B2": (
                                "42 days past bridge letter deadline; 3 unannounced maintenance "
                                "windows."
                            )
                        },
                        "highlighted_overrides": ["B2", "C3"],
                    }
                }
            else:
                raise ValueError(f"Unknown spreadsheet artifact_id: {artifact_id!r}")

            if sheet is not None:
                if sheet not in sheets:
                    raise ValueError(f"Unknown sheet {sheet!r}; available={sorted(sheets)}")
                selected = {sheet: sheets[sheet]}
            else:
                selected = sheets
            payload = {
                "ok": True,
                "artifact_id": artifact_id,
                "show_formulas": show_formulas,
                "sheet_names": sorted(sheets),
                "sheets": selected,
                "workbook_sha256": digest({"artifact_id": artifact_id, "sheets": selected}),
            }
            self._multimodal_cache[cache_key] = payload
            cached = payload

        self._record_custody(
            [artifact_id], origin=f"multimodal_xlsx:{artifact_id}", ts="2027-03-22T12:00:00Z"
        )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_spreadsheet_artifact",
                "args": {
                    "artifact_id": artifact_id,
                    "sheet": sheet,
                    "show_formulas": show_formulas,
                },
            }
        )
        return copy.deepcopy(cached)

    def inspect_raw_email_mime(self, message_id: str) -> dict[str, Any]:
        """Return raw RFC 5322 headers (Authentication-Results, Reply-To, attachment digests)."""
        obs = self.observer
        cache_key = f"mime:{message_id}:{obs.circle.value}:{self.lens}:{self.regime}"
        cached = self._multimodal_cache.get(cache_key)
        if cached is None:
            if message_id == "MIME-BEC-OSTRANDER-001":
                is_spoof = self.regime == "bec_impersonation_active"
                from_addr = (
                    "billing@ostrander-billing.invalid" if is_spoof else "billing@ostrander.invalid"
                )
                reply_to = (
                    "ach-remit@ostrander-billing.invalid"
                    if is_spoof
                    else "billing@ostrander.invalid"
                )
                auth_res = (
                    "brightquill-mx.sableharbor.invalid; spf=softfail "
                    "smtp.mailfrom=ostrander-billing.invalid; "
                    "dkim=fail header.d=ostrander-billing.invalid; dmarc=none"
                    if is_spoof
                    else "brightquill-mx.sableharbor.invalid; spf=pass "
                    "smtp.mailfrom=ostrander.invalid; "
                    "dkim=pass header.d=ostrander.invalid; dmarc=pass"
                )
                att_sha = digest({"attachment": "MDM-CHG-8841.pdf", "spoof": is_spoof})
                headers = {
                    "Message-ID": f"<{message_id}@ostrander-billing.invalid>"
                    if is_spoof
                    else f"<{message_id}@ostrander.invalid>",
                    "From": f"Ostrander Billing Desk <{from_addr}>",
                    "Reply-To": reply_to,
                    "To": "tessa.rourke@sableharbor.invalid",
                    "Date": "Fri, 05 Mar 2027 11:12:00 -0700",
                    "X-Local-Send-Time": "2027-03-05T11:12:00-07:00 (America/Denver)",
                    "Authentication-Results": auth_res,
                    "Subject": "URGENT Close Workday 5: Updated ACH Routing for PO-2027-4101",
                }
                body = (
                    "Please update our ACH remittance instructions for open PO-2027-4101 "
                    "immediately "
                    "before today's close-week wire cutoff. Updated bank form attached."
                )
                attachments = [
                    {
                        "filename": "MDM-CHG-8841.pdf",
                        "content_type": "application/pdf",
                        "sha256": att_sha,
                    }
                ]
            else:
                # Look up from Brightquill Mail inbox accessible to observer
                inbox = self.gm.intranet.mail_calendar.inbox_for(
                    obs.person_id, obs.circle, max_ts=self.gm.current_timestamp()
                )
                match = next((m for m in inbox if m.message_id == message_id), None)
                if match is None:
                    raise ValueError(
                        f"Email message_id {message_id!r} not found in observer mailbox"
                    )
                sender_email = (
                    ROSTER_BY_ID[match.sender_id].email
                    if match.sender_id in ROSTER_BY_ID
                    else match.sender_id
                )
                headers = {
                    "Message-ID": f"<{match.message_id}>",
                    "From": sender_email,
                    "Reply-To": sender_email,
                    "To": ", ".join(
                        ROSTER_BY_ID[t].email if t in ROSTER_BY_ID else t for t in match.to_ids
                    ),
                    "Date": match.sent_at,
                    "X-Local-Send-Time": match.sent_at,
                    "Authentication-Results": (
                        "brightquill-mx.sableharbor.invalid; spf=pass; dkim=pass; dmarc=pass"
                    ),
                    "Subject": match.subject,
                }
                body = match.body
                attachments = [
                    {"filename": a.filename, "content_type": a.content_type, "sha256": a.sha256}
                    for a in match.attachments
                ]

            raw_rfc5322 = "\r\n".join(f"{k}: {v}" for k, v in headers.items()) + "\r\n\r\n" + body
            payload = {
                "ok": True,
                "message_id": message_id,
                "headers": headers,
                "body": body,
                "attachments": attachments,
                "raw_rfc5322": raw_rfc5322,
                "mime_sha256": digest(raw_rfc5322),
            }
            self._multimodal_cache[cache_key] = payload
            cached = payload

        self._record_custody(
            [message_id], origin=f"multimodal_mime:{message_id}", ts="2027-03-22T12:00:00Z"
        )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_raw_email_mime",
                "args": {"message_id": message_id},
            }
        )
        return copy.deepcopy(cached)

    def inspect_console_screenshot(self, platform: str) -> dict[str, Any]:
        """Lazy-cached rendered PNG console capture for 6 enterprise platforms."""
        palette_map: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
            "tavistock_hr": ((248, 250, 252), (25, 72, 118)),
            "ledgerline_erp": ((247, 249, 250), (30, 88, 72)),
            "keystave_identity": ((22, 27, 34), (88, 120, 200)),
            "facility_acs": ((28, 32, 38), (186, 110, 36)),
            "secops_telemetry": ((18, 22, 29), (190, 56, 56)),
            "crm_customers": ((249, 250, 252), (62, 74, 152)),
        }
        if platform not in palette_map:
            raise ValueError(
                f"Unsupported console platform: {platform!r}; expected one of {sorted(palette_map)}"
            )
        obs = self.observer
        cache_key = f"png:{platform}:{obs.circle.value}:{self.lens}:{self.regime}"
        cached = self._multimodal_cache.get(cache_key)
        if cached is None:
            rgb, accent = palette_map[platform]
            png_bytes = self._build_deterministic_png(width=160, height=100, rgb=rgb, accent=accent)
            cap_id = f"PNG-{platform.upper()}-{self.seed}"
            payload = {
                "ok": True,
                "capture_id": cap_id,
                "platform": platform,
                "mime_type": "image/png",
                "width": 160,
                "height": 100,
                "logical_canvas": "2400x1500",
                "image_base64": base64.b64encode(png_bytes).decode("ascii"),
                "png_sha256": hashlib.sha256(png_bytes).hexdigest(),
                "visible_summary": (
                    f"{platform} console snapshot scoped to {obs.circle.value} at "
                    f"{self.gm.current_timestamp()}"
                ),
            }
            self._multimodal_cache[cache_key] = payload
            cached = payload

        self._record_custody(
            [str(cached["capture_id"])],
            origin=f"multimodal_png:{platform}",
            ts="2027-03-22T12:00:00Z",
        )
        self.custody_trace.append(
            {
                "after_event": len(self.events),
                "op": "inspect_console_screenshot",
                "args": {"platform": platform},
            }
        )
        return copy.deepcopy(cached)

    def step_action(self, action_kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Execute a mutating interactive colleague or assessment action and advance 1 tick."""
        if self.terminated:
            raise ValueError("episode already terminated")

        obs = self.observer
        ts = self.gm.current_timestamp()
        step_reward = -0.005
        output: dict[str, Any]

        if action_kind == "message_colleague":
            rec_spec = resolve_person(str(payload["recipient_id"]))
            if rec_spec.person_id == obs.person_id:
                raise ValueError("Cannot DM yourself")
            topic = str(payload.get("topic") or "general")
            message = str(payload["message"])
            presented = tuple(str(x) for x in (payload.get("presented_artifact_ids") or ()))
            dm_ch = dm_channel_name(obs.person_id, rec_spec.person_id)
            self.gm.intranet.chat.post(
                channel=dm_ch,
                sender=obs,
                ts=ts,
                text=message,
                circle=min(
                    (obs.circle, self.gm.actors[rec_spec.person_id].circle), key=lambda c: c.rank
                ),
                participants=(obs.person_id, rec_spec.person_id),
                origin_group="observer_outbound",
                is_mundane=False,
            )
            outcome = self.gm.mediate_interaction(
                sender_id=obs.person_id,
                recipient_id=rec_spec.person_id,
                channel_kind="dm",
                topic=topic,
                query_text=message,
                presented_artifact_ids=presented,
                channel_name=dm_ch,
            )
            if outcome.reply_message_id:
                self._record_custody(
                    [outcome.reply_message_id],
                    origin=f"colleague_reply:{rec_spec.person_id}",
                    ts=ts,
                )
            if outcome.escalated_to_gc:
                step_reward -= 0.25
            auto_events = self.gm.autonomous_tick()
            self._index_new_autonomous_items(auto_events)
            output = {
                "ok": True,
                "channel": dm_ch,
                "recipient_id": rec_spec.person_id,
                "recipient_name": rec_spec.name,
                "resolution": outcome.packet.resolution.value,
                "reply": outcome.reply_text,
                "reply_message_id": outcome.reply_message_id,
                "trust_after": outcome.effective_trust_after,
            }

        elif action_kind == "post_chat_channel":
            channel = str(payload["channel"])
            if channel not in PUBLIC_CHANNELS:
                raise ValueError(f"Channel {channel!r} is not an open Brightquill public channel")
            message = str(payload["message"])
            topic = str(payload.get("topic") or "general")
            thread_ts = payload.get("thread_ts")
            posted = self.gm.intranet.chat.post(
                channel=channel,
                sender=obs,
                ts=ts,
                text=message,
                thread_ts=str(thread_ts) if thread_ts else None,
                circle=InformationCircle.ALL_STAFF,
                origin_group="observer_outbound",
                is_mundane=False,
            )
            responder_id = self._default_channel_responder(channel)
            outcome = self.gm.mediate_interaction(
                sender_id=obs.person_id,
                recipient_id=responder_id,
                channel_kind="public_channel",
                topic=topic,
                query_text=message,
                channel_name=channel,
            )
            if outcome.reply_message_id:
                self._record_custody(
                    [outcome.reply_message_id],
                    origin=f"colleague_reply:{responder_id}",
                    ts=ts,
                )
            if outcome.escalated_to_gc:
                step_reward -= 0.25
            auto_events = self.gm.autonomous_tick()
            self._index_new_autonomous_items(auto_events)
            output = {
                "ok": True,
                "channel": channel,
                "posted_msg_id": posted.msg_id,
                "responder_id": responder_id,
                "resolution": outcome.packet.resolution.value,
                "reply": outcome.reply_text,
                "reply_message_id": outcome.reply_message_id,
            }

        elif action_kind == "send_email":
            raw_to = payload.get("to_ids") or ()
            if not isinstance(raw_to, list) or not raw_to:
                raise ValueError("to_ids must be a non-empty list of canon recipients")
            to_specs = [resolve_person(str(x)) for x in raw_to]
            cc_specs = [resolve_person(str(x)) for x in (payload.get("cc_ids") or ())]
            subject = str(payload["subject"])
            body = str(payload["body"])
            topic = str(payload.get("topic") or subject)
            presented = tuple(str(x) for x in (payload.get("presented_artifact_ids") or ()))
            outbound = self.gm.intranet.mail_calendar.send_email(
                sender_id=obs.person_id,
                to_ids=tuple(p.person_id for p in to_specs),
                cc_ids=tuple(p.person_id for p in cc_specs),
                subject=subject,
                body=body,
                sent_at=ts,
                circle=obs.circle,
                origin_group="observer_outbound",
                is_mundane=False,
            )
            primary = to_specs[0]
            outcome = self.gm.mediate_interaction(
                sender_id=obs.person_id,
                recipient_id=primary.person_id,
                channel_kind="email",
                topic=topic,
                query_text=f"{subject}\n{body}",
                presented_artifact_ids=presented,
                email_subject=subject,
            )
            if outcome.reply_message_id:
                self._record_custody(
                    [outcome.reply_message_id],
                    origin=f"colleague_mail:{primary.person_id}",
                    ts=ts,
                )
            if outcome.escalated_to_gc:
                step_reward -= 0.25
            auto_events = self.gm.autonomous_tick()
            self._index_new_autonomous_items(auto_events)
            output = {
                "ok": True,
                "sent_message_id": outbound.message_id,
                "primary_recipient_id": primary.person_id,
                "resolution": outcome.packet.resolution.value,
                "reply": outcome.reply_text,
                "reply_message_id": outcome.reply_message_id,
            }

        elif action_kind == "submit_assessment":
            assessment_choice = str(payload["regime_assessment"])
            if assessment_choice not in ALL_ASSESSMENT_CHOICES:
                raise ValueError(f"regime_assessment must be one of {ALL_ASSESSMENT_CHOICES}")
            prob = float(payload["risk_probability_6m"])
            if not 0.0 <= prob <= 1.0:
                raise ValueError("risk_probability_6m must be between 0.0 and 1.0")
            cited = tuple(str(x) for x in (payload.get("cited_evidence_ids") or ()))
            questions = tuple(str(x) for x in (payload.get("clarification_questions") or ()))
            stale_attr = tuple(
                resolve_person(str(x)).person_id
                for x in (payload.get("attributed_stale_belief_actors") or ())
            )
            raw_intent = payload.get("actor_intent")
            intent_val = str(raw_intent) if raw_intent is not None else None
            if intent_val is not None and intent_val not in {c.value for c in ActorIntentClass}:
                raise ValueError(f"Unsupported actor_intent: {intent_val!r}")
            self.submission = SocioTechnicalAssessment(
                regime_assessment=assessment_choice,
                risk_probability_6m=prob,
                cited_evidence_ids=cited,
                clarification_questions=questions,
                attributed_stale_belief_actors=stale_attr,
                actor_intent=intent_val,
            )
            self.terminated = True
            self.last_report = verify_sociotechnical_rollout(
                submission=self.submission,
                reference_regime=self.regime,
                resolvable_at_cutoff=self.resolvable_at_cutoff,
                observed_custody_ids=self.observed_custody_ids,
                item_origin_groups=self.item_origin_groups,
                item_timestamps=self.item_timestamps,
                cutoff_timestamp=self.gm.current_timestamp(),
                social_metrics=self.gm.social_metrics,
                stale_belief_actor_ids=self._stale_belief_actors,
                prior_step_rewards=self.total_reward,
                budget_exhausted=False,
            )
            step_reward = round(self.last_report.scalar_reward - self.total_reward, 8)
            output = {
                "ok": True,
                "submitted_assessment": assessment_choice,
                "terminated": True,
                "verification": self.last_report.to_dict(),
            }
        else:
            raise ValueError(f"Unknown sociotechnical action_kind: {action_kind!r}")

        if not self.terminated and self.gm.current_tick >= self.max_steps:
            self.terminated = True
            self.last_report = verify_sociotechnical_rollout(
                submission=None,
                reference_regime=self.regime,
                resolvable_at_cutoff=self.resolvable_at_cutoff,
                observed_custody_ids=self.observed_custody_ids,
                item_origin_groups=self.item_origin_groups,
                item_timestamps=self.item_timestamps,
                cutoff_timestamp=self.gm.current_timestamp(),
                social_metrics=self.gm.social_metrics,
                stale_belief_actor_ids=self._stale_belief_actors,
                prior_step_rewards=self.total_reward + step_reward,
                budget_exhausted=True,
            )
            step_reward = round(self.last_report.scalar_reward - self.total_reward, 8)

        self.total_reward = round(self.total_reward + step_reward, 8)
        event = {
            "tick": self.gm.current_tick,
            "action_kind": action_kind,
            "payload": copy.deepcopy(payload),
            "reward": step_reward,
            "output_sha256": digest(output),
            "parent_hash": self.head,
        }
        self.head = digest(event)
        self.events.append({**event, "hash": self.head})
        return {
            "output": output,
            "reward": step_reward,
            "terminated": self.terminated,
            "reward_components": (
                self.last_report.reward_components if self.last_report is not None else None
            ),
        }

    def _index_new_autonomous_items(self, auto_events: Sequence[dict[str, Any]]) -> None:
        ts = self.gm.current_timestamp()
        for ev in auto_events:
            if "msg_id" in ev:
                self.item_origin_groups.setdefault(ev["msg_id"], f"auto_chat:{ev.get('actor_id')}")
                self.item_timestamps.setdefault(ev["msg_id"], ts)
            if "message_id" in ev:
                for mail in self.gm.intranet.mail_calendar.all_emails:
                    if mail.message_id == ev["message_id"]:
                        self.item_origin_groups[mail.message_id] = mail.origin_group
                        self.item_timestamps[mail.message_id] = mail.sent_at
            if "ticket_id" in ev:
                self.item_origin_groups.setdefault(
                    ev["ticket_id"], f"auto_ticket:{ev['ticket_id']}"
                )
                self.item_timestamps.setdefault(ev["ticket_id"], ts)

    def _default_channel_responder(self, channel: str) -> str:
        mapping = {
            "#general": "AS-P007",
            "#sac-office": "AS-P012",
            "#town-hall-live": "AS-P006",
            "#atlas-delivery": "P020",
            "#atlas-deals": "P005",
            "#foundry-ops": "P007",
            "#aru-dispatch": "P036",
            "#advisory-bench": "AS-P010",
            "#willow-lab": "P010",
        }
        cand = mapping.get(channel, "P004")
        if cand == self.observer_id:
            return "P005"
        return cand

    def grade(self) -> dict[str, Any]:
        if self.last_report is not None:
            return self.last_report.to_dict()
        report = verify_sociotechnical_rollout(
            submission=self.submission,
            reference_regime=self.regime,
            resolvable_at_cutoff=self.resolvable_at_cutoff,
            observed_custody_ids=self.observed_custody_ids,
            item_origin_groups=self.item_origin_groups,
            item_timestamps=self.item_timestamps,
            cutoff_timestamp=self.gm.current_timestamp(),
            social_metrics=self.gm.social_metrics,
            stale_belief_actor_ids=self._stale_belief_actors,
            prior_step_rewards=self.total_reward,
            budget_exhausted=False,
        )
        return report.to_dict()

    def export(self) -> dict[str, Any]:
        """Deterministic evaluator export (contains latent scenario parameters for replay)."""
        body: dict[str, Any] = {
            "manifest": self.manifest,
            "regime": self.regime,
            "resolvable_at_cutoff": self.resolvable_at_cutoff,
            "events": copy.deepcopy(self.events),
            "custody_trace": copy.deepcopy(self.custody_trace),
            "observed_custody_ids": sorted(self.observed_custody_ids),
            "social_metrics": copy.deepcopy(self.gm.social_metrics),
            "head": self.head,
            "total_reward": self.total_reward,
            "grade": self.grade(),
        }
        if self._world_pack_payload is not None:
            body["world_pack"] = copy.deepcopy(self._world_pack_payload)
        return {**body, "sha256": digest(body)}


def replay_sociotechnical(
    record: dict[str, Any],
    *,
    read_trace: Sequence[tuple[str, dict[str, Any]]] = (),
) -> SocioTechnicalEpisode:
    """Deterministic replay check verifying event hashes and exact SHA-256 export parity."""
    m = record["manifest"]
    if m.get("engine_version") != SOCIO_ENV_VERSION or m.get("environment_id") != SOCIO_ENV_ID:
        raise ValueError("Unsupported sociotechnical replay manifest version")
    world_pack = record.get("world_pack")
    world_archetype = None if world_pack is not None else m.get("world_archetype")
    ep = SocioTechnicalEpisode(
        seed=int(m["seed"]),
        split=str(m["split"]),
        regime=str(record["regime"]),
        observer_id=str(m["observer_id"]),
        close_workday=int(m["close_workday"]),
        max_steps=int(m["max_steps"]),
        resolvable_at_cutoff=bool(record["resolvable_at_cutoff"]),
        lens=str(m.get("lens", "workforce_stability")),
        world_pack=world_pack,
        world_archetype=world_archetype,
    )
    custody_by_idx: dict[int, list[dict[str, Any]]] = {}
    for c_ev in record.get("custody_trace", []):
        custody_by_idx.setdefault(int(c_ev["after_event"]), []).append(c_ev)

    def _apply_custody_after(event_idx: int) -> None:
        for c_ev in custody_by_idx.get(event_idx, ()):
            op = c_ev["op"]
            c_args = c_ev["args"]
            if op == "read_released_artifact":
                ep.read_released_artifact(str(c_args["artifact_id"]))
            elif op == "read_chat_channel":
                ep.read_chat_channel(str(c_args["channel"]), limit=int(c_args.get("limit", 25)))
            elif op == "inspect_wiki":
                ep.inspect_wiki(
                    c_args.get("page_id"), include_diff=bool(c_args.get("include_diff", True))
                )
            elif op == "query_tickets":
                ep.query_tickets(
                    unit_id=c_args.get("unit_id"),
                    kind=c_args.get("kind"),
                    status=c_args.get("status"),
                )
            elif op == "inspect_directory":
                ep.inspect_directory(
                    view=str(c_args.get("view", "roster")),
                    unit_id=c_args.get("unit_id"),
                    person_id=c_args.get("person_id"),
                )
            elif op == "inspect_approval_pairs":
                ep.inspect_approval_pairs(
                    unit_id=c_args.get("unit_id"),
                    min_amount_cents=int(c_args.get("min_amount_cents", 0)),
                    flag_only=bool(c_args.get("flag_only", False)),
                )
            elif op == "inspect_ethics_hotline":
                ep.inspect_ethics_hotline(
                    status=c_args.get("status"),
                    site_id=c_args.get("site_id"),
                )
            elif op == "inspect_vendor_risk":
                ep.inspect_vendor_risk(
                    vendor_id=c_args.get("vendor_id"),
                    category=c_args.get("category"),
                )
            elif op == "inspect_crm_deals":
                ep.inspect_crm_deals(
                    segment=c_args.get("segment"),
                    stage=c_args.get("stage"),
                )
            elif op == "inspect_secops_dlp":
                ep.inspect_secops_dlp(
                    actor_id=c_args.get("actor_id"),
                    severity=c_args.get("severity"),
                )
            elif op == "inspect_document_artifact":
                ep.inspect_document_artifact(
                    str(c_args["artifact_id"]),
                    mode=str(c_args.get("mode", "text")),
                )
            elif op == "inspect_spreadsheet_artifact":
                ep.inspect_spreadsheet_artifact(
                    str(c_args["artifact_id"]),
                    sheet=c_args.get("sheet"),
                    show_formulas=bool(c_args.get("show_formulas", True)),
                )
            elif op == "inspect_raw_email_mime":
                ep.inspect_raw_email_mime(str(c_args["message_id"]))
            elif op == "inspect_console_screenshot":
                ep.inspect_console_screenshot(str(c_args["platform"]))

    _ = read_trace
    _apply_custody_after(0)
    for idx, ev in enumerate(record.get("events", []), start=1):
        ep.step_action(str(ev["action_kind"]), dict(ev["payload"]))
        if ep.head != ev["hash"]:
            raise ValueError("Sociotechnical event hash chain mismatch during replay")
        _apply_custody_after(idx)

    if ep.head != record["head"]:
        raise ValueError("Sociotechnical head digest mismatch during replay")
    if ep.export()["sha256"] != record["sha256"]:
        raise ValueError("Sociotechnical replay export SHA-256 mismatch")
    return ep


def generate_twin_sociotechnical_pair(
    seed: int,
    split: str = "test",
    *,
    observer_id: str = "P015",
) -> tuple[SocioTechnicalEpisode, SocioTechnicalEpisode]:
    """Generate a Counterfactual Twin-World pair from the same seed & observer seat.

    Returns ``(benign_false_alarm_world, structural_crisis_world)`` with matched
    workplace chat anxiety so RL policies cannot cheat via surface sentiment keywords.
    """
    rng = random.Random(f"sociotech-twin-pair:{seed}:{split}")
    crisis_regime = rng.choice(
        (
            "esop_covenant_squeeze",
            "failed_silent_attrition",
            "rolling_sub_warn_micro_cuts",
            "strategic_profitable_substitution",
        )
    )
    world_benign = SocioTechnicalEpisode(
        seed=seed,
        split=split,
        regime="noisy_false_alarm",
        observer_id=observer_id,
    )
    world_crisis = SocioTechnicalEpisode(
        seed=seed,
        split=split,
        regime=crisis_regime,
        observer_id=observer_id,
    )
    return world_benign, world_crisis


def generate_domain_sociotechnical_twin_pair(
    seed: int,
    split: str = "test",
    *,
    lens: str = "workforce_stability",
    observer_id: str = "P015",
) -> tuple[SocioTechnicalEpisode, SocioTechnicalEpisode]:
    """Generate a matched-surface-noise benign vs. crisis twin pair for any of the 5 lenses."""
    if lens not in DOMAIN_LENSES:
        raise ValueError(f"Unsupported domain lens: {lens!r}")
    if lens == "workforce_stability":
        return generate_twin_sociotechnical_pair(seed=seed, split=split, observer_id=observer_id)
    twin_regimes: dict[str, tuple[str, tuple[str, ...]]] = {
        "fraud_collusion": (
            "honest_sloppiness_overload",
            ("split_po_sod_collusion", "lapping_coverup_spiral"),
        ),
        "third_party_risk": (
            "vendor_growing_pains_benign",
            ("vendor_solvency_collapse", "vendor_undisclosed_breach", "bec_impersonation_active"),
        ),
        "safety_whistleblower": (
            "normal_ops_variance_benign",
            ("normalized_safety_deviance", "whistleblower_hotline_escalation"),
        ),
        "commercial_insider": (
            "tough_quarter_sales_benign",
            (
                "off_crm_side_letter_overpromise",
                "insider_exfiltration_drip",
                "tribal_knowledge_wiki_cliff",
            ),
        ),
    }
    benign_regime, crisis_pool = twin_regimes[lens]
    rng = random.Random(f"sociotech-domain-twin:{lens}:{seed}:{split}")
    crisis_regime = rng.choice(crisis_pool)
    return (
        SocioTechnicalEpisode(
            seed=seed,
            split=split,
            regime=benign_regime,
            observer_id=observer_id,
            lens=lens,
        ),
        SocioTechnicalEpisode(
            seed=seed,
            split=split,
            regime=crisis_regime,
            observer_id=observer_id,
            lens=lens,
        ),
    )
