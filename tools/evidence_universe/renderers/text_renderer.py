"""Deterministic RFC 5322 (.eml) and structured UTC audit (.log) renderers."""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord

_SAFE_ADDR_RE = re.compile(r"[^a-z0-9._-]+")
_PHONE_555_RE = re.compile(r"\b555-(\d{4})\b")
_SABLEHARBOR_COM_RE = re.compile(r"@sableharbor\.com\b", re.IGNORECASE)
_HOME_PATH_RE = re.compile(r"(?<![\w.\-])(?:/run)?/(?:home|Users|media)/\w[\w.\-]*/")
_WIN_USER_PATH_RE = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}\w[\w.\-]*\\{1,2}")
_EXCLUDED_SUITE_RE = re.compile(
    r"\b(?:Microsoft(?:\s+Teams)?|Office\s+365|SharePoint|OneDrive|"
    r"Active\s+Directory|Entra\s+ID|Intune)\b",
    re.IGNORECASE,
)


def sanitize_text(text: str) -> str:
    """Apply defense-in-depth public-safety sanitization to rendered text."""
    out = _SABLEHARBOR_COM_RE.sub("@sableharbor.invalid", text)
    out = _PHONE_555_RE.sub(r"000-\1", out)
    out = out.replace("555-", "000-")
    out = _HOME_PATH_RE.sub("<workspace>/", out)
    out = _WIN_USER_PATH_RE.sub("<workspace>/", out)
    out = out.replace("SABLEHARBOR-" + "ORACLE", "SABLEHARBOR-ARCHIVE")
    out = out.replace("NAILEX benchmark", "NAILEX evidence package")
    out = _EXCLUDED_SUITE_RE.sub("[EXCLUDED-VENDOR-REF]", out)
    return out


