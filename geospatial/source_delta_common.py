"""Shared deterministic git-delta inventory builder and gzip writer."""

from __future__ import annotations

import gzip
import io
import json
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from tools.evidence.inventory import fingerprints, tree


def build_delta_rows(
    root: Path,
    from_rev: str,
    through_rev: str,
    classify: Callable[[str], tuple[str, str]],
    *,
    validate_paths: Callable[[list[str]], None] | None = None,
) -> tuple[list[dict], Counter]:
    """Build sorted changed-path delta rows and review-level counts between Git revisions."""
    before, after = tree(root, from_rev), tree(root, through_rev)
    paths = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    if validate_paths is not None:
        validate_paths(paths)
    oids = sorted({oid for path in paths for oid in (before.get(path), after.get(path)) if oid})
    hashes: dict[str, tuple[int, str]] = {}
    for index in range(0, len(oids), 64):
        hashes.update(fingerprints(root, oids[index : index + 64]))
    rows: list[dict] = []
    for path in paths:
        level, finding = classify(path)
        old, new = before.get(path), after.get(path)
        rows.append(
            {
                "source_path": path,
                "change": "ADDED" if old is None else "REMOVED" if new is None else "MODIFIED",
                "from_blob": old,
                "through_blob": new,
                "from_sha256": hashes[old][1] if old else None,
                "through_sha256": hashes[new][1] if new else None,
                "review_level": level,
                "geographic_finding": finding,
            }
        )
    return rows, Counter(row["review_level"] for row in rows)


def write_delta_artifacts(output_dir: Path, result: dict) -> dict:
    """Write reproducible SOURCE_DELTA.json.gz (OS byte 255) and SUMMARY.json."""
    raw = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    # gzip.compress(..., mtime=0) writes a platform-dependent OS header byte on
    # some Python versions. GzipFile fixes that byte at 255 for exact releases.
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, filename="", mode="wb", mtime=0) as stream:
        stream.write(raw)
    (output_dir / "SOURCE_DELTA.json.gz").write_bytes(buffer.getvalue())
    (output_dir / "SUMMARY.json").write_text(
        json.dumps(result["summary"], indent=2, sort_keys=True) + "\n"
    )
    return result
