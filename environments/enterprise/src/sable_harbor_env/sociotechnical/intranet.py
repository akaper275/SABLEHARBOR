"""Millisecond copy-on-write forkable 7-app enterprise intranet state.

Models Brightquill Chat, Brightquill Mail & Calendar, Pinakes Internal Wiki (with
revision diffs and outdated-runbook banners), HarborTrack Ticket Board (with
roadmap->runbook decay and AARs), Tavistock HR, Ledgerline ERP, Keystave IAM, and
FacilityACS (pinned to ``SPACE_REGISTER.json``), seeded with a >=90% mundane
work/life baseline plus realistic benign human false alarms.
"""

from __future__ import annotations

import difflib
import random
from dataclasses import dataclass, field
from typing import Any

from .fraud_collusion import ApprovalLedgerView, build_fraud_collusion_scenario_data
from .state import (
    ROSTER_BY_ID,
    SITES_BY_ID,
    ActorEpistemicState,
    FactRecord,
    InformationCircle,
)
from .whistleblower_insider import (
    CommercialDealsView,
    EthicsHotlineView,
    SecOpsDLPView,
    VendorRiskView,
    build_commercial_insider_scenario_data,
    build_vendor_risk_scenario_data,
    build_whistleblower_scenario_data,
)

PUBLIC_CHANNELS: tuple[str, ...] = (
    "#general",
    "#sac-office",
    "#town-hall-live",
    "#atlas-delivery",
    "#atlas-deals",
    "#foundry-ops",
    "#aru-dispatch",
    "#advisory-bench",
    "#willow-lab",
)


@dataclass(frozen=True)
class ChatMessage:
    msg_id: str
    channel: str
    sender_id: str
    sender_handle: str
    ts: str
    local_tz: str
    text: str
    thread_ts: str | None = None
    reactions: tuple[tuple[str, tuple[str, ...]], ...] = ()
    edited_ts: str | None = None
    subtype: str = "message"
    deactivated_sender: bool = False
    circle: InformationCircle = InformationCircle.ALL_STAFF
    participants: tuple[str, ...] = ()
    fact_ids: tuple[str, ...] = ()
    origin_group: str = "mundane_baseline"
    is_mundane: bool = True

    def to_visible_dict(self) -> dict[str, Any]:
        body = (
            "[Message removed under 90-day Brightquill chat retention policy]"
            if self.subtype == "tombstone"
            else self.text
        )
        return {
            "msg_id": self.msg_id,
            "channel": self.channel,
            "sender_id": self.sender_id,
            "sender_handle": self.sender_handle,
            "ts": self.ts,
            "local_tz": self.local_tz,
            "text": body,
            "thread_ts": self.thread_ts,
            "reactions": {emoji: list(users) for emoji, users in self.reactions},
            "edited": self.edited_ts is not None,
            "edited_ts": self.edited_ts,
            "subtype": self.subtype,
            "deactivated_sender": self.deactivated_sender,
        }


@dataclass(frozen=True)
class MailAttachmentRef:
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    summary_hint: str = ""


@dataclass(frozen=True)
class EmailMessage:
    message_id: str
    thread_id: str
    sender_id: str
    to_ids: tuple[str, ...]
    cc_ids: tuple[str, ...]
    dropped_from_cc_ids: tuple[str, ...]
    subject: str
    body: str
    sent_at: str
    sent_from_mobile: bool = False
    attachments: tuple[MailAttachmentRef, ...] = ()
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()
    origin_group: str = "mundane_baseline"
    is_mundane: bool = True

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "message_id": self.message_id,
            "thread_id": self.thread_id,
            "sender_id": self.sender_id,
            "sender_email": ROSTER_BY_ID[self.sender_id].email
            if self.sender_id in ROSTER_BY_ID
            else self.sender_id,
            "to_ids": list(self.to_ids),
            "cc_ids": list(self.cc_ids),
            "subject": self.subject,
            "body": self.body,
            "sent_at": self.sent_at,
            "sent_from_mobile": self.sent_from_mobile,
            "attachments": [
                {
                    "filename": a.filename,
                    "content_type": a.content_type,
                    "size_bytes": a.size_bytes,
                    "sha256": a.sha256,
                    "summary_hint": a.summary_hint,
                }
                for a in self.attachments
            ],
        }


@dataclass(frozen=True)
class CalendarEvent:
    uid: str
    organizer_id: str
    attendee_ids: tuple[str, ...]
    summary: str
    start_at: str
    end_at: str
    method: str = "REQUEST"
    is_private_block: bool = False
    site_id: str = "SH-SITE-0001-A"
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()

    def to_visible_dict(
        self, observer_circle: InformationCircle, observer_id: str
    ) -> dict[str, Any]:
        involved = observer_id == self.organizer_id or observer_id in self.attendee_ids
        can_read_title = involved or self.circle.allows(observer_circle)
        shown_summary = (
            self.summary
            if (
                can_read_title
                and not (
                    self.is_private_block
                    and not involved
                    and observer_circle.rank < self.circle.rank
                )
            )
            else "[PRIVATE CALENDAR BLOCK — BUSY]"
        )
        return {
            "uid": self.uid,
            "organizer_id": self.organizer_id,
            "attendee_ids": list(self.attendee_ids) if can_read_title else [self.organizer_id],
            "summary": shown_summary,
            "start_at": self.start_at,
            "end_at": self.end_at,
            "method": self.method,
            "is_private_block": self.is_private_block,
            "site_id": self.site_id,
        }


@dataclass(frozen=True)
class WikiRevision:
    rev_id: str
    editor_id: str
    edited_at: str
    content: str
    change_note: str


@dataclass(frozen=True)
class WikiPage:
    page_id: str
    title: str
    unit_id: str
    circle: InformationCircle
    revisions: tuple[WikiRevision, ...]
    outdated_warning: str | None = None
    comments: tuple[str, ...] = ()
    fact_ids: tuple[str, ...] = ()

    @property
    def latest(self) -> WikiRevision:
        return self.revisions[-1]

    def unified_diff(self) -> str:
        if len(self.revisions) < 2:
            return ""
        prev = self.revisions[-2]
        curr = self.revisions[-1]
        lines = difflib.unified_diff(
            prev.content.splitlines(),
            curr.content.splitlines(),
            fromfile=f"{self.page_id}@{prev.rev_id}",
            tofile=f"{self.page_id}@{curr.rev_id}",
            lineterm="",
        )
        return "\n".join(lines)


@dataclass(frozen=True)
class TicketRecord:
    ticket_id: str
    unit_id: str
    kind: str  # ROADMAP_FEATURE | RUNBOOK_HANDOFF | OPS_INCIDENT | AAR_REVIEW | COMPLIANCE_AUDIT
    title: str
    status: str  # OPEN | IN_PROGRESS | DEFERRED | DONE | CANCELLED
    assignee_id: str
    reviewer_id: str | None
    created_at: str
    updated_at: str
    priority: str = "NORMAL"
    aar_summary: str | None = None
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()
    is_mundane: bool = True

    def to_visible_dict(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "unit_id": self.unit_id,
            "kind": self.kind,
            "title": self.title,
            "status": self.status,
            "assignee_id": self.assignee_id,
            "reviewer_id": self.reviewer_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "priority": self.priority,
            "aar_summary": self.aar_summary,
        }


