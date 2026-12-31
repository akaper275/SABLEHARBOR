"""Compliance & license-boundary tests for the standalone Apache-2.0 `sable-harbor-env` package."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PACKAGE_ROOT / "src" / "sable_harbor_env"
REPO_ROOT = PACKAGE_ROOT.parents[1]

# Reserved parent-repo narrative archive prefixes that must NEVER be read by runtime code.
_FORBIDDEN_RUNTIME_ARCHIVE_REFS = (
    "docs/audit-suite/",
    "docs/wiki/",
    "docs/finance/",
    "docs/legal/",
    "docs/advisory/",
    "geospatial/",
    "blackridge/",
)


def test_pyproject_packaging_and_apache_license_metadata():
    pyproject = tomllib.loads((PACKAGE_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["name"] == "sable-harbor-env"
    assert pyproject["project"]["license"] == "Apache-2.0"

    wheel_targets = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
    assert wheel_targets == ["src/sable_harbor_env"]

    license_file = PACKAGE_ROOT / "LICENSE"
    assert license_file.exists()
    assert "Apache License" in license_file.read_text(encoding="utf-8")


def test_runtime_source_has_no_reserved_archive_reads():
    violations: list[str] = []
    for py_file in sorted(SRC_ROOT.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        # Collect docstring nodes to skip pure documentation strings while checking runtime code.
        doc_nodes: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                if (
                    node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)
                ):
                    doc_nodes.add(id(node.body[0].value))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) in doc_nodes:
                    continue
                for forbidden in _FORBIDDEN_RUNTIME_ARCHIVE_REFS:
                    if forbidden in node.value:
                        violations.append(
                            f"{py_file.relative_to(PACKAGE_ROOT)} runtime literal references "
                            f"{forbidden!r}"
                        )
    assert not violations, "Runtime package must not read reserved archive paths: " + "; ".join(
        violations
    )


def test_repo_license_documents_standalone_safe_harbor():
    root_license = REPO_ROOT / "LICENSE.md"
    if not root_license.exists():
        # Allows the test to pass if executed from an extracted sdist outside the monorepo.
        return
    text = root_license.read_text(encoding="utf-8")
    assert "Standalone package safe-harbor (`sable-harbor-env`)" in text
    assert "sable_harbor_env/sociotechnical/" in text
    assert "sable_harbor_env/worldgen/" in text
    assert "Apache-2.0" in text
