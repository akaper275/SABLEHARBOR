"""Parallel ProcessPoolExecutor compilation driver with deterministic ordering."""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from tools.evidence_universe.brands import resolve_brand
from tools.evidence_universe.canon import classify_canon_state
from tools.evidence_universe.controls import load_control_catalog, map_record_controls
from tools.evidence_universe.intake import DEFAULT_SOURCE_ROOT, load_source_records
from tools.evidence_universe.manifest import build_manifest_dict, write_manifest_atomic
from tools.evidence_universe.models import (
    FORMAT_MEDIA_TYPES,
    ArtifactFormat,
    BrandSpec,
    CompiledArtifact,
    RenderPlan,
    SourceRecord,
)
from tools.evidence_universe.renderers import render_artifact
from tools.evidence_universe.routing import route_record


def record_has_exceptions(record: SourceRecord) -> bool:
    """Detect honest seeded discrepancies/exceptions in a source record without altering them."""
    if not isinstance(record.payload, dict):
        return False
    if record.payload.get("epistemic_state") in {"CONFLICT", "RECORDED_WITH_OPEN_ITEMS"}:
        return True
    containers: list[dict[str, Any]] = [record.payload]
    detail = record.payload.get("detail")
    if isinstance(detail, dict):
        containers.append(detail)
    for container in containers:
        ex = container.get("exceptions")
        if isinstance(ex, list) and len(ex) > 0:
            return True
        if container.get("balanced") is False:
            return True
        variance = container.get("variance") or container.get("reconciling_difference")
        if isinstance(variance, (int, float)) and abs(float(variance)) > 1e-9:
            return True
        if isinstance(variance, str) and variance.strip():
            cleaned_var = variance.strip().replace(",", "")
            try:
                if abs(float(cleaned_var)) > 1e-9:
                    return True
            except ValueError:
                if cleaned_var.lower() not in {"none", "null", "n/a", "-", "—", "zero"}:
                    return True
    return False


def _build_supersedes_index(
    planned_pairs: list[tuple[SourceRecord, list[RenderPlan]]],
) -> dict[tuple[str, str, str, int, ArtifactFormat], str | None]:
    """Compute deterministic acyclic supersedes links per (history, system, record, fmt)."""
    series: dict[tuple[str, str, str, ArtifactFormat], list[tuple[int, str]]] = defaultdict(list)
    for rec, plans in planned_pairs:
        for plan in plans:
            series[(rec.history_id, rec.system, rec.record, plan.fmt)].append(
                (rec.version, plan.artifact_id)
            )
    index: dict[tuple[str, str, str, int, ArtifactFormat], str | None] = {}
    for (hid, sys_name, rec_name, fmt), items in series.items():
        items.sort(key=lambda pair: pair[0])
        prev_id: str | None = None
        for ver, aid in items:
            index[(hid, sys_name, rec_name, ver, fmt)] = prev_id
            prev_id = aid
    return index