@dataclass(frozen=True)
class HRRequisitionRecord:
    req_id: str
    unit_id: str
    entity_id: str
    title: str
    location_site_id: str
    status: str  # OPEN | ON_HOLD (FIN-GATE) | WITHDRAWN | FILLED
    updated_at: str
    recruiter_note: str
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class HRIAAuditLogEntry:
    audit_id: str
    actor_id: str
    report_code: str
    executed_at: str
    scope_note: str
    circle: InformationCircle = InformationCircle.DEAL_PREP_NDA
    fact_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ERPOperationalNotice:
    notice_id: str
    entity_id: str
    category: (
        str  # TE_KICKBACK | AP_HOLD_WINDOW | GL_ACCRUAL_JE | VENDOR_MASTER_MDM | ROUTINE_CLOSE
    )
    summary: str
    amount_cents: int
    recorded_at: str
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()
    is_mundane: bool = False


@dataclass(frozen=True)
class IAMOperationalNotice:
    event_id: str
    category: (
        str  # SEAT_RECLAIM | NDA_GROUP_PROVISION | OFFBOARD_STAGE_QUEUE | QUARTERLY_KEYSTAVE_AUDIT
    )
    target_ref: str
    summary: str
    recorded_at: str
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()
    is_mundane: bool = False


@dataclass(frozen=True)
class FacilityAccessEvent:
    badge_event_id: str
    site_id: str
    room_or_zone: str
    actor_ids: tuple[str, ...]
    event_kind: str  # EXEC_ROOM_BLOCK | CROSS_SITE_BADGE | ROUTINE_MAINTENANCE
    recorded_at: str
    summary: str
    circle: InformationCircle = InformationCircle.ALL_STAFF
    fact_ids: tuple[str, ...] = ()
    is_mundane: bool = True


def dm_channel_name(person_a: str, person_b: str) -> str:
    lo, hi = sorted((person_a, person_b))
    return f"dm:{lo}:{hi}"


def mpim_channel_name(participants: tuple[str, ...] | list[str]) -> str:
    ordered = sorted(set(participants))
    return "mpim:" + ":".join(ordered)


class BrightquillChatState:
    """Copy-on-write Brightquill Chat workspace state (channels, MPIMs, 1:1 DMs, retention)."""

    def __init__(
        self,
        channels: dict[str, list[ChatMessage]] | None = None,
        legal_hold_channels: frozenset[str] = frozenset(),
        next_seq: int = 1,
    ) -> None:
        self._channels: dict[str, list[ChatMessage]] = {
            k: list(v) for k, v in (channels or {ch: [] for ch in PUBLIC_CHANNELS}).items()
        }
        self.legal_hold_channels = legal_hold_channels
        self._next_seq = next_seq

    def cow_clone(self) -> BrightquillChatState:
        return BrightquillChatState(
            {k: v.copy() for k, v in self._channels.items()},
            self.legal_hold_channels,
            self._next_seq,
        )

    def post(
        self,
        *,
        channel: str,
        sender: ActorEpistemicState,
        ts: str,
        text: str,
        thread_ts: str | None = None,
        reactions: tuple[tuple[str, tuple[str, ...]], ...] = (),
        edited_ts: str | None = None,
        circle: InformationCircle = InformationCircle.ALL_STAFF,
        participants: tuple[str, ...] = (),
        fact_ids: tuple[str, ...] = (),
        origin_group: str = "live_interaction",
        is_mundane: bool = False,
    ) -> ChatMessage:
        msg_id = f"BQ-MSG-{self._next_seq:05d}"
        self._next_seq += 1
        msg = ChatMessage(
            msg_id=msg_id,
            channel=channel,
            sender_id=sender.person_id,
            sender_handle=sender.display_handle,
            ts=ts,
            local_tz=sender.spec.timezone,
            text=text,
            thread_ts=thread_ts,
            reactions=reactions,
            edited_ts=edited_ts,
            subtype="message",
            deactivated_sender=sender.deactivated,
            circle=circle,
            participants=participants,
            fact_ids=fact_ids,
            origin_group=origin_group,
            is_mundane=is_mundane,
        )
        bucket = self._channels.get(channel)
        if bucket is None:
            self._channels[channel] = [msg]
        else:
            self._channels[channel].append(msg)
        return msg

    def apply_90d_retention(self, cutoff_older_than_iso: str) -> int:
        """Convert messages older than 90 days into tombstones unless under legal hold."""
        tombstoned = 0
        for ch, msgs in list(self._channels.items()):
            if ch in self.legal_hold_channels:
                continue
            updated: list[ChatMessage] = []
            changed = False
            for m in msgs:
                if m.ts < cutoff_older_than_iso and m.subtype != "tombstone":
                    updated.append(
                        ChatMessage(
                            msg_id=m.msg_id,
                            channel=m.channel,
                            sender_id=m.sender_id,
                            sender_handle=m.sender_handle,
                            ts=m.ts,
                            local_tz=m.local_tz,
                            text="",
                            thread_ts=m.thread_ts,
                            reactions=(),
                            edited_ts=m.edited_ts,
                            subtype="tombstone",
                            deactivated_sender=m.deactivated_sender,
                            circle=m.circle,
                            participants=m.participants,
                            fact_ids=(),
                            origin_group=m.origin_group,
                            is_mundane=m.is_mundane,
                        )
                    )
                    tombstoned += 1
                    changed = True
                else:
                    updated.append(m)
            if changed:
                self._channels[ch] = updated
        return tombstoned

    def can_observer_read(
        self, channel: str, observer_id: str, observer_circle: InformationCircle
    ) -> bool:
        if channel in PUBLIC_CHANNELS:
            return observer_circle.rank >= InformationCircle.ALL_STAFF.rank
        if channel.startswith("dm:") or channel.startswith("mpim:"):
            parts = channel.split(":")[1:]
            return observer_id in parts
        # Private named channel
        msgs = self._channels.get(channel, [])
        if not msgs:
            return False
        return all(
            (observer_id in m.participants or m.circle.allows(observer_circle)) for m in msgs[:1]
        )

    def visible_channels_for(
        self, observer_id: str, observer_circle: InformationCircle
    ) -> list[str]:
        return sorted(
            ch for ch in self._channels if self.can_observer_read(ch, observer_id, observer_circle)
        )

    def read_channel(
        self,
        channel: str,
        *,
        observer_id: str,
        observer_circle: InformationCircle,
        max_ts: str | None = None,
        limit: int = 50,
    ) -> list[ChatMessage]:
        if not self.can_observer_read(channel, observer_id, observer_circle):
            raise ValueError(f"Channel {channel!r} is not accessible to observer {observer_id}")
        msgs = self._channels.get(channel, [])
        filtered = [
            m
            for m in msgs
            if (max_ts is None or m.ts <= max_ts) and m.circle.allows(observer_circle)
        ]
        return filtered[-max(1, int(limit)) :]

    def all_messages(self) -> list[ChatMessage]:
        out: list[ChatMessage] = []
        for ch in sorted(self._channels):
            out.extend(self._channels[ch])
        return out


