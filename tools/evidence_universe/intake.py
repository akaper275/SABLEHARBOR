"""Read-only source intake over ``docs/audit-suite/company-records/``."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from tools.audit_suite import company_record_delivery
from tools.evidence_universe.models import SourceRecord

DEFAULT_SOURCE_ROOT = Path("docs/audit-suite/company-records")


def verify_source_delivery(source_root: Path = DEFAULT_SOURCE_ROOT) -> dict[str, Any]:
    """Verify locked source delivery integrity without mutating any source files."""
    return company_record_delivery.verify(source_root)


def _decode_payload(path: Path, media_type: str) -> dict[str, Any] | list[Any] | str | bytes:
    raw = path.read_bytes()
    if media_type == "application/json":
        return json.loads(raw.decode("utf-8"))
    if media_type == "text/plain; charset=utf-8":
        return raw.decode("utf-8")
    return raw


def _build_extension_index(manifest: dict[str, Any]) -> dict[tuple[str, str], str]:
    index: dict[tuple[str, str], str] = {}
    for ext in manifest.get("snapshot", {}).get("authored_extensions", []):
        ext_id = str(ext["id"])
        imported_at = str(ext["imported_at"])
        for system_path in ext.get("systems", []):
            index[(imported_at, str(system_path))] = ext_id
    return index


def _load_provenance_index(
    source_root: Path,
    manifest: dict[str, Any],
    allowed_histories: set[str],
) -> dict[tuple[str, str, str, str, int], dict[str, Any]]:
    index: dict[tuple[str, str, str, str, int], dict[str, Any]] = {}
    for item in manifest.get("provenance_files", []):
        history_id = str(item["history_id"])
        if history_id not in allowed_histories:
            continue
        prov_path = source_root / str(item["path"])
        with prov_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                entry = json.loads(line)
                key = (
                    str(entry["company"]),
                    str(entry["branch"]),
                    str(entry["system"]),
                    str(entry["record"]),
                    int(entry["version"]),
                )
                index[key] = entry
    return index


def load_source_records(
    source_root: Path = DEFAULT_SOURCE_ROOT,
    *,
    history: str = "all",
    verify_source: bool = True,
    load_payloads: bool = True,
) -> tuple[str, list[SourceRecord]]:
    """Load source record versions read-only from ``docs/audit-suite/company-records/``."""
    source_root = Path(source_root)
    if verify_source:
        verify_source_delivery(source_root)

    manifest_bytes = (source_root / "manifest.json").read_bytes()
    manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
    manifest = json.loads(manifest_bytes.decode("utf-8"))

    valid_histories = {str(item["id"]) for item in manifest.get("histories", [])}
    if history == "all":
        allowed_histories = valid_histories
    else:
        if history not in valid_histories:
            raise ValueError(
                f"Unknown history {history!r}; expected one of {sorted(valid_histories)}"
            )
        allowed_histories = {history}

    extension_index = _build_extension_index(manifest)
    system_owners = {
        (str(row["company"]), str(row["branch"]), str(row["system"])): str(row["owner"])
        for row in manifest.get("systems", [])
    }
    provenance_index = _load_provenance_index(source_root, manifest, allowed_histories)

    records: list[SourceRecord] = []
    for row in manifest.get("records", []):
        history_id = str(row["history_id"])
        if history_id not in allowed_histories:
            continue
        company = str(row["company"])
        branch = str(row["branch"])
        system = str(row["system"])
        record_name = str(row["record"])
        version = int(row["version"])
        imported_at = str(row["imported_at"])
        media_type = str(row["media_type"])
        rel_path = str(row["path"])

        ext_id = extension_index.get((imported_at, f"{history_id}/{system}"), "BASE-SNAPSHOT")
        owner = system_owners.get((company, branch, system), "UNSPECIFIED")
        prov_entry = provenance_index.get((company, branch, system, record_name, version), {})
        prov = dict(prov_entry.get("provenance", {}))
        if "command_id" in prov_entry:
            prov.setdefault("command_id", prov_entry["command_id"])
        if "input_digest" in prov_entry:
            prov.setdefault("input_digest", prov_entry["input_digest"])

        payload: dict[str, Any] | list[Any] | str | bytes
        if load_payloads:
            payload = _decode_payload(source_root / rel_path, media_type)
        elif media_type == "application/octet-stream":
            payload = b""
        elif media_type == "text/plain; charset=utf-8":
            payload = ""
        else:
            payload = {}

        records.append(
            SourceRecord(
                history_id=history_id,
                branch=branch,
                company=company,
                system=system,
                record=record_name,
                version=version,
                extension_id=ext_id,
                event_at=str(row["event_at"]),
                available_at=str(row["available_at"]),
                imported_at=imported_at,
                origin=str(row["origin"]),
                media_type=media_type,
                source_path=rel_path,
                source_sha256=str(row["source_sha256"]),
                delivered_sha256=str(row["sha256"]),
                relationship=str(row["relationship"]),
                system_owner=owner,
                provenance=prov,
                payload=payload,
            )
        )

    records.sort(key=lambda r: (r.history_id, r.system, r.record, r.version))
    return manifest_sha256, records