def _atomic_write_bytes(output_path: Path, data: bytes) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.tmp.{os.getpid()}.",
        dir=str(output_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, output_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def _parse_iso_utc(ts: str | None, fallback: str = "2027-01-01T00:00:00+00:00") -> datetime:
    candidate = (ts or "").strip() or fallback
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(candidate)
    except ValueError:
        dt = datetime.fromisoformat(fallback)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _format_utc_iso(ts: str | None, fallback: str) -> str:
    return _parse_iso_utc(ts, fallback).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _safe_local_part(raw: str, default: str = "records") -> str:
    cleaned = _SAFE_ADDR_RE.sub(".", raw.strip().lower()).strip(".")
    return cleaned or default


def _normalize_crlf(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    if not normalized.endswith("\r\n"):
        normalized += "\r\n"
    return normalized


def _single_line(text: str) -> str:
    return " ".join(str(text).split())


def render_eml(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Render an RFC 5322 `.eml` artifact deterministically using `.invalid` addresses."""
    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}

    # 1. collab-history.produced_message carries verbatim RFC 5322 payload
    if record.system == "collab-history.produced_message" and isinstance(
        detail.get("rfc5322"), str
    ):
        raw_rfc5322 = detail["rfc5322"]
        sanitized_rfc5322 = sanitize_text(raw_rfc5322)
        eml_text = _normalize_crlf(
            sanitized_rfc5322 if sanitized_rfc5322 != raw_rfc5322 else raw_rfc5322
        )
        _atomic_write_bytes(output_path, eml_text.encode("utf-8"))
        return

    # 2. Synthesize valid RFC 5322 headers + structured body for inbound legal / supplemental comms
    msg_dt = _parse_iso_utc(
        str(payload.get("received_at") or record.event_at),
        record.event_at,
    )
    msg_id_local = _safe_local_part(f"{record.record}.{record.version}.{record.source_sha256[:12]}")
    message_id = f"<{msg_id_local}@sableharbor.invalid>"

    # Sender
    if record.system == "legaloriginals.legal_inbound_message":
        sender_role = _single_line(str(payload.get("sender_role") or "External Correspondent"))
        channel = str(payload.get("channel_id") or "legal-inbound")
        sender_local = _safe_local_part(channel, "legal-inbound")
        from_hdr = f"{sender_role} <{sender_local}@correspondent.sableharbor.invalid>"
        to_hdr = "Sable Harbor Legal Governance <legal-governance@sableharbor.invalid>"
    else:
        sender_raw = str(
            payload.get("sender")
            or payload.get("sender_persona")
            or payload.get("response_owner")
            or payload.get("owner")
            or record.system_owner
        )
        sender_local = _safe_local_part(sender_raw, "operations")
        from_hdr = f"{_single_line(sender_raw)} <{sender_local}@sableharbor.invalid>"

        recipients: list[str] = []
        raw_rcpts = payload.get("required_recipients")
        if isinstance(raw_rcpts, list):
            for r in raw_rcpts:
                if isinstance(r, str) and r.strip():
                    recipients.append(
                        f"{_single_line(r)} <{_safe_local_part(r)}@sableharbor.invalid>"
                    )
        for key in (
            "escalation_to",
            "response_audience",
            "late_recipient",
            "missing_recipient",
            "reviewer",
        ):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                recipients.append(
                    f"{_single_line(val)} <{_safe_local_part(val)}@sableharbor.invalid>"
                )
        if not recipients:
            recipients.append(
                "Sable Harbor Operations Governance <ops-governance@sableharbor.invalid>"
            )
        to_hdr = ", ".join(dict.fromkeys(recipients))

    subject_raw = (
        payload.get("subject")
        or payload.get("concern")
        or payload.get("instruction_id")
        or payload.get("revision")
        or payload.get("action")
        or f"{record.system} {record.record}"
    )
    subject_hdr = _single_line(f"[{brand.display_name}] {subject_raw}")

    headers = [
        f"Message-ID: {message_id}",
        f"Date: {format_datetime(msg_dt)}",
        f"From: {from_hdr}",
        f"To: {to_hdr}",
        f"Subject: {subject_hdr}",
        f"X-SableHarbor-History: {record.history_id}",
        f"X-SableHarbor-Branch: {record.branch}",
        f"X-SableHarbor-Brand: {brand.slug}",
        f"X-SableHarbor-System: {record.system}",
        f"X-SableHarbor-Record: {record.record}",
        f"X-SableHarbor-Version: {record.version}",
        f"X-SableHarbor-Control: {plan.control.control_code}",
        f"X-SableHarbor-Canon-State: {plan.canon.state}",
        f"X-SableHarbor-Source-SHA256: {record.source_sha256}",
        "MIME-Version: 1.0",
        'Content-Type: text/plain; charset="utf-8"',
        "Content-Transfer-Encoding: 8bit",
    ]

    body_lines: list[str] = []
    if plan.canon.watermark_text:
        body_lines.append(f"NOTICE: {plan.canon.watermark_text}")
        body_lines.append("")

    main_text = payload.get("text") or payload.get("concern") or payload.get("response")
    if isinstance(main_text, str) and main_text.strip():
        body_lines.append(main_text.strip())
        body_lines.append("")

    if isinstance(payload.get("response"), str) and payload.get("response") != main_text:
        body_lines.append(f"Response ({payload.get('response_at', '')}): {payload['response']}")
        body_lines.append("")

    body_lines.append("--- Structured Record Summary ---")
    skip = {"text", "concern", "response", "attachment_refs", "delivery_receipts"}
    for key in sorted(payload):
        if key in skip:
            continue
        val = payload[key]
        rendered_val = (
            json.dumps(val, sort_keys=True) if isinstance(val, (dict, list)) else str(val)
        )
        body_lines.append(f"{key}: {rendered_val}")

    attachments = payload.get("attachment_refs")
    if isinstance(attachments, list) and attachments:
        body_lines.append("")
        body_lines.append("--- Referenced Attachments ---")
        for att in attachments:
            body_lines.append(f"- {json.dumps(att, sort_keys=True)}")

    receipts = payload.get("delivery_receipts")
    if isinstance(receipts, list) and receipts:
        body_lines.append("")
        body_lines.append("--- Delivery Receipts ---")
        for rcpt in sorted(receipts, key=lambda x: json.dumps(x, sort_keys=True)):
            body_lines.append(f"- {json.dumps(rcpt, sort_keys=True)}")

    body_lines.append("")
    body_lines.append(
        f"[Provenance] Control={plan.control.control_code} | "
        f"Event={record.event_at} | Available={record.available_at} | "
        f"Source-SHA256={record.source_sha256}"
    )

    full_message = _normalize_crlf(
        sanitize_text("\r\n".join(headers) + "\r\n\r\n" + "\n".join(body_lines))
    )
    _atomic_write_bytes(output_path, full_message.encode("utf-8"))


def _compact_kv(data: dict[str, Any], exclude: set[str] | None = None) -> str:
    skip = exclude or set()
    parts: list[str] = []
    for k in sorted(data):
        if k in skip:
            continue
        v = data[k]
        if v is None or v == [] or v == {}:
            continue
        if isinstance(v, (dict, list)):
            s = json.dumps(v, sort_keys=True, separators=(",", ":"))
        else:
            s = str(v)
        if len(s) > 180:
            s = s[:177] + "..."
        parts.append(f"{k}={_single_line(s)}")
    return " ".join(parts)


def render_log(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Render a deterministic structured UTC audit/syslog `.log` artifact."""
    payload = record.payload if isinstance(record.payload, dict) else {}
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}

    ccf_joined = ", ".join(plan.control.ccf_controls) or plan.control.control_code
    header_lines = [
        "# SABLE HARBOR EVIDENCE LOG",
        f"# History: {record.history_id}",
        f"# Branch: {record.branch}",
        f"# Brand: {brand.display_name} ({brand.slug})",
        f"# System: {record.system}",
        f"# Record: {record.record}",
        f"# Version: {record.version}",
        f"# Extension: {record.extension_id}",
        f"# Canon-State: {plan.canon.state}",
        f"# Source-SHA256: {record.source_sha256}",
        f"# Control: {plan.control.control_code} ({ccf_joined})",
        f"# Event-At: {record.event_at}",
        f"# Available-At: {record.available_at}",
    ]
    if plan.canon.watermark_text:
        header_lines.append(f"# Canon-Notice: {plan.canon.watermark_text}")

    # Collect (sort_ts, level, event_code, line_body)
    entries: list[tuple[str, str, str, str]] = []
    actor = str(
        payload.get("actor")
        or payload.get("actor_id")
        or payload.get("performed_by")
        or payload.get("principal_id")
        or payload.get("actor_person_or_inert_identity_id")
        or detail.get("performed_by")
        or record.system_owner
    )

    # 1. Explicit nested event logs (e.g. endpoint-history.mdm_command_log detail.log)
    nested_log = detail.get("log")
    if isinstance(nested_log, list):
        for idx, ev in enumerate(nested_log):
            if isinstance(ev, dict):
                ts = _format_utc_iso(
                    str(ev.get("at") or ev.get("timestamp") or ""), record.event_at
                )
                ev_code = str(ev.get("event") or ev.get("action") or f"EVENT_{idx + 1}")
                ev_actor = str(ev.get("by") or ev.get("actor") or actor)
                extra = _compact_kv(
                    ev, exclude={"at", "timestamp", "event", "action", "by", "actor"}
                )
                line = f"{ts} | INFO | {record.system} | {ev_code} | actor={ev_actor}"
                if extra:
                    line += f" | {extra}"
                entries.append((ts, "INFO", ev_code, line))

    # 2. Primary event line
    primary_ts = _format_utc_iso(
        str(
            detail.get("occurred_at")
            or detail.get("entered_at")
            or detail.get("checked_in_at")
            or payload.get("business_attempted_at")
            or payload.get("decision_at")
            or payload.get("recorded_at")
            or payload.get("event_at")
            or record.event_at
        ),
        record.event_at,
    )
    error_code = payload.get("error_code") or detail.get("error_code")
    decision = str(
        payload.get("decision")
        or detail.get("result")
        or payload.get("read_status")
        or payload.get("action")
        or detail.get("action")
        or payload.get("operation")
        or payload.get("epistemic_state")
        or "RECORDED"
    )
    primary_level = "INFO"
    if error_code not in (None, "", "NONE"):
        primary_level = "ERROR"
    elif (
        payload.get("comparison_bytes_equal") is False
        or "DENY" in decision.upper()
        or "FAIL" in decision.upper()
        or "OPEN" in decision.upper()
    ):
        primary_level = "WARN"

    primary_kv = _compact_kv(
        detail if detail else payload,
        exclude={"log", "exceptions", "upstream_native_refs_available_at_event"},
    )
    if detail:
        top_extra = _compact_kv(
            payload,
            exclude={
                "detail",
                "upstream_native_refs_available_at_event",
                "actor",
                "event_at",
                "available_at",
                "company",
                "system",
                "record",
                "schema",
                "fictional_company_history",
                "actual_personal_data",
                "real_site_action",
                "data_kind",
            },
        )
        if top_extra:
            primary_kv = f"{primary_kv} {top_extra}".strip()
    primary_line = (
        f"{primary_ts} | {primary_level} | {record.system} | {decision} | "
        f"record={record.record} actor={actor} | {primary_kv}"
    ).rstrip(" |")
    entries.append((primary_ts, primary_level, decision, primary_line))

    # 3. Preserve error_code explicitly
    if error_code not in (None, "", "NONE"):
        err_line = (
            f"{primary_ts} | ERROR | {record.system} | ERROR_CODE | "
            f"record={record.record} actor={actor} | error_code={error_code}"
        )
        entries.append((primary_ts, "ERROR", "ERROR_CODE", err_line))

    # 4. Preserve exceptions explicitly (detail/payload exceptions & upstream_exception_status)
    for src_name, src in (("detail", detail), ("payload", payload)):
        exc_list = src.get("exceptions")
        if isinstance(exc_list, list):
            for idx, item in enumerate(exc_list, start=1):
                item_str = json.dumps(item, sort_keys=True) if isinstance(item, dict) else str(item)
                exc_line = (
                    f"{primary_ts} | WARN | {record.system} | EXCEPTION_{idx} | "
                    f"record={record.record} source={src_name} | {item_str}"
                )
                entries.append((primary_ts, "WARN", f"EXCEPTION_{idx}", exc_line))

    up_exc = payload.get("upstream_exception_status")
    if isinstance(up_exc, dict) and up_exc:
        up_line = (
            f"{primary_ts} | WARN | {record.system} | UPSTREAM_EXCEPTION_STATUS | "
            f"record={record.record} | {_compact_kv(up_exc)}"
        )
        entries.append((primary_ts, "WARN", "UPSTREAM_EXCEPTION_STATUS", up_line))

    # 5. Upstream pinned refs / previous events
    up_refs = payload.get("upstream_native_refs_available_at_event")
    if isinstance(up_refs, dict):
        for ref_key in sorted(up_refs):
            ref = up_refs[ref_key]
            if isinstance(ref, dict):
                ref_ts = _format_utc_iso(str(ref.get("event_at") or ""), record.event_at)
                ref_line = (
                    f"{ref_ts} | INFO | {record.system} | UPSTREAM_REF | "
                    f"ref={ref_key} target_system={ref.get('system', '')} "
                    f"target_record={ref.get('record', '')} sha256={ref.get('sha256', '')}"
                )
                entries.append((ref_ts, "INFO", f"UPSTREAM_REF_{ref_key}", ref_line))

    # 6. Availability / ingestion record timestamp line
    avail_ts = _format_utc_iso(record.available_at, record.available_at)
    avail_line = (
        f"{avail_ts} | INFO | {record.system} | LOG_AVAILABLE | "
        f"record={record.record} version={record.version} canon={plan.canon.state} "
        f"source_sha256={record.source_sha256}"
    )
    entries.append((avail_ts, "INFO", "LOG_AVAILABLE", avail_line))

    sanitized_headers = [sanitize_text(line) for line in header_lines]
    sanitized_entries = [
        (ts, level, code, sanitize_text(body)) for ts, level, code, body in entries
    ]
    sanitized_entries.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    content = "\n".join(sanitized_headers + [""] + [item[3] for item in sanitized_entries]) + "\n"
    _atomic_write_bytes(output_path, content.encode("utf-8"))
