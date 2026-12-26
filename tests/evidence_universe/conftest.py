"""Shared fixtures and black-box helpers for evidence_universe tests."""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_ROOT = REPO_ROOT / "docs" / "audit-suite" / "company-records"
CATALOG_PATH = REPO_ROOT / "docs" / "controls" / "COMMON_CONTROL_CATALOG_v0.1.md"
BRAND_ROOT = REPO_ROOT / "assets" / "brand"

REQUIRED_MANIFEST_FIELDS = (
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

SH_CONTROL_RE = re.compile(r"\bSH-[A-Z]{2,5}-\d{3}\b")


@pytest.fixture(scope="session")
def source_manifest() -> dict[str, Any]:
    """Load the locked source delivery manifest read-only."""
    return json.loads((SOURCE_ROOT / "manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def provenance_index() -> dict[tuple[str, str, str, int], dict[str, Any]]:
    """Index provenance rows by (history_id, system, record, version)."""
    index: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    for history_id in ("history-01", "history-02"):
        prov_path = SOURCE_ROOT / history_id / "provenance.jsonl"
        for line in prov_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            key = (history_id, row["system"], row["record"], int(row["version"]))
            index[key] = row
    return index


@pytest.fixture(scope="session")
def catalog_controls() -> list[str]:
    """Return sorted list of all 166 SH-* controls from COMMON_CONTROL_CATALOG_v0.1.md."""
    text = CATALOG_PATH.read_text(encoding="utf-8")
    return sorted(set(SH_CONTROL_RE.findall(text)))


def load_payload(entry: dict[str, Any]) -> dict[str, Any] | str | bytes:
    """Read a source payload from SOURCE_ROOT without mutating anything."""
    path = SOURCE_ROOT / entry["path"]
    media_type = entry["media_type"]
    if media_type == "application/json":
        return json.loads(path.read_text(encoding="utf-8"))
    if media_type.startswith("text/"):
        return path.read_text(encoding="utf-8")
    return path.read_bytes()


def resolve_extension_id(
    manifest: dict[str, Any],
    provenance_row: dict[str, Any],
    history_id: str,
    system: str,
) -> str:
    """Resolve extension_id from authored_extensions or BASE-SNAPSHOT."""
    imported_at = provenance_row.get("imported_at", "")
    key = f"{history_id}/{system}"
    for ext in manifest["snapshot"]["authored_extensions"]:
        if ext.get("imported_at") == imported_at and key in ext.get("systems", []):
            return str(ext.get("id") or ext["extension_id"])
    return "BASE-SNAPSHOT"


def build_source_record(
    entry: dict[str, Any],
    manifest: dict[str, Any],
    provenance_index: dict[tuple[str, str, str, int], dict[str, Any]],
) -> Any:
    """Construct a SourceRecord from a manifest entry and provenance row."""
    from tools.evidence_universe.models import SourceRecord

    history_id = entry["history_id"]
    key = (history_id, entry["system"], entry["record"], int(entry["version"]))
    prov = provenance_index.get(key, {})
    branch = "HARBOR-OPERATIONS-A" if history_id == "history-01" else "HARBOR-OPERATIONS-B"
    ext_id = resolve_extension_id(manifest, prov, history_id, entry["system"])
    return SourceRecord(
        history_id=history_id,
        branch=entry.get("branch", branch),
        company=entry.get("company", "SABLE-HARBOR-REFERENCE"),
        system=entry["system"],
        record=entry["record"],
        version=int(entry["version"]),
        extension_id=ext_id,
        event_at=entry["event_at"],
        available_at=entry["available_at"],
        imported_at=prov.get("imported_at", entry["available_at"]),
        origin=prov.get("origin", ""),
        media_type=entry["media_type"],
        source_path=entry["path"],
        source_sha256=entry["source_sha256"],
        delivered_sha256=entry.get("delivered_sha256", entry["source_sha256"]),
        relationship=entry.get("relationship", "original"),
        system_owner=prov.get("system_owner", ""),
        provenance=prov,
        payload=load_payload(entry),
    )


def find_entry(
    manifest: dict[str, Any],
    *,
    history_id: str | None = None,
    system: str | None = None,
    system_prefix: str | None = None,
    record: str | None = None,
    version: int | None = None,
    media_type: str | None = None,
) -> dict[str, Any]:
    """Return the first matching record entry from manifest['records']."""
    for entry in manifest["records"]:
        if history_id is not None and entry["history_id"] != history_id:
            continue
        if system is not None and entry["system"] != system:
            continue
        if system_prefix is not None and not entry["system"].startswith(system_prefix):
            continue
        if record is not None and entry["record"] != record:
            continue
        if version is not None and int(entry["version"]) != version:
            continue
        if media_type is not None and entry["media_type"] != media_type:
            continue
        return entry
    raise LookupError(
        f"No entry matching history={history_id} system={system or system_prefix} "
        f"record={record} version={version} media_type={media_type}"
    )


def run_cli(
    *args: str,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Invoke `python -m tools.evidence_universe` from REPO_ROOT."""
    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-m", "tools.evidence_universe", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def call_intake_loader(
    source_root: Path = SOURCE_ROOT, *, verify_source: bool = False
) -> list[Any]:
    """Invoke tools.evidence_universe.intake loader across candidate public names."""
    mod = importlib.import_module("tools.evidence_universe.intake")
    for name in ("load_source_records", "load_records", "iter_source_records"):
        fn = getattr(mod, name, None)
        if callable(fn):
            try:
                result = fn(source_root, verify_source=verify_source)
            except TypeError:
                try:
                    result = fn(source_root, verify=verify_source)
                except TypeError:
                    result = fn(source_root)
            if (
                isinstance(result, tuple)
                and len(result) == 2
                and isinstance(result[0], str)
            ):
                _manifest_sha, records = result
                return list(records)
            return list(result)
    raise AssertionError("tools.evidence_universe.intake exposes no recognized loader function")


_CACHED_CONTROL_CATALOG: Any = None


def _get_cached_catalog() -> Any:
    global _CACHED_CONTROL_CATALOG
    if _CACHED_CONTROL_CATALOG is None:
        controls_mod = importlib.import_module("tools.evidence_universe.controls")
        _CACHED_CONTROL_CATALOG = controls_mod.load_control_catalog()
    return _CACHED_CONTROL_CATALOG


def call_route_record(record: Any, supersedes: str | None = None) -> list[Any]:
    """Invoke tools.evidence_universe.routing and normalize return value to a list of RenderPlan."""
    routing_mod = importlib.import_module("tools.evidence_universe.routing")
    route_fn = getattr(routing_mod, "route_record", None)
    if callable(route_fn):
        canon_mod = importlib.import_module("tools.evidence_universe.canon")
        brands_mod = importlib.import_module("tools.evidence_universe.brands")
        controls_mod = importlib.import_module("tools.evidence_universe.controls")

        canon = canon_mod.classify_canon_state(record)
        brand = brands_mod.resolve_brand(record)
        control = controls_mod.map_record_controls(record, _get_cached_catalog())

        supersedes_by_key: dict[tuple[str, str, str, int, Any], str | None] | None = None
        if supersedes is not None:
            supersedes_by_key = {
                (record.history_id, record.system, record.record, record.version, fmt): supersedes
                for fmt in ("pdf", "xlsx", "png", "eml", "log")
            }

        res = route_fn(
            record,
            canon,
            brand,
            control,
            supersedes_by_key=supersedes_by_key,
        )
        if isinstance(res, list | tuple):
            return list(res)
        return [res]

    for name in ("plan_renders", "build_render_plans", "resolve_render_plans"):
        fn = getattr(routing_mod, name, None)
        if callable(fn):
            try:
                res = fn(record, supersedes=supersedes)
            except TypeError:
                res = fn(record)
            if isinstance(res, list | tuple):
                return list(res)
            return [res]
    raise AssertionError("tools.evidence_universe.routing exposes no recognized router function")


def call_resolve_brand(record: Any) -> Any:
    """Invoke tools.evidence_universe.brands to resolve a BrandSpec for a SourceRecord."""
    mod = importlib.import_module("tools.evidence_universe.brands")
    for name in ("resolve_brand", "select_brand", "brand_for_record", "get_brand_for_record"):
        fn = getattr(mod, name, None)
        if callable(fn):
            return fn(record)
    raise AssertionError("tools.evidence_universe.brands exposes no recognized resolver function")


def call_all_brands() -> dict[str, Any] | list[Any]:
    """Return registered BrandSpec collection from tools.evidence_universe.brands."""
    mod = importlib.import_module("tools.evidence_universe.brands")
    for name in ("BRAND_SPECS", "BRANDS", "BRAND_REGISTRY", "list_brands", "all_brands"):
        obj = getattr(mod, name, None)
        if obj is not None:
            return obj() if callable(obj) else obj
    raise AssertionError("tools.evidence_universe.brands exposes no recognized brand registry")


def build_mini_source_root(
    dest: Path,
    manifest: dict[str, Any],
    entries: list[dict[str, Any]],
) -> Path:
    """Materialize a valid company-record-delivery-v1 subset for fast CLI tests."""
    dest.mkdir(parents=True, exist_ok=True)
    prov_lines: dict[str, list[str]] = {}
    present_histories = sorted({e["history_id"] for e in entries})
    for history_id in present_histories:
        prov_lines[history_id] = []
        prov_src = SOURCE_ROOT / history_id / "provenance.jsonl"
        wanted = {
            (e["system"], e["record"], int(e["version"]))
            for e in entries
            if e["history_id"] == history_id
        }
        for line in prov_src.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if (row["system"], row["record"], int(row["version"])) in wanted:
                prov_lines[history_id].append(line)

    for entry in entries:
        src = SOURCE_ROOT / entry["path"]
        dst = dest / entry["path"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())

    provenance_files = []
    for history_id in present_histories:
        lines = prov_lines[history_id]
        prov_rel = f"{history_id}/provenance.jsonl"
        prov_dst = dest / prov_rel
        prov_dst.parent.mkdir(parents=True, exist_ok=True)
        prov_bytes = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
        prov_dst.write_bytes(prov_bytes)
        provenance_files.append(
            {
                "history_id": history_id,
                "path": prov_rel,
                "bytes": len(prov_bytes),
                "sha256": hashlib.sha256(prov_bytes).hexdigest(),
                "version_count": len(lines),
            }
        )

    present_system_keys = {(e["company"], e["branch"], e["system"]) for e in entries}
    systems = [
        s
        for s in manifest["systems"]
        if (s["company"], s["branch"], s["system"]) in present_system_keys
    ]
    histories = []
    for h in manifest["histories"]:
        if h["id"] in present_histories:
            h_copy = dict(h)
            h_copy["version_count"] = sum(1 for e in entries if e["history_id"] == h["id"])
            histories.append(h_copy)

    snapshot = dict(manifest["snapshot"])
    snapshot["authored_extensions"] = []
    snapshot["source_version_count"] = len(entries)
    snapshot["source_system_count"] = len(systems)
    snapshot["base_source_version_count"] = len(entries)
    snapshot["base_source_system_count"] = len(systems)

    mini_manifest = {
        "schema": manifest["schema"],
        "histories": histories,
        "provenance_files": provenance_files,
        "snapshot": snapshot,
        "systems": systems,
        "records": entries,
    }
    (dest / "manifest.json").write_text(
        json.dumps(mini_manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return dest
