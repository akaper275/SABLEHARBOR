"""Public-safety regression tests for tools/evidence_universe and tests/evidence_universe."""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_public_safety_module():
    script_path = REPO_ROOT / "scripts" / "check_public_safety.py"
    spec = importlib.util.spec_from_file_location("check_public_safety", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_evidence_universe_files_pass_public_safety_markers() -> None:
    """All source/test files under evidence_universe must pass check_public_safety markers."""
    safety = _load_public_safety_module()
    scan_roots = (
        REPO_ROOT / "tools" / "evidence_universe",
        REPO_ROOT / "tests" / "evidence_universe",
    )
    failures: list[str] = []
    for root in scan_roots:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() in {".png", ".pdf", ".pptx", ".zip", ".xlsx", ".pyc"}:
                continue
            payload = path.read_bytes()
            text = payload.decode(errors="ignore")
            rel = path.relative_to(REPO_ROOT).as_posix()
            for marker in safety.FORBIDDEN:
                if marker in text:
                    failures.append(f"possible credential marker {marker!r}: {rel}")
            if b"\0" not in payload[:8192]:
                leak = safety.local_path_leak(text)
                if leak is not None:
                    failures.append(f"local workstation path {leak!r}: {rel}")

    assert not failures, "\n".join(failures)
