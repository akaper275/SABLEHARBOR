#!/usr/bin/env python3
import hashlib
import re
import subprocess
import sys
from pathlib import Path

from sable_harbor.exports.safety import scan_generated_artifacts

FORBIDDEN = ("ghp_", "github_pat_", "sk-proj-", "BEGIN PRIVATE KEY")
MAX_BYTES = 10 * 1024 * 1024
ALLOWED_LARGE_PUBLIC_ARTIFACTS = {
    # Audit workspace integration: exact 5,608-version projection recipe.
    # Reviewed identities, hashes, source references and declared transformations;
    # it contains no credentials, original record bodies or instructor Key payload.
    # Private source databases and actual assessment snapshots remain outside Git.
    Path("enterprise/audit_suite/company_operational_library_projection_registry_v3.json"): (
        16164813,
        "6fa8e6ba1e428762e1554a5e2779402889dbe48983b3362412536f7744995d66",
    ),
    # Tracked convenience catalog retained per GENERATED_RECORDS_LIFECYCLE.md (Issue #37).
    # Exact-byte pin refreshed with catalog rebuilds; full history lives in git log.
    Path("docs/internal/institutional_catalog.sqlite3"): (
        16828416,
        "414cbe709358c4e621b93767a4d64775f617ce59ca19e08d4c2aec4e77b8e29e",
    ),
    # November 6 company-record edition: the delivery manifest grows past 10 MiB
    # with declared authored extensions (16,455 versions across twenty-three). The delivery
    # verifier checks every member against it. Exact bytes only.
    Path("docs/audit-suite/company-records/manifest.json"): (
        16611819,
        "64a9d4dbd50a1f449d8967646a191ec618d40473774304c25df5e70384770152",
    ),
    # September 13 locally reviewed organization-chart successor; owner visual
    # acceptance remains separate. Preserve the previous version in history.
    Path("docs/organization/assets/current/Sable-Harbor-Organization-Charts.pdf"): (
        12419501,
        "7cf4607406ed56bd7cafdbcaecd136ba53ba7df21706f2fa7080056f908fcdf9",
    ),
    Path("docs/organization/history/v1.1.0/Sable-Harbor-Organization-Charts.pdf"): (
        12412796,
        "352dfa4f1247f6089d340b19940f75758a666dce14f239fb38b1c2a300aaa38b",
    ),
    # Exact preserved bytes of the previously reviewed owner-approved chart book.
    Path("docs/organization/history/v1.0.0/Sable-Harbor-Organization-Charts.pdf"): (
        12421998,
        "c1589fbd0c0bfcb2a823cc4e582b580510f3d1408a933ddb09188aa217f62665",
    ),
    # PR164 delegated site decisions and final public geographic source review.
    # All 60 original spatial tables preserve their rows; three screened footprints form one new layer.
    Path("geospatial/master/sable_harbor_master_v0.1.gpkg"): (
        40099840,
        "2749c22b257be1519713b3e6d4011ad1f9b6a2483c509f152ae505b00739f688",
    ),
    # Byte-identical preservation copy of the already approved public database below.
    Path(
        "geospatial/sources/canon_snapshot/blackridge/data/public/databases/blackridge_m00_v0.1.0.sqlite3"
    ): (
        20 * 1024 * 1024,
        "2e6622d0e710f784c49cd6b773514820dbe247c4ec50a18f4c9cbbcf784587d5",
    ),
    Path("blackridge/data/public/databases/blackridge_m00_v0.1.0.sqlite3"): (
        20 * 1024 * 1024,
        "2e6622d0e710f784c49cd6b773514820dbe247c4ec50a18f4c9cbbcf784587d5",
    ),
}


