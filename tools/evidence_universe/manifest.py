"""NAILEX-compatible manifest builder and compiled archive verifier."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import openpyxl
import pypdfium2
from PIL import Image

from sable_harbor.exports.safety import (
    FORBIDDEN_BYTES,
    FORBIDDEN_SEMANTIC_FIELD,
    scan_generated_artifacts,
)
from tools.evidence_universe._common import atomic_write_bytes
from tools.evidence_universe.brands import verify_brand_assets
from tools.evidence_universe.intake import (
    DEFAULT_SOURCE_ROOT,
    load_source_records,
    verify_source_delivery,
)
from tools.evidence_universe.models import CompiledArtifact

NAILEX_SCHEMA = "nailex-evidence-universe-v1"

REQUIRED_ARTIFACT_FIELDS = (
    "artifact_id",
    "path",
    "control_code",
    "slot_key",
    "title",
    "media_type",
    "sha256",
    "source_sha256",
    "event_at",
    "supersedes",
)

_WORKSTATION_PATH_RE = re.compile(
    rb"(?<![\w.\-])(?:/run)?/media/(?P<media>\w[\w.\-]*)/"
    rb"|(?<![\w.\-])/(?:home|Users)/(?P<home>\w[\w.\-]*)/"
    rb"|[A-Za-z]:\\{1,2}Users\\{1,2}"
)
_PLACEHOLDER_NAMES = frozenset(
    {b"operator", b"runner", b"user", b"username", b"example", b"private"}
)
_PHONE_555_RE = re.compile(rb"(?:\(\d{3}\)\s*|\b\d{3}-)555-\d{4}\b")
_EMAIL_BYTES_RE = re.compile(
    rb"(?:^|[^a-z0-9._%+-])([a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,})(?:$|[^a-z0-9.-])",
    re.IGNORECASE,
)
_FORBIDDEN_LITERALS = (
    b"@sableharbor.com",
    b"SABLEHARBOR-" + b"ORACLE",
    b"NAILEX benchmark",
    b"Microsoft",
    b"Office 365",
    b"SharePoint",
    b"OneDrive",
    b"Active Directory",
    b"Entra ID",
    b"Microsoft Teams",
    b"Intune",
)
_PDF_FORBIDDEN_BYTES = tuple(
    marker for marker in FORBIDDEN_BYTES if marker not in {b"/home/", b"\\Users\\"}
)
_PDF_STREAM_RE = re.compile(
    rb"(?:^|(?<=[\r\n])|(?<=>>))[ \t]*stream(?:\r\n|\n).*?endstream",
    re.DOTALL,
)


def artifact_to_manifest_entry(artifact: CompiledArtifact) -> dict[str, Any]:
    """Serialize a CompiledArtifact into a NAILEX-compatible manifest entry dict."""
    return {
        "artifact_id": artifact.artifact_id,
        "path": artifact.path,
        "control_code": artifact.control_code,
        "slot_key": artifact.slot_key,
        "title": artifact.title,
        "media_type": artifact.media_type,
        "sha256": artifact.sha256,
        "source_sha256": artifact.source_sha256,
        "event_at": artifact.event_at,
        "supersedes": artifact.supersedes,
        "extension_id": artifact.extension_id,
        "system": artifact.system,
        "record": artifact.record,
        "version": artifact.version,
        "brand_slug": artifact.brand_slug,
        "template_family": artifact.template_family,
        "canon_state": artifact.canon_state,
        "ccf_controls": list(artifact.ccf_controls),
        "soc1_criteria": list(artifact.soc1_criteria),
        "soc2_criteria": list(artifact.soc2_criteria),
        "bytes": artifact.bytes,
        "has_exceptions": artifact.has_exceptions,
    }


def _sorted_artifacts(artifacts: list[CompiledArtifact]) -> list[CompiledArtifact]:
    return sorted(
        artifacts,
        key=lambda a: (a.system, a.record, a.version, a.media_type, a.artifact_id),
    )


def build_manifest_dict(
    *,
    history_id: str,
    branch: str,
    source_manifest_sha256: str,
    source_version_count: int,
    source_system_count: int,
    artifacts: list[CompiledArtifact],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic NAILEX-compatible manifest dictionary."""
    ordered = _sorted_artifacts(artifacts)
    fmt_counts: Counter[str] = Counter()
    canon_counts: Counter[str] = Counter()
    for item in ordered:
        ext = Path(item.path).suffix.lstrip(".") or "unknown"
        fmt_counts[ext] += 1
        canon_counts[item.canon_state] += 1

    payload: dict[str, Any] = {
        "schema": NAILEX_SCHEMA,
        "history_id": history_id,
        "branch": branch,
        "source_manifest_sha256": source_manifest_sha256,
        "source_version_count": source_version_count,
        "source_system_count": source_system_count,
        "artifact_count": len(ordered),
        "format_counts": {k: fmt_counts[k] for k in sorted(fmt_counts)},
        "canon_state_counts": {k: canon_counts[k] for k in sorted(canon_counts)},
        "artifacts": [artifact_to_manifest_entry(item) for item in ordered],
    }
    if extra:
        for key in sorted(extra):
            payload[key] = extra[key]
    return payload