def _compile_task(
    task: tuple[SourceRecord, RenderPlan, BrandSpec, str],
) -> CompiledArtifact:
    """Worker entrypoint: render a single artifact atomically via PID-unique temp file."""
    record, plan, brand, history_dir_str = task
    history_dir = Path(history_dir_str)
    output_path = history_dir / plan.rel_path
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_name(f".{output_path.name}.tmp.{os.getpid()}")
    try:
        render_artifact(record, plan, brand, tmp_path)
        raw = tmp_path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        os.replace(tmp_path, output_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    return CompiledArtifact(
        artifact_id=plan.artifact_id,
        history_id=record.history_id,
        path=plan.rel_path,
        control_code=plan.control.control_code,
        slot_key=plan.slot_key,
        title=plan.title,
        media_type=FORMAT_MEDIA_TYPES[plan.fmt],
        sha256=digest,
        source_sha256=record.source_sha256,
        event_at=record.event_at,
        supersedes=plan.supersedes,
        extension_id=record.extension_id,
        system=record.system,
        record=record.record,
        version=record.version,
        template_family=plan.template_family,
        brand_slug=plan.brand_slug,
        canon_state=plan.canon.state,
        ccf_controls=plan.control.ccf_controls,
        soc1_criteria=plan.control.soc1_criteria,
        soc2_criteria=plan.control.soc2_criteria,
        has_exceptions=record_has_exceptions(record),
        bytes=len(raw),
    )


def plan_history_tasks(
    records: list[SourceRecord],
    history_dir: Path,
) -> list[tuple[SourceRecord, RenderPlan, BrandSpec, str]]:
    """Classify canon/brand/controls, compute supersedes links, and build sorted tasks."""
    catalog = load_control_catalog()
    initial_pairs: list[tuple[SourceRecord, list[RenderPlan], BrandSpec]] = []
    for rec in records:
        canon = classify_canon_state(rec)
        brand = resolve_brand(rec)
        ctrl = map_record_controls(rec, catalog)
        plans = route_record(rec, canon, brand, ctrl)
        initial_pairs.append((rec, plans, brand))

    supersedes_index = _build_supersedes_index([(r, p) for r, p, _ in initial_pairs])

    tasks: list[tuple[SourceRecord, RenderPlan, BrandSpec, str]] = []
    history_dir_str = str(history_dir)
    for rec, plans, brand in initial_pairs:
        for plan in plans:
            sup = supersedes_index.get(
                (rec.history_id, rec.system, rec.record, rec.version, plan.fmt)
            )
            final_plan = replace(plan, supersedes=sup) if plan.supersedes != sup else plan
            tasks.append((rec, final_plan, brand, history_dir_str))
    tasks.sort(key=lambda t: (t[0].system, t[0].record, t[0].version, t[1].fmt, t[1].artifact_id))
    return tasks


def execute_tasks(
    tasks: list[tuple[SourceRecord, RenderPlan, BrandSpec, str]],
    *,
    workers: int,
) -> list[CompiledArtifact]:
    """Execute compilation tasks sequentially (workers<=1) or via ProcessPoolExecutor."""
    if not tasks:
        return []
    if workers <= 1:
        compiled = [_compile_task(task) for task in tasks]
    else:
        chunksize = max(1, min(64, len(tasks) // max(1, workers * 4)))
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as executor:
            compiled = list(executor.map(_compile_task, tasks, chunksize=chunksize))
    compiled.sort(key=lambda a: (a.system, a.record, a.version, a.media_type, a.artifact_id))
    return compiled


def compile_universe(
    *,
    source_root: Path = DEFAULT_SOURCE_ROOT,
    output_root: Path = Path("var/evidence-universe"),
    history: str = "all",
    workers: int | None = None,
    skip_source_verify: bool = False,
    record_filter: Callable[[SourceRecord], bool] | None = None,
) -> dict[str, Any]:
    """Compile history-01 and/or history-02 into isolated NAILEX output directories."""
    source_root = Path(source_root)
    output_root = Path(output_root)
    worker_count = workers if workers is not None else (os.cpu_count() or 4)
    if worker_count < 1:
        raise ValueError(f"workers must be >= 1, got {worker_count}")

    source_manifest_sha, all_records = load_source_records(
        source_root,
        history=history,
        verify_source=not skip_source_verify,
        load_payloads=True,
    )
    if record_filter is not None:
        all_records = [rec for rec in all_records if record_filter(rec)]

    by_history: dict[str, list[SourceRecord]] = defaultdict(list)
    for rec in all_records:
        by_history[rec.history_id].append(rec)

    summaries: dict[str, Any] = {}
    for hid in sorted(by_history):
        records = by_history[hid]
        history_dir = output_root / hid
        history_dir.mkdir(parents=True, exist_ok=True)

        tasks = plan_history_tasks(records, history_dir)
        compiled = execute_tasks(tasks, workers=worker_count)

        branch = records[0].branch if records else ""
        system_count = len({rec.system for rec in records})
        manifest_dict = build_manifest_dict(
            history_id=hid,
            branch=branch,
            source_manifest_sha256=source_manifest_sha,
            source_version_count=len(records),
            source_system_count=system_count,
            artifacts=compiled,
        )
        write_manifest_atomic(history_dir / "manifest.json", manifest_dict)
        summaries[hid] = {
            "branch": branch,
            "source_version_count": len(records),
            "source_system_count": system_count,
            "artifact_count": len(compiled),
            "format_counts": manifest_dict["format_counts"],
            "canon_state_counts": manifest_dict["canon_state_counts"],
            "manifest_path": str(history_dir / "manifest.json"),
        }

    return {
        "source_manifest_sha256": source_manifest_sha,
        "workers": worker_count,
        "histories": summaries,
    }