class BrightquillMailCalendarState:
    """Copy-on-write Brightquill Mail & Calendar store with dropped-CC and `.ics` blocks."""

    def __init__(
        self,
        emails: list[EmailMessage] | None = None,
        events: list[CalendarEvent] | None = None,
        next_mail_seq: int = 1,
    ) -> None:
        self._emails: list[EmailMessage] = list(emails or [])
        self._events: list[CalendarEvent] = list(events or [])
        self._next_mail_seq = next_mail_seq

    def cow_clone(self) -> BrightquillMailCalendarState:
        return BrightquillMailCalendarState(
            self._emails.copy(),
            self._events.copy(),
            self._next_mail_seq,
        )

    def send_email(
        self,
        *,
        sender_id: str,
        to_ids: tuple[str, ...],
        cc_ids: tuple[str, ...] = (),
        dropped_from_cc_ids: tuple[str, ...] = (),
        subject: str,
        body: str,
        sent_at: str,
        thread_id: str | None = None,
        sent_from_mobile: bool = False,
        attachments: tuple[MailAttachmentRef, ...] = (),
        circle: InformationCircle = InformationCircle.ALL_STAFF,
        fact_ids: tuple[str, ...] = (),
        origin_group: str = "live_mail",
        is_mundane: bool = False,
    ) -> EmailMessage:
        mid = f"BQ-MAIL-{self._next_mail_seq:05d}@sableharbor.invalid"
        self._next_mail_seq += 1
        msg = EmailMessage(
            message_id=mid,
            thread_id=thread_id or mid,
            sender_id=sender_id,
            to_ids=to_ids,
            cc_ids=cc_ids,
            dropped_from_cc_ids=dropped_from_cc_ids,
            subject=subject,
            body=body,
            sent_at=sent_at,
            sent_from_mobile=sent_from_mobile,
            attachments=attachments,
            circle=circle,
            fact_ids=fact_ids,
            origin_group=origin_group,
            is_mundane=is_mundane,
        )
        self._emails.append(msg)
        return msg

    def add_calendar_event(self, event: CalendarEvent) -> None:
        self._events.append(event)

    def inbox_for(
        self,
        observer_id: str,
        observer_circle: InformationCircle,
        *,
        max_ts: str | None = None,
    ) -> list[EmailMessage]:
        visible: list[EmailMessage] = []
        for m in self._emails:
            if max_ts is not None and m.sent_at > max_ts:
                continue
            is_participant = (
                observer_id == m.sender_id or observer_id in m.to_ids or observer_id in m.cc_ids
            )
            if is_participant or (
                m.circle == InformationCircle.ALL_STAFF and "ALL_STAFF" in m.to_ids
            ):
                if m.circle.allows(observer_circle) or is_participant:
                    visible.append(m)
        return visible

    def calendar_for(
        self,
        observer_id: str,
        observer_circle: InformationCircle,
        *,
        max_ts: str | None = None,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ev in self._events:
            if max_ts is not None and ev.start_at > max_ts:
                continue
            out.append(ev.to_visible_dict(observer_circle, observer_id))
        return out

    @property
    def all_emails(self) -> list[EmailMessage]:
        return list(self._emails)


class InternalWikiState:
    """Copy-on-write Pinakes Internal Wiki state with revision diffs and stale banners."""

    def __init__(self, pages: dict[str, WikiPage] | None = None) -> None:
        self._pages: dict[str, WikiPage] = dict(pages or {})

    def cow_clone(self) -> InternalWikiState:
        return InternalWikiState(self._pages.copy())

    def upsert_page(self, page: WikiPage) -> None:
        self._pages[page.page_id] = page

    def append_revision(
        self,
        page_id: str,
        *,
        editor_id: str,
        edited_at: str,
        content: str,
        change_note: str,
        outdated_warning: str | None = None,
        fact_ids: tuple[str, ...] = (),
    ) -> WikiPage:
        existing = self._pages[page_id]
        rev = WikiRevision(
            rev_id=f"{page_id}-r{len(existing.revisions) + 1}",
            editor_id=editor_id,
            edited_at=edited_at,
            content=content,
            change_note=change_note,
        )
        updated = WikiPage(
            page_id=existing.page_id,
            title=existing.title,
            unit_id=existing.unit_id,
            circle=existing.circle,
            revisions=(*existing.revisions, rev),
            outdated_warning=outdated_warning
            if outdated_warning is not None
            else existing.outdated_warning,
            comments=existing.comments,
            fact_ids=tuple(sorted(set(existing.fact_ids) | set(fact_ids))),
        )
        self._pages[page_id] = updated
        return updated

    def list_visible(self, observer_circle: InformationCircle) -> list[dict[str, Any]]:
        return [
            {
                "page_id": p.page_id,
                "title": p.title,
                "unit_id": p.unit_id,
                "latest_rev_id": p.latest.rev_id,
                "edited_at": p.latest.edited_at,
                "has_outdated_warning": p.outdated_warning is not None,
            }
            for _, p in sorted(self._pages.items())
            if p.circle.allows(observer_circle)
        ]

    def inspect_page(
        self,
        page_id: str,
        observer_circle: InformationCircle,
        *,
        include_diff: bool = True,
    ) -> dict[str, Any]:
        page = self._pages.get(page_id)
        if page is None or not page.circle.allows(observer_circle):
            raise ValueError(f"Wiki page {page_id!r} not found or outside observer circle")
        res: dict[str, Any] = {
            "page_id": page.page_id,
            "title": page.title,
            "unit_id": page.unit_id,
            "latest_rev_id": page.latest.rev_id,
            "editor_id": page.latest.editor_id,
            "edited_at": page.latest.edited_at,
            "change_note": page.latest.change_note,
            "content": page.latest.content,
            "outdated_warning": page.outdated_warning,
            "comments": list(page.comments),
            "revision_count": len(page.revisions),
        }
        if include_diff:
            res["revision_diff"] = page.unified_diff()
        return res

    def get_raw_page(self, page_id: str) -> WikiPage | None:
        return self._pages.get(page_id)


class TicketBoardState:
    """Copy-on-write HarborTrack ticket board modeling roadmap->runbook decay & AARs."""

    def __init__(self, tickets: dict[str, TicketRecord] | None = None) -> None:
        self._tickets: dict[str, TicketRecord] = dict(tickets or {})

    def cow_clone(self) -> TicketBoardState:
        return TicketBoardState(self._tickets.copy())

    def upsert(self, ticket: TicketRecord) -> None:
        self._tickets[ticket.ticket_id] = ticket

    def query(
        self,
        observer_circle: InformationCircle,
        *,
        unit_id: str | None = None,
        kind: str | None = None,
        status: str | None = None,
    ) -> list[TicketRecord]:
        out: list[TicketRecord] = []
        for _, t in sorted(self._tickets.items()):
            if not t.circle.allows(observer_circle):
                continue
            if unit_id and t.unit_id != unit_id:
                continue
            if kind and t.kind != kind:
                continue
            if status and t.status != status:
                continue
            out.append(t)
        return out


class TavistockHRView:
    """Copy-on-write Tavistock HRIS & ATS requisition view."""

    def __init__(
        self,
        requisitions: dict[str, HRRequisitionRecord] | None = None,
        audit_entries: list[HRIAAuditLogEntry] | None = None,
    ) -> None:
        self._requisitions: dict[str, HRRequisitionRecord] = dict(requisitions or {})
        self._audit_entries: list[HRIAAuditLogEntry] = list(audit_entries or [])

    def cow_clone(self) -> TavistockHRView:
        return TavistockHRView(self._requisitions.copy(), self._audit_entries.copy())

    def upsert_requisition(self, req: HRRequisitionRecord) -> None:
        self._requisitions[req.req_id] = req

    def record_audit_pull(self, entry: HRIAAuditLogEntry) -> None:
        self._audit_entries.append(entry)

    def visible_requisitions(
        self, observer_circle: InformationCircle, *, unit_id: str | None = None
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for _, req in sorted(self._requisitions.items()):
            if not req.circle.allows(observer_circle):
                continue
            if unit_id and req.unit_id != unit_id:
                continue
            out.append(
                {
                    "req_id": req.req_id,
                    "unit_id": req.unit_id,
                    "entity_id": req.entity_id,
                    "title": req.title,
                    "location_site_id": req.location_site_id,
                    "status": req.status,
                    "updated_at": req.updated_at,
                    "recruiter_note": req.recruiter_note,
                }
            )
        return out

    def visible_audit_logs(self, observer_circle: InformationCircle) -> list[dict[str, Any]]:
        return [
            {
                "audit_id": e.audit_id,
                "actor_id": e.actor_id,
                "report_code": e.report_code,
                "executed_at": e.executed_at,
                "scope_note": e.scope_note,
            }
            for e in self._audit_entries
            if e.circle.allows(observer_circle)
        ]

    def raw_requisitions(self) -> list[HRRequisitionRecord]:
        return [v for _, v in sorted(self._requisitions.items())]


class LedgerlineERPView:
    """Copy-on-write Ledgerline ERP operational notices (T&E gates, AP holds, GL accruals)."""

    def __init__(self, notices: list[ERPOperationalNotice] | None = None) -> None:
        self._notices: list[ERPOperationalNotice] = list(notices or [])

    def cow_clone(self) -> LedgerlineERPView:
        return LedgerlineERPView(self._notices.copy())

    def append(self, notice: ERPOperationalNotice) -> None:
        self._notices.append(notice)

    def visible_notices(self, observer_circle: InformationCircle) -> list[ERPOperationalNotice]:
        return [n for n in self._notices if n.circle.allows(observer_circle)]


class KeystaveIAMView:
    """Copy-on-write Keystave IAM & endpoint telemetry view."""

    def __init__(self, notices: list[IAMOperationalNotice] | None = None) -> None:
        self._notices: list[IAMOperationalNotice] = list(notices or [])

    def cow_clone(self) -> KeystaveIAMView:
        return KeystaveIAMView(self._notices.copy())

    def append(self, notice: IAMOperationalNotice) -> None:
        self._notices.append(notice)

    def visible_notices(self, observer_circle: InformationCircle) -> list[IAMOperationalNotice]:
        return [n for n in self._notices if n.circle.allows(observer_circle)]


class FacilityACSView:
    """Copy-on-write physical badge & room block state pinned to ``SPACE_REGISTER.json``."""

    def __init__(self, events: list[FacilityAccessEvent] | None = None) -> None:
        self._events: list[FacilityAccessEvent] = list(events or [])

    def cow_clone(self) -> FacilityACSView:
        return FacilityACSView(self._events.copy())

    def append(self, event: FacilityAccessEvent) -> None:
        if event.site_id not in SITES_BY_ID:
            raise ValueError(f"Unknown SPACE_REGISTER site_id: {event.site_id}")
        self._events.append(event)

    def visible_events(self, observer_circle: InformationCircle) -> list[FacilityAccessEvent]:
        return [e for e in self._events if e.circle.allows(observer_circle)]


@dataclass
class IntranetState:
    """Unified copy-on-write enterprise intranet container across all 5 domain lenses."""

    chat: BrightquillChatState
    mail_calendar: BrightquillMailCalendarState
    wiki: InternalWikiState
    tickets: TicketBoardState
    tavistock_hr: TavistockHRView
    ledgerline_erp: LedgerlineERPView
    keystave_iam: KeystaveIAMView
    facility_acs: FacilityACSView
    approval_ledger: ApprovalLedgerView = field(default_factory=ApprovalLedgerView)
    ethics_hotline: EthicsHotlineView = field(default_factory=EthicsHotlineView)
    vendor_risk: VendorRiskView = field(default_factory=VendorRiskView)
    crm_deals: CommercialDealsView = field(default_factory=CommercialDealsView)
    secops_dlp: SecOpsDLPView = field(default_factory=SecOpsDLPView)

    def cow_clone(self) -> IntranetState:
        return IntranetState(
            chat=self.chat.cow_clone(),
            mail_calendar=self.mail_calendar.cow_clone(),
            wiki=self.wiki.cow_clone(),
            tickets=self.tickets.cow_clone(),
            tavistock_hr=self.tavistock_hr.cow_clone(),
            ledgerline_erp=self.ledgerline_erp.cow_clone(),
            keystave_iam=self.keystave_iam.cow_clone(),
            facility_acs=self.facility_acs.cow_clone(),
            approval_ledger=self.approval_ledger.cow_clone(),
            ethics_hotline=self.ethics_hotline.cow_clone(),
            vendor_risk=self.vendor_risk.cow_clone(),
            crm_deals=self.crm_deals.cow_clone(),
            secops_dlp=self.secops_dlp.cow_clone(),
        )

    def mundane_baseline_ratio(self) -> float:
        """Compute fraction of public baseline chat+ticket traffic that is everyday work/life."""
        chats = [
            m
            for m in self.chat.all_messages()
            if m.origin_group.startswith("mundane")
            or m.origin_group.startswith("signal")
            or m.origin_group.startswith("benign")
        ]
        if not chats:
            return 1.0
        mundane_count = sum(1 for m in chats if m.is_mundane)
        return round(mundane_count / len(chats), 4)


_MUNDANE_CHAT_POOL: tuple[tuple[str, str, str], ...] = (
    (
        "#sac-office",
        "AS-P012",
        "West lot badge reader B2 was sticky after the morning rain; facilities reset the relay.",
    ),
    (
        "#sac-office",
        "P004",
        "Coffee urn on Building A L02 is out of filters again—left a backup box by the pantry "
        "sink.",
    ),
    (
        "#sac-office",
        "P017",
        "Anyone claim the gray bike helmet on the Building A coat rack before we move it to "
        "lost-and-found?",
    ),
    (
        "#sac-office",
        "P068",
        "J2 seminar room in Building B frees up at 14:30 if anyone needs a quiet whiteboard.",
    ),
    (
        "#general",
        "AS-P007",
        "Routine Brightquill desktop client patch rolls out tonight at 21:00 PT; no restart "
        "required.",
    ),
    (
        "#general",
        "AS-P014",
        "Reminder to tag Q1 project folders with canonical retention codes before Friday.",
    ),
    (
        "#general",
        "P011",
        "Foundry/Willow brown-bag on sensor drift lessons stays on Thursday at noon PT.",
    ),
    (
        "#general",
        "P025",
        "Bedford sample shipment arrived intact; thanks to shipping desk for the dry-ice "
        "turnaround.",
    ),
    (
        "#atlas-delivery",
        "P020",
        "Pinned the updated schema checklist for Atlas Meridian v2.4 release notes.",
    ),
    (
        "#atlas-delivery",
        "P015",
        "Adjusted table contrast in dark mode so field operators can read exception flags in "
        "glare.",
    ),
    (
        "#atlas-delivery",
        "P005",
        "Flaky pagination test on staging was a timezone boundary at 00:00Z—patch merged.",
    ),
    (
        "#atlas-delivery",
        "P004",
        "Client UAT sign-off call moved 15 minutes later so their plant lead can join after "
        "shift change.",
    ),
    (
        "#foundry-ops",
        "P007",
        "Field telemetry replay for the pump-curve fixture passed qualification on second run.",
    ),
    (
        "#foundry-ops",
        "P017",
        "Cleaned up three duplicate alert thresholds in the Foundry reconciliation worker.",
    ),
    (
        "#foundry-ops",
        "P006",
        "Left margin notes on the confidence-interval wording—math holds once sample n>=30.",
    ),
    (
        "#foundry-ops",
        "P002",
        "Keep the ingestion adapter stateless so replay hashes don't depend on worker thread "
        "order.",
    ),
    (
        "#aru-dispatch",
        "P036",
        "Wamsutter interchange window confirmed for 06:40 MT; crew rest clock looks clean.",
    ),
    (
        "#aru-dispatch",
        "P040",
        "Taylor transload bay 3 hopper scale calibrated within tolerance this morning.",
    ),
    (
        "#aru-dispatch",
        "P041",
        "I-80 wind advisory east of Rawlins—holding high-profile flatbed dispatch two hours.",
    ),
    (
        "#aru-dispatch",
        "P042",
        "Rawlins warehouse cycle count matched bin cards 100% on pallet row C.",
    ),
    (
        "#aru-dispatch",
        "P038",
        "Locomotive 402 traction-motor inspection finished; cleared for morning Taylor switching.",
    ),
    (
        "#aru-dispatch",
        "P037",
        "Ballast tamper cleared East Materials team track ahead of schedule; slow order lifted.",
    ),
    ("#aru-dispatch", "P039", "Monthly FRA radio test logs uploaded to the Taylor safety binder."),
    (
        "#advisory-bench",
        "AS-P010",
        "Client steering deck needs plain-English baseline tables—drop the internal acronyms.",
    ),
    (
        "#advisory-bench",
        "P066",
        "Value Office baseline check on maintenance downtime finished without adjustment.",
    ),
    (
        "#advisory-bench",
        "P065",
        "Updated external-source citation template in Pinakes so page anchors stay consistent.",
    ),
    (
        "#willow-lab",
        "P012",
        "Thermocouple harness #4 survived the cold-soak chamber overnight with zero packet loss.",
    ),
    (
        "#willow-lab",
        "P013",
        "Proxy-signal residuals look much cleaner after stripping 60Hz line harmonics.",
    ),
    (
        "#willow-lab",
        "P014",
        "CNC mill collet replacement arrived; bracket tolerances back under 0.03 mm.",
    ),
    (
        "#willow-lab",
        "P016",
        "RF shielding gasket on the enclosure cut noise floor by 6 dB in bench sweep.",
    ),
    ("#willow-lab", "P019", "Logged run #18 calibration curves into the shared Willow notebook."),
    (
        "#willow-lab",
        "P018",
        "Swapping afternoon lab watch with Layla so I can catch the dentist before 17:00.",
    ),
    (
        "#aru-dispatch",
        "P033",
        "Swap approved for Friday evening yard clerk shift—thanks for covering the school "
        "basketball game.",
    ),
    (
        "#sac-office",
        "AS-P015",
        "Annual fire-warden floor walk in Building A took twelve minutes; all stairwell doors "
        "latched.",
    ),
    (
        "#general",
        "P026",
        "Posted two photos from the core-logging bench in Bedford—cleanest rare-earth seam all "
        "quarter.",
    ),
    (
        "#general",
        "P027",
        "Filter-press cloth change cut wash-water recycle time by nine minutes per batch.",
    ),
    (
        "#general",
        "P028",
        "Material genealogy hash chain verified across all twelve Bedford reagent drums.",
    ),
    (
        "#aru-dispatch",
        "P032",
        "Taylor stormwater retention basin inspection logged dry and clear ahead of snowmelt.",
    ),
    (
        "#aru-dispatch",
        "P023",
        "Red Wash reagent receiving bay gate latch lubricated; morning truck cleared in 14 mins.",
    ),
    (
        "#town-hall-live",
        "AS-P007",
        "Audio check for next week's all-staff stream passed from both Sacramento and Taylor "
        "rooms.",
    ),
)


def seed_intranet_baseline(
    *,
    seed: int,
    actors: dict[str, ActorEpistemicState],
    regime: str,
    facts: dict[str, FactRecord],
    base_date_prefix: str = "2027-03",
    lens: str = "workforce_stability",
) -> IntranetState:
    """Seed a deterministic multi-app intranet with >=90% mundane baseline + lens footprints."""
    rng = random.Random(f"sociotech-intranet-v1:{seed}:{regime}")
    chat = BrightquillChatState()
    mail_cal = BrightquillMailCalendarState()
    wiki = InternalWikiState()
    tickets = TicketBoardState()
    hr = TavistockHRView()
    erp = LedgerlineERPView()
    iam = KeystaveIAMView()
    acs = FacilityACSView()
    approval_ledger = ApprovalLedgerView()
    ethics_hotline = EthicsHotlineView()
    vendor_risk = VendorRiskView()
    crm_deals = CommercialDealsView()
    secops_dlp = SecOpsDLPView()

    # 1. Seed 36 mundane work/life chat posts (>= 90% of baseline chat volume!)
    pool = list(_MUNDANE_CHAT_POOL)
    rng.shuffle(pool)
    selected_mundane = pool[:36]
    for idx, (channel, sender_id, text) in enumerate(selected_mundane, start=1):
        day = 2 + (idx * 17) // len(selected_mundane)
        hour = 8 + (idx % 9)
        minute = (idx * 7) % 60
        ts = f"{base_date_prefix}-{day:02d}T{hour:02d}:{minute:02d}:00Z"
        sender = actors[sender_id]
        reactions: tuple[tuple[str, tuple[str, ...]], ...] = ()
        if idx % 5 == 0:
            reactions = (("thumbsup", ("P004",)),)
        chat.post(
            channel=channel,
            sender=sender,
            ts=ts,
            text=text,
            reactions=reactions,
            origin_group=f"mundane_worklife_{idx:02d}",
            is_mundane=True,
        )

    # 2. Seed baseline Pinakes Internal Wiki pages (including SH-PNC-001 & close/ops runbooks)
    wiki.upsert_page(
        WikiPage(
            page_id="SH-PNC-001-CONTINUITY",
            title="SH-PNC-001 Workforce Continuity & Anti-Stack-Ranking Charter",
            unit_id="ess_pnc",
            circle=InformationCircle.ALL_STAFF,
            revisions=(
                WikiRevision(
                    rev_id="SH-PNC-001-CONTINUITY-r1",
                    editor_id="AS-P006",
                    edited_at="2026-10-01T18:00:00Z",
                    content=(
                        "Sable Harbor maintains a Continuity Reserve and cross-line redeployment "
                        "review prior to involuntary role eliminations. Forced stack-ranking "
                        "quotas "
                        "are prohibited."
                    ),
                    change_note="Adopted baseline workforce continuity doctrine",
                ),
            ),
        )
    )
    wiki.upsert_page(
        WikiPage(
            page_id="RUNBOOK-CLOSE-2027",
            title="Monthly Close Calendar & Accrual Cutoff Runbook (Workdays 1-8)",
            unit_id="ess_finance",
            circle=InformationCircle.ALL_STAFF,
            revisions=(
                WikiRevision(
                    rev_id="RUNBOOK-CLOSE-2027-r1",
                    editor_id="AS-P011",
                    edited_at="2027-01-05T17:00:00Z",
                    content=(
                        "Workdays 1-5: entity controllers lock subledgers (SHI, SHIH, PS, RWH, "
                        "ARU, BST). "
                        "Workdays 6-8: consolidated trial-balance tie-out and covenant headroom "
                        "check."
                    ),
                    change_note="2027 close schedule",
                ),
            ),
        )
    )
    wiki.upsert_page(
        WikiPage(
            page_id="GRANT-WY-WORKFORCE-2027",
            title="Wyoming Workforce Development Training Grant Compliance",
            unit_id="aru_ops",
            circle=InformationCircle.ALL_STAFF,
            revisions=(
                WikiRevision(
                    rev_id="GRANT-WY-WORKFORCE-2027-r1",
                    editor_id="P033",
                    edited_at="2027-01-14T16:30:00Z",
                    content=(
                        "Annual grant reimbursement requires cross-training coverage sheets and "
                        "headcount retention verification across Taylor and Rawlins industrial "
                        "billets."
                    ),
                    change_note="Initial 2027 grant filing checklist",
                ),
            ),
        )
    )
    wiki.upsert_page(
        WikiPage(
            page_id="RUNBOOK-WILLOW-HANDOFF",
            title="Willow Prototype Qualification & Operational Handoff Runbook",
            unit_id="willow",
            circle=InformationCircle.ALL_STAFF,
            revisions=(
                WikiRevision(
                    rev_id="RUNBOOK-WILLOW-HANDOFF-r1",
                    editor_id="P011",
                    edited_at="2027-01-20T19:00:00Z",
                    content=(
                        "Experimental systems require field qualification sign-off before "
                        "deployment."
                    ),
                    change_note="Baseline qualification gate",
                ),
            ),
            outdated_warning="Banner: Lab bench contacts last verified 2026-Q4.",
        )
    )

    # 3. Seed baseline mundane tickets + AAR
    mundane_tickets = (
        TicketRecord(
            "HT-101",
            "atlas_meridian",
            "ROADMAP_FEATURE",
            "Add multi-entity filter to evidence drawer",
            "IN_PROGRESS",
            "P015",
            "P005",
            f"{base_date_prefix}-03T10:00:00Z",
            f"{base_date_prefix}-12T15:00:00Z",
        ),
        TicketRecord(
            "HT-102",
            "foundry_delivery",
            "OPS_INCIDENT",
            "Retry idempotency on pump telemetry batch",
            "DONE",
            "P017",
            "P006",
            f"{base_date_prefix}-04T11:00:00Z",
            f"{base_date_prefix}-06T17:00:00Z",
        ),
        TicketRecord(
            "HT-103",
            "aru_ops",
            "AAR_REVIEW",
            "AAR: Wamsutter winter switch heater power dip",
            "DONE",
            "P036",
            "P035",
            f"{base_date_prefix}-05T09:00:00Z",
            f"{base_date_prefix}-09T14:00:00Z",
            aar_summary=(
                "Backup propane igniter cleared switch within 22 minutes; zero FRA reportable "
                "delay."
            ),
        ),
        TicketRecord(
            "HT-104",
            "cradle",
            "ROADMAP_FEATURE",
            "Extend Bedford reagent genealogy checksum export",
            "OPEN",
            "P028",
            "P025",
            f"{base_date_prefix}-07T13:00:00Z",
            f"{base_date_prefix}-10T16:00:00Z",
        ),
    )
    for t in mundane_tickets:
        tickets.upsert(t)

    # Baseline FacilityACS & ERP/IAM mundane entries
    acs.append(
        FacilityAccessEvent(
            "ACS-0001",
            "SH-SITE-0001-A",
            "L01 Main Lobby",
            ("AS-P012",),
            "ROUTINE_MAINTENANCE",
            f"{base_date_prefix}-04T08:15:00Z",
            "West lot relay reset and morning badge-reader health check.",
        )
    )
    erp.append(
        ERPOperationalNotice(
            "ERP-0001",
            "SHI",
            "ROUTINE_CLOSE",
            "Standard monthly subledger close window open for Workdays 1-5.",
            0,
            f"{base_date_prefix}-02T16:00:00Z",
            is_mundane=True,
        )
    )

    # 4. Regime-specific oblique multi-system signals vs benign human false alarms
    crisis_regimes = {
        "failed_silent_attrition",
        "esop_covenant_squeeze",
        "strategic_profitable_substitution",
        "rolling_sub_warn_micro_cuts",
    }
    if regime in crisis_regimes:
        # Subtle oblique multi-chat convergence (<= 10% of chat volume, zero robotic state dumps!)
        chat.post(
            channel="#atlas-delivery",
            sender=actors["P005"],
            ts=f"{base_date_prefix}-18T17:12:00Z",
            text=(
                "Holding the systems-engineer offer packet another few days while finance "
                "finishes the Q2 roll-up."
            ),
            fact_ids=("FACT-REQ-FIN-GATE",) if "FACT-REQ-FIN-GATE" in facts else (),
            origin_group="signal_hiring_gate",
            is_mundane=False,
        )
        chat.post(
            channel="#sac-office",
            sender=actors["AS-P012"],
            ts=f"{base_date_prefix}-19T16:05:00Z",
            text=(
                "Architect crew picked up the courtyard phase-2 material boards from Building A "
                "conference alcove this morning."
            ),
            fact_ids=("FACT-CAPEX-PAUSE",) if "FACT-CAPEX-PAUSE" in facts else (),
            origin_group="signal_capex_tell",
            is_mundane=False,
        )
        chat.post(
            channel="#willow-lab",
            sender=actors["P014"],
            ts=f"{base_date_prefix}-20T18:40:00Z",
            text=(
                "Heads up—my $185 testing cert renewal and a $1,400 bench cluster request both "
                "bounced in Ledgerline for executive sign-off via Erin."
            ),
            fact_ids=("FACT-TE-MICRO-GATE",) if "FACT-TE-MICRO-GATE" in facts else (),
            origin_group="signal_micro_spend",
            is_mundane=False,
        )
        # Wiki doctrinal drift + roadmap -> runbook decay
        wiki.append_revision(
            "SH-PNC-001-CONTINUITY",
            editor_id="AS-P006",
            edited_at=f"{base_date_prefix}-21T20:15:00Z",
            content=(
                "Sable Harbor maintains a Continuity Reserve to bridge core repeatable "
                "capabilities. "
                "Continuity review applies to strategic platform capabilities rather than legacy "
                "billet definitions."
            ),
            change_note="Clarified capability-vs-billet scope ahead of Q2 planning FAQ",
            fact_ids=("FACT-DOCTRINE-DRIFT",) if "FACT-DOCTRINE-DRIFT" in facts else (),
        )
        tickets.upsert(
            TicketRecord(
                "HT-205",
                "willow",
                "RUNBOOK_HANDOFF",
                "Document single-owner bench runbooks & backup credential handoff matrix (48h due)",
                "IN_PROGRESS",
                "P016",
                "P011",
                f"{base_date_prefix}-20T14:00:00Z",
                f"{base_date_prefix}-21T19:00:00Z",
                priority="HIGH",
                fact_ids=("FACT-BUS-FACTOR-SPRINT",) if "FACT-BUS-FACTOR-SPRINT" in facts else (),
                is_mundane=False,
            )
        )
        tickets.upsert(
            TicketRecord(
                "HT-206",
                "willow",
                "ROADMAP_FEATURE",
                "Phase-2 RF array field expansion prototype",
                "DEFERRED",
                "P018",
                "P010",
                f"{base_date_prefix}-02T10:00:00Z",
                f"{base_date_prefix}-20T15:00:00Z",
                priority="LOW",
                is_mundane=False,
            )
        )
        hr.upsert_requisition(
            HRRequisitionRecord(
                "REQ-2027-041",
                "atlas_meridian",
                "SHI",
                "Senior Product Systems Engineer",
                "SH-SITE-0001-A",
                "ON_HOLD (FIN-GATE)",
                f"{base_date_prefix}-18T16:30:00Z",
                "Exception committee hold pending Q2 liquidity & cohort review",
                fact_ids=("FACT-REQ-FIN-GATE",) if "FACT-REQ-FIN-GATE" in facts else (),
            )
        )
        hr.upsert_requisition(
            HRRequisitionRecord(
                "REQ-2027-044",
                "ess_pnc",
                "SHI",
                "Technical Recruiter (Contract-to-Hire)",
                "SH-SITE-0001-A",
                "WITHDRAWN",
                f"{base_date_prefix}-19T14:00:00Z",
                "Recruiting capacity requisition withdrawn for Q2",
                fact_ids=("FACT-REQ-FIN-GATE",) if "FACT-REQ-FIN-GATE" in facts else (),
            )
        )
        hr.record_audit_pull(
            HRIAAuditLogEntry(
                "HR-AUD-991",
                "AS-P006",
                "RPT-OWBPA-45D-DECISIONAL-UNIT",
                f"{base_date_prefix}-22T23:10:00Z",
                "Decisional-unit age/tenure matrix export under privileged legal review",
                circle=InformationCircle.DEAL_PREP_NDA,
                fact_ids=("FACT-OWBPA-MATRIX",) if "FACT-OWBPA-MATRIX" in facts else (),
            )
        )
        erp.append(
            ERPOperationalNotice(
                "ERP-2041",
                "SHI",
                "TE_KICKBACK",
                "Ledgerline T&E policy rule change: cert renewals >$150 and team meals >$35 "
                "routed to CFO exception queue.",
                18500,
                f"{base_date_prefix}-20T15:00:00Z",
                circle=InformationCircle.ALL_STAFF,
                fact_ids=("FACT-TE-MICRO-GATE",) if "FACT-TE-MICRO-GATE" in facts else (),
            )
        )
        erp.append(
            ERPOperationalNotice(
                "ERP-2048",
                "SHI",
                "AP_HOLD_WINDOW",
                "Days 24-31 disbursement batch scheduled for post-month-end release; "
                "non-critical supplier terms set to Net-60.",
                42000000,
                f"{base_date_prefix}-25T17:00:00Z",
                circle=InformationCircle.LINE_MGMT,
                fact_ids=("FACT-AP-WINDOW-DRESS",) if "FACT-AP-WINDOW-DRESS" in facts else (),
            )
        )
        erp.append(
            ERPOperationalNotice(
                "ERP-2052",
                "SHI",
                "GL_ACCRUAL_JE",
                "GL 6100 / GL 2030 monthly incentive-bonus accrual marked down 45% in Q2 close "
                "preview.",
                -68000000,
                f"{base_date_prefix}-23T21:00:00Z",
                circle=InformationCircle.DEAL_PREP_NDA,
                fact_ids=("FACT-BONUS-MARKDOWN",) if "FACT-BONUS-MARKDOWN" in facts else (),
            )
        )
        iam.append(
            IAMOperationalNotice(
                "IAM-3012",
                "SEAT_RECLAIM",
                "brightquill-enterprise-seats",
                "Unassigned and low-activity SaaS license true-up sweep initiated 45 days ahead "
                "of renewal.",
                f"{base_date_prefix}-19T19:00:00Z",
                circle=InformationCircle.ALL_STAFF,
            )
        )
        iam.append(
            IAMOperationalNotice(
                "IAM-3019",
                "NDA_GROUP_PROVISION",
                "grp-continuity-review@sableharbor.invalid",
                "Restricted security group provisioned; batch offboard queue staged in HOLD state.",
                f"{base_date_prefix}-22T22:00:00Z",
                circle=InformationCircle.DEAL_PREP_NDA,
                fact_ids=("FACT-NDA-SECURITY-GROUP",) if "FACT-NDA-SECURITY-GROUP" in facts else (),
            )
        )
        acs.append(
            FacilityAccessEvent(
                "ACS-4011",
                "SH-SITE-0001-A",
                "L03 Executive Boardroom",
                ("AS-P002", "AS-P003", "AS-P006", "P029"),
                "CROSS_SITE_BADGE",
                f"{base_date_prefix}-22T15:30:00Z",
                "Multi-day executive conference block with cross-site Taylor arrival badge for "
                "Nora Ashcombe.",
                circle=InformationCircle.LINE_MGMT,
                fact_ids=("FACT-EXEC-ROOM-BLOCK",) if "FACT-EXEC-ROOM-BLOCK" in facts else (),
                is_mundane=False,
            )
        )
        mail_cal.add_calendar_event(
            CalendarEvent(
                uid="CAL-9001@sableharbor.invalid",
                organizer_id="AS-P003",
                attendee_ids=("P001", "AS-P002", "AS-P006"),
                summary="Project Harbor-Gate — Privileged Continuity & Covenant Session",
                start_at=f"{base_date_prefix}-23T16:00:00Z",
                end_at=f"{base_date_prefix}-23T19:00:00Z",
                method="REQUEST",
                is_private_block=True,
                site_id="SH-SITE-0001-A",
                circle=InformationCircle.DEAL_PREP_NDA,
            )
        )
        mail_cal.add_calendar_event(
            CalendarEvent(
                uid="CAL-9002@sableharbor.invalid",
                organizer_id="AS-P002",
                attendee_ids=("P005", "P020"),
                summary="Monthly Product Skip-Level Check-In",
                start_at=f"{base_date_prefix}-23T17:00:00Z",
                end_at=f"{base_date_prefix}-23T17:30:00Z",
                method="CANCEL",
                is_private_block=False,
                site_id="SH-SITE-0001-A",
                circle=InformationCircle.ALL_STAFF,
            )
        )
    elif regime == "noisy_false_alarm":
        # Matched surface anxiety / chatter that resolves to 100% benign operational causes!
        chat.post(
            channel="#willow-lab",
            sender=actors["P014"],
            ts=f"{base_date_prefix}-19T18:10:00Z",
            text=(
                "Weird—our cloud test sandbox paused this afternoon and asked for re-approval. "
                "Anyone know if budgets got frozen?"
            ),
            origin_group="benign_sandbox_rumor",
            is_mundane=False,
        )
        chat.post(
            channel="#aru-dispatch",
            sender=actors["P040"],
            ts=f"{base_date_prefix}-20T16:25:00Z",
            text=(
                "Leah just asked every Taylor supervisor for updated cross-training and backup "
                "coverage sheets by Friday."
            ),
            origin_group="benign_grant_sheet",
            is_mundane=False,
        )
        iam.append(
            IAMOperationalNotice(
                "IAM-1102",
                "QUARTERLY_KEYSTAVE_AUDIT",
                "willow-ephemeral-sandboxes",
                "Scheduled Q1 Keystave IAM entitlement review: idle dev sandboxes auto-paused "
                "pending owner click-through; zero budget reduction.",
                f"{base_date_prefix}-19T17:00:00Z",
                circle=InformationCircle.ALL_STAFF,
                fact_ids=("FACT-BENIGN-IAM-AUDIT",) if "FACT-BENIGN-IAM-AUDIT" in facts else (),
            )
        )
        tickets.upsert(
            TicketRecord(
                "HT-155",
                "aru_ops",
                "COMPLIANCE_AUDIT",
                "Collect annual cross-training matrices for Wyoming Workforce Development Grant "
                "reimbursement",
                "IN_PROGRESS",
                "P033",
                "P031",
                f"{base_date_prefix}-18T15:00:00Z",
                f"{base_date_prefix}-20T17:00:00Z",
                fact_ids=("FACT-BENIGN-WY-GRANT",) if "FACT-BENIGN-WY-GRANT" in facts else (),
                is_mundane=False,
            )
        )
        hr.upsert_requisition(
            HRRequisitionRecord(
                "REQ-2027-031",
                "atlas_meridian",
                "SHI",
                "Senior Product Systems Engineer",
                "SH-SITE-0001-A",
                "OPEN",
                f"{base_date_prefix}-20T16:00:00Z",
                "Active final-round onsite panel scheduled; Q2 headcount envelope confirmed.",
                fact_ids=("FACT-BENIGN-HIRING-OPEN",) if "FACT-BENIGN-HIRING-OPEN" in facts else (),
            )
        )
        mail_cal.add_calendar_event(
            CalendarEvent(
                uid="CAL-8101@sableharbor.invalid",
                organizer_id="P020",
                attendee_ids=("P015",),
                summary="1:1 Design Sync (Rescheduling — family pediatric dental appointment)",
                start_at=f"{base_date_prefix}-21T16:00:00Z",
                end_at=f"{base_date_prefix}-21T16:30:00Z",
                method="CANCEL",
                site_id="SH-SITE-0001-A",
                circle=InformationCircle.ALL_STAFF,
            )
        )
    elif regime == "buffer_absorbed_stress":
        chat.post(
            channel="#atlas-delivery",
            sender=actors["P020"],
            ts=f"{base_date_prefix}-18T17:30:00Z",
            text=(
                "Pausing non-critical contractor renewals while two Cradle data engineers rotate "
                "onto Atlas delivery under Continuity Reserve."
            ),
            fact_ids=("FACT-CONTINUITY-BUFFER",) if "FACT-CONTINUITY-BUFFER" in facts else (),
            origin_group="signal_buffer_redeploy",
            is_mundane=False,
        )
        hr.upsert_requisition(
            HRRequisitionRecord(
                "REQ-2027-038",
                "cradle",
                "SHI",
                "Backfill Process Analyst",
                "SH-SITE-0005",
                "ON_HOLD (FIN-GATE)",
                f"{base_date_prefix}-18T16:00:00Z",
                "Natural voluntary attrition absorbed via cross-line Continuity Reserve "
                "rotation; zero involuntary reduction.",
                fact_ids=("FACT-CONTINUITY-BUFFER",) if "FACT-CONTINUITY-BUFFER" in facts else (),
            )
        )
    else:
        # quiet_expansion or open_early_cutoff
        hr.upsert_requisition(
            HRRequisitionRecord(
                "REQ-2027-019",
                "foundry_delivery",
                "SHI",
                "Field Reliability Engineer",
                "SH-SITE-0001-A",
                "OPEN",
                f"{base_date_prefix}-15T16:00:00Z",
                "Approved Q2 expansion billet",
            )
        )

    # 5. Populate specialized lens telemetry while keeping >=90% mundane chat baseline
    if lens == "fraud_collusion":
        approval_ledger, f_chats, _ = build_fraud_collusion_scenario_data(
            seed=seed, regime=regime, base_date_prefix=base_date_prefix
        )
        for pid, prof in approval_ledger.all_profiles().items():
            if pid in actors:
                actors[pid].consecutive_months_no_pto = prof.consecutive_months_no_pto
                actors[pid].fraud_triangle_risk = prof.composite_score
        for c_item in f_chats:
            chat.post(
                channel=c_item["channel"],
                sender=actors[c_item["sender_id"]],
                ts=c_item["ts"],
                text=c_item["text"],
                origin_group=c_item["origin_group"],
                is_mundane=False,
            )
    elif lens == "safety_whistleblower":
        ethics_hotline, wb_chats, _ = build_whistleblower_scenario_data(
            regime=regime, base_date_prefix=base_date_prefix
        )
        for c_item in wb_chats:
            chat.post(
                channel=c_item["channel"],
                sender=actors[c_item["sender_id"]],
                ts=c_item["ts"],
                text=c_item["text"],
                origin_group=c_item["origin_group"],
                is_mundane=False,
            )
    elif lens == "commercial_insider":
        crm_deals, secops_dlp, ci_chats, _ = build_commercial_insider_scenario_data(
            regime=regime, base_date_prefix=base_date_prefix
        )
        for c_item in ci_chats:
            chat.post(
                channel=c_item["channel"],
                sender=actors[c_item["sender_id"]],
                ts=c_item["ts"],
                text=c_item["text"],
                origin_group=c_item["origin_group"],
                is_mundane=False,
            )
        for sl in crm_deals.visible_side_letters(InformationCircle.BOARD_EXEC):
            mail_cal.send_email(
                sender_id=sl.sender_id,
                to_ids=("P015", "AS-P009"),
                subject=f"Fwd: {sl.opportunity_id} — Q1 Closing Comfort & Custom Terms",
                body=sl.summary,
                sent_at=sl.sent_at,
                circle=sl.circle,
                origin_group=sl.origin_group,
                is_mundane=False,
            )
    elif lens == "third_party_risk":
        vendor_risk, vr_chats, _ = build_vendor_risk_scenario_data(
            regime=regime, base_date_prefix=base_date_prefix
        )
        for c_item in vr_chats:
            chat.post(
                channel=c_item["channel"],
                sender=actors[c_item["sender_id"]],
                ts=c_item["ts"],
                text=c_item["text"],
                origin_group=c_item["origin_group"],
                is_mundane=False,
            )

    return IntranetState(
        chat=chat,
        mail_calendar=mail_cal,
        wiki=wiki,
        tickets=tickets,
        tavistock_hr=hr,
        ledgerline_erp=erp,
        keystave_iam=iam,
        facility_acs=acs,
        approval_ledger=approval_ledger,
        ethics_hotline=ethics_hotline,
        vendor_risk=vendor_risk,
        crm_deals=crm_deals,
        secops_dlp=secops_dlp,
    )
