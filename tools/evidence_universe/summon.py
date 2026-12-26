"""NAILEX ``summon`` engine covering all 166 SH-* controls across 2027-Q1..FY2027."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tools.evidence_universe.brands import BRAND_SPECS
from tools.evidence_universe.compiler import execute_tasks, plan_history_tasks
from tools.evidence_universe.controls import (
    DEFAULT_CATALOG_PATH,
    DEFAULT_COORDINATION_PATH,
    load_control_catalog,
    map_record_controls,
)
from tools.evidence_universe.intake import DEFAULT_SOURCE_ROOT, load_source_records
from tools.evidence_universe.manifest import (
    NAILEX_SCHEMA,
    build_manifest_dict,
    write_manifest_atomic,
)
from tools.evidence_universe.models import (
    FORMAT_MEDIA_TYPES,
    CanonClassification,
    CatalogControl,
    CompiledArtifact,
    ControlMapping,
    RenderPlan,
    SourceRecord,
)
from tools.evidence_universe.renderers import render_artifact

PERIOD_BOUNDS: dict[str, tuple[datetime, datetime]] = {
    "2027-Q1": (
        datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC),
        datetime(2027, 4, 1, 0, 0, 0, tzinfo=UTC),
    ),
    "2027-Q2": (
        datetime(2027, 4, 1, 0, 0, 0, tzinfo=UTC),
        datetime(2027, 7, 1, 0, 0, 0, tzinfo=UTC),
    ),
    "2027-Q3": (
        datetime(2027, 7, 1, 0, 0, 0, tzinfo=UTC),
        datetime(2027, 10, 1, 0, 0, 0, tzinfo=UTC),
    ),
    "2027-Q4": (
        datetime(2027, 10, 1, 0, 0, 0, tzinfo=UTC),
        datetime(2028, 1, 1, 0, 0, 0, tzinfo=UTC),
    ),
    "FY2027": (
        datetime(2027, 1, 1, 0, 0, 0, tzinfo=UTC),
        datetime(2028, 3, 1, 0, 0, 0, tzinfo=UTC),
    ),
}

# Controls tied to Sept 2026 DESIGN_ONLY / PROCUREMENT_PENDING vendor/colo architectures
# when no live operating evidence exists for the summoned period.
_DESIGN_SPEC_CONTROLS: dict[str, str] = {
    "SH-BCM-001": "Switch Reno / IDACORE Boise",
    "SH-BCM-004": "Switch Reno / IDACORE Boise",
    "SH-IAM-001": "Okta / IBM Security Verify / SAP SuccessFactors",
    "SH-IAM-002": "Okta / IBM Security Verify",
    "SH-SEC-001": "Palo Alto Cortex/Prisma",
    "SH-SEC-002": "Palo Alto Cortex/Prisma",
    "SH-SEC-005": "IBM MaaS360 / Palo Alto Cortex/Prisma",
}


class SummonInputError(ValueError):
    """Invalid control, history, or period (CLI exit code 2)."""


class SummonArchiveError(RuntimeError):
    """Missing or corrupt source/compiled archive (CLI exit code 3)."""


def _parse_utc(ts: str) -> datetime:
    normalized = ts.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _in_period(event_at: str, available_at: str, period: str) -> bool:
    start, end = PERIOD_BOUNDS[period]
    raw = event_at or available_at
    if not raw:
        return False
    dt = _parse_utc(raw)
    return start <= dt < end


def _copy_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.tmp.{os.getpid()}")
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def _manifest_entry_to_compiled(
    entry: dict[str, Any],
    history_id: str,
) -> CompiledArtifact:
    return CompiledArtifact(
        artifact_id=str(entry["artifact_id"]),
        history_id=history_id,
        path=str(entry["path"]),
        control_code=str(entry["control_code"]),
        slot_key=str(entry["slot_key"]),
        title=str(entry["title"]),
        media_type=str(entry["media_type"]),
        sha256=str(entry["sha256"]),
        source_sha256=str(entry["source_sha256"]),
        event_at=str(entry["event_at"]),
        supersedes=entry.get("supersedes"),
        extension_id=str(entry.get("extension_id", "BASE-SNAPSHOT")),
        system=str(entry.get("system", "")),
        record=str(entry.get("record", "")),
        version=int(entry.get("version", 1)),
        template_family=str(entry.get("template_family", "")),
        brand_slug=str(entry.get("brand_slug", "sable-harbor")),
        canon_state=entry.get("canon_state", "OPERATING_RECORDED"),
        ccf_controls=tuple(entry.get("ccf_controls", ())),
        soc1_criteria=tuple(entry.get("soc1_criteria", ())),
        soc2_criteria=tuple(entry.get("soc2_criteria", ())),
        has_exceptions=bool(entry.get("has_exceptions", False)),
        bytes=int(entry.get("bytes", 0)),
    )


def _relink_supersedes(artifacts: list[CompiledArtifact]) -> list[CompiledArtifact]:
    """Rebuild supersedes pointers within a filtered artifact set so chains stay valid."""
    series: dict[tuple[str, str, str, str], list[CompiledArtifact]] = defaultdict(list)
    for art in artifacts:
        series[(art.history_id, art.system, art.record, art.media_type)].append(art)

    relinked_by_id: dict[str, str | None] = {}
    for items in series.values():
        items.sort(key=lambda a: (a.version, a.artifact_id))
        prev_id: str | None = None
        for item in items:
            relinked_by_id[item.artifact_id] = prev_id
            prev_id = item.artifact_id

    return [
        replace(art, supersedes=relinked_by_id[art.artifact_id])
        if art.supersedes != relinked_by_id[art.artifact_id]
        else art
        for art in artifacts
    ]


def _emit_catalog_gap_artifact(
    *,
    control: CatalogControl,
    history_id: str,
    branch: str,
    period: str,
    out_dir: Path,
    catalog_sha256: str,
) -> CompiledArtifact:
    """Emit a canon-faithful pdf_design_procurement_spec or pdf_pbc_deficiency_letter."""
    vendor_target = _DESIGN_SPEC_CONTROLS.get(control.control_id)
    if vendor_target is not None:
        canon_state = "DESIGN_ONLY"
        template_family = "pdf_design_procurement_spec"
        watermark = "DESIGN_ONLY / PROCUREMENT_PENDING — NOT DEPLOYED"
        rel_path = f"artifacts/design-spec/{control.control_id}-{period}-design-spec.pdf"
        slot_key = "design_procurement_spec"
        title = f"{control.control_id} | Design & Procurement Specification ({period})"
        reasons = ("catalog_gap:sept_2026_vendor_or_colo_target_not_deployed",)
    else:
        canon_state = "DEFICIENCY_UNESTABLISHED"
        template_family = "pdf_pbc_deficiency_letter"
        watermark = "DEFICIENCY — NOT ESTABLISHED"
        rel_path = f"artifacts/pbc-deficiency/{control.control_id}-{period}-deficiency.pdf"
        slot_key = "pbc_deficiency_letter"
        title = f"{control.control_id} | PBC Deficiency & Unestablished Evidence Notice ({period})"
        reasons = (f"catalog_gap:no_operating_evidence_for_{history_id}_{period}",)

    period_start_iso = PERIOD_BOUNDS[period][0].isoformat()
    canon = CanonClassification(
        state=canon_state,  # type: ignore[arg-type]
        reasons=reasons,
        watermark_text=watermark,
        vendor_design_target=vendor_target,
    )
    ctrl_map = ControlMapping(
        control_code=control.control_id,
        ccf_controls=(control.control_id,),
        soc1_criteria=control.soc1_criteria,
        soc2_criteria=control.soc2_criteria,
        domain=control.domain,
    )
    synth_record = SourceRecord(
        history_id=history_id,
        branch=branch,
        company="SABLE-HARBOR-REFERENCE",
        system="ccf-catalog-gap",
        record=f"{control.control_id}-{period}",
        version=1,
        extension_id="CATALOG-SYNTHESIS",
        event_at=period_start_iso,
        available_at=period_start_iso,
        imported_at=period_start_iso,
        origin=str(DEFAULT_CATALOG_PATH),
        media_type="application/json",
        source_path=str(DEFAULT_CATALOG_PATH),
        source_sha256=catalog_sha256,
        delivered_sha256=catalog_sha256,
        relationship="original",
        system_owner=control.owner_role,
        provenance={
            "catalog_path": str(DEFAULT_CATALOG_PATH),
            "coordination_path": str(DEFAULT_COORDINATION_PATH),
        },
        payload={
            "control_id": control.control_id,
            "control_statement": control.statement,
            "objective": control.objective,
            "owner_role": control.owner_role,
            "frequency": control.frequency,
            "natural_evidence": control.natural_evidence,
            "primary_person_id": control.primary_person_id,
            "custodian_person_id": control.custodian_person_id,
            "reviewer_person_id": control.reviewer_person_id,
            "operating_reviewer_person_id": control.operating_reviewer_person_id,
            "history_id": history_id,
            "period": period,
            "canon_state": canon_state,
            "gap_reasons": list(reasons),
            "vendor_design_target": vendor_target,
            "not_established_note": (
                "No operating evidence exists in this history/period; per Sable Harbor canon, "
                "operating effectiveness is NOT ASSERTED and no synthetic logs are fabricated."
            ),
        },
    )
    artifact_id = f"{history_id}::ccf-catalog-gap::{control.control_id}-{period}::v0001::pdf"
    synth_plan = RenderPlan(
        artifact_id=artifact_id,
        rel_path=rel_path,
        fmt="pdf",
        template_family=template_family,
        ui_vendor=None,
        brand_slug="sable-harbor",
        slot_key=slot_key,
        title=title,
        control=ctrl_map,
        canon=canon,
        supersedes=None,
    )
    brand = BRAND_SPECS["sable-harbor"]
    out_file = out_dir / rel_path
    out_file.parent.mkdir(parents=True, exist_ok=True)
    tmp_file = out_file.with_name(f".{out_file.name}.tmp.{os.getpid()}")
    try:
        render_artifact(synth_record, synth_plan, brand, tmp_file)
        raw = tmp_file.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        os.replace(tmp_file, out_file)
    except BaseException:
        if tmp_file.exists():
            tmp_file.unlink()
        raise

    return CompiledArtifact(
        artifact_id=artifact_id,
        history_id=history_id,
        path=rel_path,
        control_code=control.control_id,
        slot_key=slot_key,
        title=title,
        media_type=FORMAT_MEDIA_TYPES["pdf"],
        sha256=digest,
        source_sha256=catalog_sha256,
        event_at=period_start_iso,
        supersedes=None,
        extension_id="CATALOG-SYNTHESIS",
        system="ccf-catalog-gap",
        record=f"{control.control_id}-{period}",
        version=1,
        template_family=template_family,
        brand_slug=brand.slug,
        canon_state=canon_state,  # type: ignore[arg-type]
        ccf_controls=(control.control_id,),
        soc1_criteria=control.soc1_criteria,
        soc2_criteria=control.soc2_criteria,
        has_exceptions=False,
        bytes=len(raw),
    )


def summon_evidence(
    *,
    control: str,
    history: str,
    period: str = "FY2027",
    out: Path | None = None,
    compiled_root: Path = Path("var/evidence-universe"),
    source_root: Path = DEFAULT_SOURCE_ROOT,
    workers: int | None = None,
    no_compile: bool = False,
    skip_source_verify: bool = False,
) -> dict[str, Any]:
    """Assemble NAILEX evidence package for one control or all 166 SH-* catalog controls."""
    catalog = load_control_catalog()
    if history not in {"history-01", "history-02"}:
        raise SummonInputError(
            f"Invalid --history {history!r}; expected 'history-01' or 'history-02'"
        )
    if period not in PERIOD_BOUNDS:
        raise SummonInputError(
            f"Invalid --period {period!r}; expected one of {sorted(PERIOD_BOUNDS)}"
        )
    if control != "ALL" and control not in catalog:
        raise SummonInputError(
            f"Unknown --control {control!r}; expected 'ALL' or one of {len(catalog)} SH-* IDs"
        )

    target_controls = sorted(catalog) if control == "ALL" else [control]
    target_set = set(target_controls)
    out_dir = (
        Path(out)
        if out is not None
        else Path(f"var/evidence-universe/summon/{history}/{control}")
    )
    out_dir.mkdir(parents=True, exist_ok=True)

    catalog_sha256 = hashlib.sha256(DEFAULT_CATALOG_PATH.read_bytes()).hexdigest()
    source_manifest_path = Path(source_root) / "manifest.json"
    if not source_manifest_path.is_file():
        raise SummonArchiveError(f"Source manifest not found: {source_manifest_path}")
    source_manifest_sha = hashlib.sha256(source_manifest_path.read_bytes()).hexdigest()

    compiled_dir = Path(compiled_root) / history
    compiled_manifest_path = compiled_dir / "manifest.json"
    branch = "HARBOR-OPERATIONS-A" if history == "history-01" else "HARBOR-OPERATIONS-B"

    matched_artifacts: list[CompiledArtifact] = []

    if compiled_manifest_path.is_file():
        try:
            manifest_data = json.loads(compiled_manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise SummonArchiveError(
                f"Corrupt compiled manifest {compiled_manifest_path}: {exc}"
            ) from exc
        if (
            manifest_data.get("schema") != NAILEX_SCHEMA
            or manifest_data.get("history_id") != history
            or manifest_data.get("source_manifest_sha256") != source_manifest_sha
            or not isinstance(manifest_data.get("artifacts"), list)
        ):
            raise SummonArchiveError(
                f"Invalid or stale compiled manifest: {compiled_manifest_path}"
            )

        branch = str(manifest_data.get("branch", branch))

        for entry in manifest_data["artifacts"]:
            ccf = set(entry.get("ccf_controls", []))
            ccode = str(entry.get("control_code", ""))
            if ccode not in target_set and not (ccf & target_set):
                continue
            if not _in_period(str(entry.get("event_at", "")), "", period):
                continue
            rel = str(entry["path"])
            src_file = compiled_dir / rel
            if not src_file.is_file():
                raise SummonArchiveError(f"Compiled artifact missing on disk: {src_file}")
            _copy_atomic(src_file, out_dir / rel)
            matched_artifacts.append(_manifest_entry_to_compiled(entry, history))
        matched_artifacts = _relink_supersedes(matched_artifacts)
    else:
        if no_compile:
            raise SummonArchiveError(
                f"Compiled archive missing at {compiled_manifest_path} and --no-compile was set"
            )
        worker_count = workers if workers is not None else (os.cpu_count() or 4)
        _, all_records = load_source_records(
            source_root,
            history=history,
            verify_source=not skip_source_verify,
            load_payloads=True,
        )
        filtered: list[SourceRecord] = []
        for rec in all_records:
            if not _in_period(rec.event_at, rec.available_at, period):
                continue
            ctrl_map = map_record_controls(rec, catalog)
            if ctrl_map.control_code in target_set or (set(ctrl_map.ccf_controls) & target_set):
                filtered.append(rec)
        if filtered:
            branch = filtered[0].branch
        tasks = plan_history_tasks(filtered, out_dir)
        matched_artifacts = execute_tasks(tasks, workers=worker_count)

    # Group matched artifacts per control and emit catalog-level deficiency/design PDFs for gaps
    by_control: dict[str, list[CompiledArtifact]] = {cid: [] for cid in target_controls}
    for art in matched_artifacts:
        for cid in target_controls:
            if art.control_code == cid or cid in art.ccf_controls:
                by_control[cid].append(art)

    all_artifacts = list(matched_artifacts)
    control_coverage: dict[str, Any] = {}
    for cid in target_controls:
        items = by_control[cid]
        if not items:
            gap_artifact = _emit_catalog_gap_artifact(
                control=catalog[cid],
                history_id=history,
                branch=branch,
                period=period,
                out_dir=out_dir,
                catalog_sha256=catalog_sha256,
            )
            items.append(gap_artifact)
            all_artifacts.append(gap_artifact)

        canon_states = sorted({item.canon_state for item in items})
        if all(st == "OPERATING_RECORDED" for st in canon_states):
            status = "OPERATING_EVIDENCE_PRESENT"
        elif any(st == "DEFICIENCY_UNESTABLISHED" for st in canon_states):
            status = "DEFICIENCY_OR_UNESTABLISHED"
        elif any(st in {"DESIGN_ONLY", "PROCUREMENT_PENDING"} for st in canon_states):
            status = "DESIGN_OR_PROCUREMENT_PENDING"
        else:
            status = "PROVISIONAL_OR_MIXED"

        control_coverage[cid] = {
            "count": len(items),
            "canon_states": canon_states,
            "status": status,
        }

        if control == "ALL":
            ctrl_items = _relink_supersedes(items)
            per_ctrl_manifest = build_manifest_dict(
                history_id=history,
                branch=branch,
                source_manifest_sha256=source_manifest_sha,
                source_version_count=len({(a.system, a.record, a.version) for a in ctrl_items}),
                source_system_count=len({a.system for a in ctrl_items}),
                artifacts=ctrl_items,
                extra={
                    "summon_control": cid,
                    "summon_period": period,
                    "control_status": status,
                },
            )
            write_manifest_atomic(out_dir / "controls" / cid / "manifest.json", per_ctrl_manifest)

    master_extra: dict[str, Any] = {
        "summon_control": control,
        "summon_period": period,
        "control_coverage": {k: control_coverage[k] for k in sorted(control_coverage)},
    }
    master_manifest = build_manifest_dict(
        history_id=history,
        branch=branch,
        source_manifest_sha256=source_manifest_sha,
        source_version_count=len({(a.system, a.record, a.version) for a in all_artifacts}),
        source_system_count=len({a.system for a in all_artifacts}),
        artifacts=all_artifacts,
        extra=master_extra,
    )
    write_manifest_atomic(out_dir / "manifest.json", master_manifest)

    return {
        "history_id": history,
        "control": control,
        "period": period,
        "out_dir": str(out_dir),
        "manifest_path": str(out_dir / "manifest.json"),
        "artifact_count": len(all_artifacts),
        "controls_covered": len(control_coverage),
        "control_coverage": master_extra["control_coverage"],
    }
