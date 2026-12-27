# Sable Harbor Evidence Universe Compiler

Deterministic, read-only compilation and NAILEX evidence-summoning toolkit for `docs/audit-suite/company-records/` across all 166 `SH-*` common controls (`docs/controls/COMMON_CONTROL_CATALOG_v0.1.md`).

## Installation

Install the optional `evidence-universe` dependencies declared in `pyproject.toml` (`openpyxl`, `pillow`, `pypdfium2`, `reportlab`):

```bash
uv sync --extra dev --extra evidence-universe
```

## CLI Usage

Run from the repository root:

```bash
# 1. Compile one or both histories under var/evidence-universe/<history-id>/
.venv/bin/python -m tools.evidence_universe compile \
  --history all \
  --source-root docs/audit-suite/company-records \
  --output-root var/evidence-universe \
  --workers 4

# 2. Verify manifests, SHA-256 digests, data-tab XLSX formulas, PNG dimensions, safety, and determinism
.venv/bin/python -m tools.evidence_universe verify \
  --output-root var/evidence-universe \
  --source-root docs/audit-suite/company-records \
  --history all \
  --check-determinism

# 3. Summon a NAILEX evidence package for a single SH-* control and quarter
.venv/bin/python -m tools.evidence_universe summon \
  --control SH-AST-001 \
  --history history-01 \
  --period 2027-Q1 \
  --out var/evidence-universe/summon/history-01/SH-AST-001-Q1

# 4. Summon all 166 SH-* controls from a pre-compiled archive (no recompilation)
.venv/bin/python -m tools.evidence_universe summon \
  --control ALL \
  --history history-01 \
  --period FY2027 \
  --compiled-root var/evidence-universe \
  --no-compile \
  --out var/evidence-universe/summon/history-01/ALL
```

### Exit Codes

- `compile`: `0` on success; `2` on invalid arguments (e.g. `--workers < 1`).
- `summon`: `0` on success; `2` on invalid `--control`, `--history`, or `--period` (`SummonInputError`); `3` on missing/stale compiled archive with `--no-compile` or missing source manifest (`SummonArchiveError`).
- `verify`: `0` when all integrity, format, brand-asset, and safety checks pass; `1` on any failure; `2` on invalid CLI arguments.

All subcommands accept `--json` and `--skip-source-verify`.

## Canon Precedence (Zero Fabrication)

`classify_canon_state` (`canon.py`) classifies every source record in strict precedence order before routing or rendering:

1. **`DEFICIENCY_UNESTABLISHED`**: Unestablished/missing controls (`bcm.business_impact`, `sec003vuln.*`, unverified colocation `provider-history.*`, or `NOT_ESTABLISHED` / `NOT_ASSERTED` outside benign metadata keys). Routed only to `pdf_pbc_deficiency_letter`.
2. **`DESIGN_ONLY`**: Non-deployed architectural references (`sec001component.*`, `baseline-logging.*` design references, `baseline-lifecycle.*` vendor-direction fixtures). Routed to `pdf_design_procurement_spec` or `png_vendor_design_mockup`.
3. **`PROCUREMENT_PENDING`**: Selected providers without executed contracts (`contract_executed=false`, unexecuted colocation onboarding). Routed to `pdf_design_procurement_spec`.
4. **`PROVISIONAL_LOCAL`**: Local exercise/provisional records (`epistemic_state="PROVISIONAL"`, `SH_FICTIONAL_2027_SELECTED_*` with `real_world_operation=false`). Rendered with explicit `PROVISIONAL` banners/watermarks.
5. **`OPERATING_RECORDED`**: Normal operating records and `history-02` operational/accounting exceptions (`CONFLICT`, `RECORDED_WITH_OPEN_ITEMS`, non-zero variances, SoD findings). Exceptions are preserved verbatim and flagged via `has_exceptions=true`.

When `summon` finds no operating evidence for a control in the requested history/period, it emits a `pdf_design_procurement_spec` (for the 7 `DESIGN_ONLY` vendor/colo controls) or a `pdf_pbc_deficiency_letter`, never synthetic logs or screenshots.

## Brand Assets & Physical Templates

`brands.py` maps records across **11 Sable Harbor & subsidiary palettes** (`sable-harbor`, `pale-sun`, `red-wash-pale-sun`, `american-resource-utility`, `blood-sweat-and-tears-railway`, `atlas-meridian`, `foundry-field`, `project-cradle`, `willow`, `advisory`, `j2`) plus **3 counterparty logos** (`northstar-minerals`, `demotte-reclamation-services`, `kelly-gang-mining`), verified during `verify` via `verify_brand_assets()`. `pbc-history.*` external audit artifacts resolve strictly by entity/content and never default to `j2`.

Physical security, visitor, cage-zoning, work-ticket, and scale-ticket PNG records composite onto studio flat-lay templates under `tools/evidence_universe/assets/templates/`; web consoles render platform-specific 2400×1500 UI layouts without leaking raw `payload.*`/`detail.*` schema keys.

## History Isolation & Determinism

- **`history-01` (`HARBOR-OPERATIONS-A`) vs `history-02` (`HARBOR-OPERATIONS-B`)**: Compiled into separate trees (`<output-root>/history-01/` and `<output-root>/history-02/`) with distinct `nailex-evidence-universe-v1` manifests, `history_id::`-prefixed `artifact_id`s, and zero cross-history `supersedes` links.
- **Bit-for-bit determinism**: Tasks sort by `(system, record, version, fmt, artifact_id)`, write atomically via PID-unique temp files, and verify identically across `workers=1` vs `workers>1` and varying `PYTHONHASHSEED`.
- **Public safety**: Enforced via `manifest.py` and `scripts/check_public_safety.py` (`.invalid` addresses only, no local workstation paths, no excluded vendor strings).