# Local workstation paths (``/home/<name>/``, ``/media/<name>/``,
# ``/run/media/<name>/``, ``/Users/<name>/``, ``C:\\Users\\``) must not leak
# into public files. Neutral placeholders such as ``<local-checkout>/`` are
# preferred; the generic account names below are accepted as placeholders.
LOCAL_PATH_PATTERN = re.compile(
    r"(?<![\w.\-])(?:/run)?/media/(?P<media>\w[\w.\-]*)/"
    r"|(?<![\w.\-])/(?:home|Users)/(?P<home>\w[\w.\-]*)/"
    r"|[A-Za-z]:\\{1,2}Users\\{1,2}"
)
LOCAL_PATH_PLACEHOLDER_NAMES = frozenset(
    {
        "operator",  # documentation placeholder
        "runner",  # GitHub Actions hosted runner home
        "user",
        "username",
        "example",
        "private",  # synthetic leak fixture in tests/integration/test_release_package.py
    }
)
LOCAL_PATH_ALLOWLIST = frozenset(
    {
        # Hash-pinned preserved evidence. Each file's exact SHA-256 is recorded
        # in another manifest, receipt, register or the institutional catalog,
        # so editing it would break those integrity chains. Do not add new
        # entries for editable files; scrub the path instead.
        "docs/audit/ISSUE_CLOSEOUT_2026-09-12.md",
        "docs/internal/company-closeout/evidence/dependency-remediation-2026-09-22/pytest.txt",
        "docs/internal/company-closeout/evidence/integration-f5e919e7/company-reperformance-f5e919e7.json",
        "docs/internal/company-closeout/evidence/integration-f5e919e7/pytest-f5e919e7.txt",
        "docs/internal/company-closeout/evidence/portal-edition-f5e919e7/RECEIPT.json",
        "docs/internal/company-closeout/evidence/portal-edition-f5e919e7/SELECTED_REVIEW_PLAN.json",
        "docs/internal/company-closeout/evidence/portal-edition-f5e919e7/SELECTED_REVIEW_RECEIPT.json",
        "docs/internal/company-closeout/evidence/portal-neutral-2026-09-22/pytest.log",
        "docs/internal/company-closeout/evidence/portal-neutral-2026-09-22/receipt.json",
        "docs/internal/company-closeout/evidence/portal-selected-fixture-2026-09-22/RECEIPT.json",
        "docs/internal/company-closeout/evidence/portal-selected-fixture-2026-09-22/initial-incomplete-snapshot.log",
        "docs/internal/company-closeout/validation/pytest-working-693b20ec.txt",
        "docs/internal/development/audit-suite/COMPANY_OPERATIONAL_PROJECTION_2026-10-01.md",
        "docs/internal/institutional_catalog.sqlite3",
        "docs/legal/gap-instruments/case-briefs/qa/cold-start/evidence-proposal/PROPOSAL.original.txt",
        "docs/legal/gap-instruments/case-briefs/qa/cold-start/history-before-context-refresh/evidence-proposal/PROPOSAL.original.txt",
        "docs/legal/gap-instruments/case-briefs/qa/cold-start/history-before-context-refresh/manifest.json",
        "docs/legal/gap-instruments/case-briefs/qa/cold-start/history-before-context-refresh/manifest.original.json",
        "docs/legal/gap-instruments/case-briefs/qa/cold-start/manifest.json",
        "docs/legal/gap-instruments/case-briefs/qa/cold-start/manifest.original.json",
        "docs/legal/gap-instruments/qa/REVIEW_FACILITIES.txt",
        "docs/legal/gap-instruments/review-support/qa/v4.2/full-pytest.log",
        "docs/legal/gap-instruments/review-support/qa/v4.3/full-pytest.log",
        "docs/legal/gap-instruments/review-support/qa/v4.3/integrated-pre-fix-tests.log",
        "docs/legal/gap-instruments/review-support/qa/v4/full-pytest.log",
        "enterprise/audit_suite/COMPANY_SUPPLEMENTAL_OPERATIONS_2027_2026-10-01.md",
        "enterprise/audit_suite/FICTIONAL_2027_ASSURANCE_OPERATIONS.md",
        "enterprise/audit_suite/FICTIONAL_2027_DAT002_PRIVACY_OPERATIONS.md",
        "enterprise/audit_suite/FICTIONAL_2027_PARTIAL_PORTFOLIO_V2.md",
        "enterprise/audit_suite/FICTIONAL_2027_SOURCE_PORTFOLIO_DIAGNOSTIC.md",
        "enterprise/audit_suite/FRESH_SEC003_EXECUTION_2026-10-01.md",
        "enterprise/audit_suite/LEG001_TRIGGER_SCREENING_2027_IMPLEMENTATION.md",
        "geospatial/facilities/qa/repo-validation/build-results.json",
        "geospatial/facilities/qa/repo-validation/extra-results.json",
        "geospatial/facilities/qa/repo-validation/final-gate-results.json",
        "geospatial/facilities/qa/repo-validation/finance-build-results.json",
        "geospatial/facilities/qa/repo-validation/geo-build-results.json",
        "geospatial/facilities/qa/repo-validation/industrial-validation.log",
        "geospatial/facilities/qa/repo-validation/r02-current-main/clean-test-results.json",
        "geospatial/facilities/qa/repo-validation/r02-current-main/current-validator-results.json",
        "geospatial/facilities/qa/repo-validation/r02-current-main/domain-test-results.json",
        "geospatial/facilities/qa/repo-validation/r02-current-main/root-tests.log",
        "geospatial/facilities/qa/repo-validation/r02/results.json",
        "geospatial/facilities/qa/repo-validation/results.json",
        "geospatial/facilities/qa/repo-validation/root-pytest.log",
        "geospatial/facilities/qa/spatial-integration/PARENT_HTML_QA.json",
        "geospatial/facilities/qa/spatial-integration/REVIEW.json",
        "geospatial/facilities/qa/spatial-integration/baseline-logs/root-pytest.log",
        "geospatial/facilities/qa/workbench/VALIDATION.json",
        "geospatial/facilities/qa/workbench/root-tests.log",
        "geospatial/facilities/visitor/v06/SOURCE.json",
        "geospatial/facilities/visitor/v07/SOURCE.json",
        "geospatial/facilities/visitor/v08/SOURCE.json",
        "geospatial/history/v1.5.0-previews-2026-10-03/provenance/C18-MANIFEST.json",
        "geospatial/history/v1.5.0-previews-2026-10-03/provenance/C19-MANIFEST.json",
        # SHA-256 recorded in company_supplemental_operations_2027.py, which the
        # operational library projection registries pin in turn.
        "enterprise/audit_suite/company_supplemental_operations_2027_spec_v1.json",
    }
)