def write_manifest_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Write deterministic JSON manifest atomically via PID-unique temp file."""
    encoded = (json.dumps(payload, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    atomic_write_bytes(path, encoded)


def _scan_artifact_safety(artifact_path: Path, rel_label: str) -> list[str]:
    """Run public-safety checks allowing RFC 2606 ``.invalid`` addresses."""
    failures: list[str] = []
    suffix = artifact_path.suffix.lower()
    raw = artifact_path.read_bytes()
    scan_blobs: list[tuple[str, bytes]] = []

    if suffix == ".pdf":
        page_texts: list[str] = []
        metadata_values: list[str] = []
        try:
            doc = pypdfium2.PdfDocument(artifact_path)
            try:
                for page in doc:
                    text_page = page.get_textpage()
                    try:
                        page_texts.append(text_page.get_text_bounded())
                    finally:
                        text_page.close()
                        page.close()
                metadata_dict = doc.get_metadata_dict()
                metadata_values = [str(val) for val in metadata_dict.values() if val]
            finally:
                doc.close()
        except Exception as exc:
            failures.append(f"unreadable PDF {rel_label}: {exc}")

        extracted_text = "\n".join(page_texts)
        if extracted_text:
            scan_blobs.append((f"{rel_label}:text", extracted_text.encode("utf-8")))
        if metadata_values:
            scan_blobs.append((f"{rel_label}:info", "\n".join(metadata_values).encode("utf-8")))
        structural_bytes = _PDF_STREAM_RE.sub(b"\n", raw)
        scan_blobs.append((f"{rel_label}:structure", structural_bytes))
    else:
        raw_findings = scan_generated_artifacts(artifact_path)
        for finding in raw_findings:
            if finding.startswith("email-address-shaped value in "):
                continue
            failures.append(finding)

        if suffix in {".eml", ".log", ".json", ".txt"}:
            scan_blobs.append((rel_label, raw))
        elif suffix == ".xlsx":
            import zipfile

            try:
                with zipfile.ZipFile(artifact_path) as zf:
                    for info in zf.infolist():
                        scan_blobs.append((f"{rel_label}!{info.filename}", zf.read(info)))
            except zipfile.BadZipFile:
                failures.append(f"corrupt zip container in {rel_label}")

    for label, blob in scan_blobs:
        for match in _WORKSTATION_PATH_RE.finditer(blob):
            name = match.group("media") or match.group("home")
            if name is None or name.lower() not in _PLACEHOLDER_NAMES:
                failures.append(f"workstation path leak in {label}")
                break
        if _PHONE_555_RE.search(blob):
            failures.append(f"555 phone pattern in {label}")
        lower_blob = blob.lower()
        for literal in _FORBIDDEN_LITERALS:
            if literal.lower() in lower_blob:
                lit_str = literal.decode("ascii", "ignore")
                failures.append(f"forbidden literal {lit_str!r} in {label}")
        if suffix == ".pdf":
            for marker in _PDF_FORBIDDEN_BYTES:
                if marker.lower() in lower_blob:
                    failures.append(f"forbidden marker {marker!r} in {label}")
            if FORBIDDEN_SEMANTIC_FIELD.search(blob):
                failures.append(f"hidden-truth/evaluator field marker in {label}")
        if suffix in {".eml", ".log", ".json", ".txt", ".xlsx"} or (
            suffix == ".pdf" and label.endswith((":text", ":info"))
        ):
            for email_match in _EMAIL_BYTES_RE.finditer(blob):
                addr = email_match.group(1).lower()
                if not addr.endswith(b".invalid"):
                    addr_str = addr.decode("utf-8", "ignore")
                    failures.append(f"non-.invalid email address {addr_str!r} in {label}")
    return failures


def _verify_format_structure(artifact_path: Path, rel_label: str) -> list[str]:
    errors: list[str] = []
    suffix = artifact_path.suffix.lower()
    if artifact_path.stat().st_size == 0:
        return [f"empty artifact file: {rel_label}"]

    if suffix == ".pdf":
        head = artifact_path.read_bytes()[:8]
        if not head.startswith(b"%PDF-"):
            errors.append(f"invalid PDF header in {rel_label}")
    elif suffix == ".png":
        try:
            with Image.open(artifact_path) as img:
                if img.size != (2400, 1500):
                    errors.append(
                        f"invalid PNG dimensions {img.size} != (2400, 1500) in {rel_label}"
                    )
        except Exception as exc:
            errors.append(f"corrupt PNG {rel_label}: {exc}")
    elif suffix == ".xlsx":
        try:
            wb = openpyxl.load_workbook(artifact_path, data_only=False, read_only=True)
            try:
                if "IPE_Query" not in wb.sheetnames:
                    errors.append(f"missing IPE_Query sheet in {rel_label}")
                else:
                    ipe_rows = list(wb["IPE_Query"].iter_rows(values_only=True))
                    if len(ipe_rows) < 2:
                        errors.append(f"empty IPE_Query sheet in {rel_label}")
                has_formula = False
                for name in wb.sheetnames:
                    if name == "IPE_Query":
                        continue
                    ws = wb[name]
                    for row in ws.iter_rows(values_only=True):
                        for val in row:
                            if isinstance(val, str) and val.startswith("="):
                                has_formula = True
                                break
                        if has_formula:
                            break
                    if has_formula:
                        break
                if not has_formula:
                    errors.append(f"no live Excel formula (=...) found on data tabs in {rel_label}")
            finally:
                wb.close()
        except Exception as exc:
            errors.append(f"corrupt XLSX {rel_label}: {exc}")
    elif suffix in {".eml", ".log"}:
        try:
            text = artifact_path.read_bytes().decode("utf-8")
            if not text.strip():
                errors.append(f"blank text artifact {rel_label}")
        except UnicodeDecodeError as exc:
            errors.append(f"invalid UTF-8 in {rel_label}: {exc}")
    else:
        errors.append(f"unsupported compiled artifact extension {suffix!r} for {rel_label}")
    return errors


def _verify_supersedes_acyclic(entries: list[dict[str, Any]], history_id: str) -> list[str]:
    errors: list[str] = []
    by_id: dict[str, dict[str, Any]] = {}
    for entry in entries:
        aid = str(entry["artifact_id"])
        if aid in by_id:
            errors.append(f"duplicate artifact_id {aid!r} in {history_id}")
        by_id[aid] = entry

    for aid, entry in by_id.items():
        sup = entry.get("supersedes")
        if sup is None:
            continue
        if sup not in by_id:
            errors.append(f"{aid} supersedes missing artifact {sup!r}")
            continue
        parent = by_id[sup]
        if (
            parent.get("system") != entry.get("system")
            or parent.get("record") != entry.get("record")
            or parent.get("media_type") != entry.get("media_type")
        ):
            errors.append(f"{aid} supersedes cross-series artifact {sup!r}")
        if int(parent.get("version", 0)) >= int(entry.get("version", 0)):
            errors.append(f"{aid} supersedes non-prior version {sup!r}")

        seen: set[str] = {aid}
        cur: str | None = str(sup)
        while cur is not None:
            if cur in seen:
                errors.append(f"cycle in supersedes chain starting at {aid!r}")
                break
            seen.add(cur)
            nxt = by_id.get(cur, {}).get("supersedes")
            cur = str(nxt) if nxt is not None else None
    return errors


def verify_compiled_archive(
    output_root: Path,
    *,
    source_root: Path = DEFAULT_SOURCE_ROOT,
    history: str = "all",
    check_determinism: bool = False,
    skip_source_verify: bool = False,
) -> dict[str, Any]:
    """Verify compiled NAILEX archive completeness, hashes, formulas, safety, and isolation."""
    output_root = Path(output_root)
    source_root = Path(source_root)
    failures: list[str] = []

    missing_brands = verify_brand_assets()
    for rel in missing_brands:
        failures.append(f"missing brand asset: {rel}")

    if not skip_source_verify:
        try:
            verify_source_delivery(source_root)
        except Exception as exc:
            failures.append(f"source delivery verification failed: {exc}")

    histories = ["history-01", "history-02"] if history == "all" else [history]
    try:
        source_manifest_sha, source_records = load_source_records(
            source_root,
            history=history,
            verify_source=False,
            load_payloads=False,
        )
    except Exception as exc:
        err_msg = f"failed to load source manifest: {exc}"
        all_failures = [*failures, err_msg]
        return {
            "ok": False,
            "failure_count": len(all_failures),
            "failures": all_failures,
            "histories": {},
        }

    source_by_history: dict[str, list[Any]] = {h: [] for h in histories}
    for rec in source_records:
        source_by_history[rec.history_id].append(rec)

    seen_global_artifact_ids: set[str] = set()
    history_summaries: dict[str, Any] = {}

    for hid in histories:
        hist_dir = output_root / hid
        manifest_path = hist_dir / "manifest.json"
        if not manifest_path.is_file():
            failures.append(f"missing compiled manifest: {manifest_path}")
            continue

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception as exc:
            failures.append(f"invalid manifest JSON {manifest_path}: {exc}")
            continue

        if manifest.get("schema") != NAILEX_SCHEMA:
            failures.append(f"invalid manifest schema in {hid}: {manifest.get('schema')!r}")
        if manifest.get("history_id") != hid:
            failures.append(f"history_id mismatch in {hid}: {manifest.get('history_id')!r}")
        if manifest.get("source_manifest_sha256") != source_manifest_sha:
            failures.append(f"source_manifest_sha256 mismatch in {hid}")

        entries = manifest.get("artifacts")
        if not isinstance(entries, list):
            failures.append(f"manifest artifacts must be a list in {hid}")
            continue

        expected_records = source_by_history[hid]
        if manifest.get("source_version_count") != len(expected_records):
            failures.append(
                f"source_version_count mismatch in {hid}: "
                f"{manifest.get('source_version_count')} != {len(expected_records)}"
            )

        expected_sources = {
            (rec.system, rec.record, rec.version): rec.source_sha256 for rec in expected_records
        }
        covered_sources: set[tuple[str, str, int]] = set()
        seen_rel_paths: set[str] = set()

        for idx, entry in enumerate(entries):
            missing_fields = [f for f in REQUIRED_ARTIFACT_FIELDS if f not in entry]
            if missing_fields:
                failures.append(f"{hid} artifact[{idx}] missing required fields: {missing_fields}")
                continue
            aid = str(entry["artifact_id"])
            if aid in seen_global_artifact_ids:
                failures.append(f"cross-history or duplicate artifact_id: {aid}")
            seen_global_artifact_ids.add(aid)

            rel_path = str(entry["path"])
            if rel_path in seen_rel_paths:
                failures.append(f"duplicate path in {hid}: {rel_path}")
            seen_rel_paths.add(rel_path)
            if rel_path.startswith("/") or ".." in Path(rel_path).parts:
                failures.append(f"unsafe relative path in {hid}: {rel_path}")
                continue

            sys_name = str(entry.get("system", ""))
            rec_name = str(entry.get("record", ""))
            ver = int(entry.get("version", 0))
            src_key = (sys_name, rec_name, ver)
            if src_key not in expected_sources:
                failures.append(
                    f"{hid} artifact {aid} references unknown or cross-history source {src_key}"
                )
            else:
                if entry["source_sha256"] != expected_sources[src_key]:
                    failures.append(f"{hid} artifact {aid} source_sha256 mismatch")
                covered_sources.add(src_key)

            artifact_path = hist_dir / rel_path
            if not artifact_path.is_file():
                failures.append(f"missing artifact on disk: {hid}/{rel_path}")
                continue

            raw_bytes = artifact_path.read_bytes()
            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
            if actual_sha != entry["sha256"]:
                failures.append(f"sha256 mismatch for {hid}/{rel_path}")
            if "bytes" in entry and int(entry["bytes"]) != len(raw_bytes):
                failures.append(f"byte length mismatch for {hid}/{rel_path}")

            failures.extend(_verify_format_structure(artifact_path, f"{hid}/{rel_path}"))
            failures.extend(_scan_artifact_safety(artifact_path, f"{hid}/{rel_path}"))

        missing_sources = set(expected_sources) - covered_sources
        if missing_sources:
            sample = sorted(missing_sources)[:5]
            failures.append(
                f"{hid} missing {len(missing_sources)} source record versions (sample: {sample})"
            )

        failures.extend(_verify_supersedes_acyclic(entries, hid))
        history_summaries[hid] = {
            "artifact_count": len(entries),
            "source_version_count": len(expected_records),
            "covered_source_versions": len(covered_sources),
        }

    if check_determinism:
        failures.extend(_check_slice_determinism(source_root, histories[0], skip_source_verify))

    return {
        "ok": len(failures) == 0,
        "failure_count": len(failures),
        "failures": failures,
        "histories": history_summaries,
    }


def _check_slice_determinism(
    source_root: Path,
    history_id: str,
    skip_source_verify: bool,
) -> list[str]:
    from tools.evidence_universe.compiler import compile_universe

    _, records = load_source_records(
        source_root,
        history=history_id,
        verify_source=not skip_source_verify,
        load_payloads=False,
    )
    # Deterministic representative slice: 1st record from 12 distinct systems/media types
    selected_keys: set[tuple[str, str, int]] = set()
    seen_systems: set[str] = set()
    for rec in records:
        if rec.media_type != "application/json" or rec.system not in seen_systems:
            seen_systems.add(rec.system)
            selected_keys.add((rec.system, rec.record, rec.version))
        if len(selected_keys) >= 12:
            break

    with tempfile.TemporaryDirectory(prefix="sh_det_check_") as tmp_root_str:
        tmp_root = Path(tmp_root_str)
        out1 = tmp_root / "w1"
        out4 = tmp_root / "w4"
        compile_universe(
            source_root=source_root,
            output_root=out1,
            history=history_id,
            workers=1,
            skip_source_verify=True,
            record_filter=lambda r: (r.system, r.record, r.version) in selected_keys,
        )
        compile_universe(
            source_root=source_root,
            output_root=out4,
            history=history_id,
            workers=4,
            skip_source_verify=True,
            record_filter=lambda r: (r.system, r.record, r.version) in selected_keys,
        )
        m1 = (out1 / history_id / "manifest.json").read_bytes()
        m4 = (out4 / history_id / "manifest.json").read_bytes()
        if hashlib.sha256(m1).hexdigest() != hashlib.sha256(m4).hexdigest():
            return [
                "determinism check failed: manifest.json differs between workers=1 and workers=4"
            ]
    return []