def local_path_leak(text: str) -> str | None:
    for match in LOCAL_PATH_PATTERN.finditer(text):
        name = match.group("media") or match.group("home")
        if name is None:
            return match.group(0)
        if name.lower() in LOCAL_PATH_PLACEHOLDER_NAMES:
            continue
        return match.group(0)
    return None


def review_files() -> list[Path]:
    output = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        check=True,
        capture_output=True,
    ).stdout.decode()
    return [Path(name) for name in output.split("\0") if name]


def main() -> None:
    failures: list[str] = []
    for path in review_files():
        if path in {
            Path("scripts/check_public_safety.py"),
            Path("src/sable_harbor/exports/safety.py"),
        }:
            continue
        if not path.is_file():
            # A pre-commit scan may see paths deleted from the working tree
            # before the index is updated; only materialized content is scannable.
            continue
        if "var/private" in path.as_posix():
            failures.append(f"private benchmark path tracked: {path}")
        if path.stat().st_size > MAX_BYTES:
            allowance = ALLOWED_LARGE_PUBLIC_ARTIFACTS.get(path)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if allowance is None or path.stat().st_size > allowance[0] or digest != allowance[1]:
                failures.append(f"unapproved large file exceeds 10 MiB: {path}")
        if path.suffix.lower() in {".png", ".pdf", ".pptx", ".zip", ".xlsx"}:
            continue
        payload = path.read_bytes()
        text = payload.decode(errors="ignore")
        for marker in FORBIDDEN:
            if marker in text:
                failures.append(f"possible credential marker {marker!r}: {path}")
        if b"\0" in payload[:8192] or path.as_posix() in LOCAL_PATH_ALLOWLIST:
            continue
        leak = local_path_leak(text)
        if leak is not None:
            failures.append(f"local workstation path {leak!r}: {path}")
    if failures:
        raise SystemExit("\n".join(failures))
    for argument in sys.argv[1:]:
        failures.extend(scan_generated_artifacts(Path(argument)))
    if failures:
        raise SystemExit("\n".join(failures))
    print(
        "PASS: no tracked/untracked reviewable private benchmark paths, credential markers, "
        "local workstation paths, or unapproved >10 MiB files"
    )


if __name__ == "__main__":
    main()
