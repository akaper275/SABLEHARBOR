# Sable Harbor Evidence Universe Compiler

Deterministic, read-only compilation and NAILEX evidence-summoning toolkit for the Sable Harbor corporate record delivery (`docs/audit-suite/company-records/`) across all 166 `SH-*` common controls (`docs/controls/COMMON_CONTROL_CATALOG_v0.1.md`).

## Package Architecture

```text
tools/evidence_universe/
├── __init__.py          # Package metadata
├── __main__.py          # Module entrypoint (`python -m tools.evidence_universe`)
├── cli.py               # Subcommands: `compile`, `summon`, `verify`
├── models.py            # Frozen dataclasses: SourceRecord, CanonClassification, BrandSpec, ControlMapping, RenderPlan, CompiledArtifact
├── intake.py            # Read-only loader & delivery verifier over `docs/audit-suite/company-records/`
├── canon.py             # Strict-precedence canon-state classifier (`classify_canon_state`)
├── brands.py            # 11 subsidiary BrandSpec palettes & `assets/brand/` PNG registry (`resolve_brand`)
├── controls.py          # 166-control SH-CCF catalog loader, coordination roles, & SOC 1 / SOC 2 overlays
├── routing.py           # 3-stage deterministic media/canon/system router (zero catch-all fallbacks)
├── compiler.py          # `ProcessPoolExecutor` parallel compiler with atomic PID-temp writes & acyclic `supersedes`
├── summon.py            # NAILEX evidence package assembler (`SH-XXX-NNN` or `ALL`, `2027-Q1`..`FY2027`)
├── manifest.py          # `nailex-evidence-universe-v1` manifest writer & full archive verifier
└── renderers/
    ├── __init__.py      # Format dispatch (`pdf`, `xlsx`, `png`, `eml`, `log`)
    ├── pdf_renderer.py  # ReportLab PDF engine (embedded NotoSans / AdwaitaMono fonts)
    ├── pdf_templates.py # 19 domain-specific PDF template families & canon/watermark banners
    ├── xlsx_renderer.py # OpenPyXL engine with live Excel formulas, `IPE_Query` tab, & formula injection defense
    ├── xlsx_templates.py# 12 domain workbook builders preserving exceptions & decimal precision
    ├── png_renderer.py  # Pillow 2400x1500 Retina console/mockup renderer
    ├── png_themes.py    # 8 operating console UI themes + `vendor_design_mockup`
    └── text_renderer.py # RFC 5322 `.eml` and structured UTC `.log` emitters
```

## Canonical CLI Usage

Run all commands from the repository root using the project virtualenv:

```bash
# 1. Compile one or both histories (isolated outputs under var/evidence-universe/<history-id>/)
.venv/bin/python -m tools.evidence_universe compile \
  --history all \
  --source-root docs/audit-suite/company-records \
  --output-root var/evidence-universe \
  --workers 4

# 2. Verify compiled archives, SHA-256 digests, XLSX formulas, PNG dimensions, safety, and determinism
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

- `compile`: `0` on success; `2` on invalid arguments (e.g., `--workers < 1`).
- `summon`: `0` on success; `2` on invalid `--control`, `--history`, or `--period` (`SummonInputError`); `3` on missing/stale compiled archive when `--no-compile` is set or missing source manifest (`SummonArchiveError`).
- `verify`: `0` when all integrity, format, and safety checks pass; `1` on any verification failure; `2` on invalid CLI arguments.

All subcommands accept `--json` for machine-readable output and `--skip-source-verify` when running against synthetic/subset source roots.

## Strict Canon Fidelity (Zero Fabrication)

`tools/evidence_universe/canon.py` (`classify_canon_state`) classifies every source record in strict precedence order before routing or rendering:

1. **`DEFICIENCY_UNESTABLISHED`**: Unestablished/missing controls (e.g., `bcm.business_impact`, `sec003vuln.*`, unverified `provider-history.*` colocation records, or `NOT_ESTABLISHED` / `NOT_ASSERTED` markers excluding benign metadata keys). Routed exclusively to `pdf_pbc_deficiency_letter` with a `DEFICIENCY — NOT ESTABLISHED` banner.
2. **`DESIGN_ONLY`**: Architectural/design references not deployed in production (e.g., `sec001component.*`, `baseline-logging.*` with `DESIGN_REFERENCE_NOT_DEPLOYMENT`, `baseline-lifecycle.*` vendor-direction exercises). Routed to `pdf_design_procurement_spec` or `png_vendor_design_mockup` with a `DESIGN_ONLY / PROCUREMENT_PENDING — NOT DEPLOYED` banner.
3. **`PROCUREMENT_PENDING`**: Selected providers awaiting executed contracts or deployment (e.g., `PROVIDER_SELECTED_PROCUREMENT_PENDING`, `contract_executed=false`, unexecuted colocation references). Routed to `pdf_design_procurement_spec` (never live operating consoles or logs).
4. **`PROVISIONAL_LOCAL`**: Local exercise/provisional records (`epistemic_state="PROVISIONAL"`, `PROVISIONAL`, or `SH_FICTIONAL_2027_SELECTED_*` with `real_world_operation=false`). Rendered with explicit `PROVISIONAL — LOCAL EXERCISE ONLY` watermarks/banners.
5. **`OPERATING_RECORDED`**: Normal operating evidence and `history-02` operational/accounting exceptions (`CONFLICT`, `RECORDED_WITH_OPEN_ITEMS`, non-zero variances, segregation-of-duties findings). Operational exceptions are preserved verbatim in rendered PDFs/XLSXs and flagged via `has_exceptions=true` in the manifest rather than masked as unestablished deficiencies.

When `summon` encounters an `SH-*` control with no operating evidence in the requested history/period, it emits an honest `pdf_design_procurement_spec` (for the seven `DESIGN_ONLY` vendor/colo controls) or `pdf_pbc_deficiency_letter` (`DEFICIENCY_UNESTABLISHED`), never synthetic operating logs or screenshots.

## Subsidiary Brand Assets (`assets/brand/`)

`tools/evidence_universe/brands.py` binds every artifact to an official `BrandSpec` backed by verified PNG files under `assets/brand/` (`verify_brand_assets()`):

- **Master & core lines**: `sable-harbor`, `pale-sun`, `red-wash-pale-sun`, `american-resource-utility`, `blood-sweat-and-tears-railway`, `atlas-meridian`, `foundry-field`, `project-cradle`, `willow`, `advisory`, and `j2` (internal enterprise directorate).
- **Counterparty logos**: `northstar-minerals`, `demotte-reclamation-services`, and `kelly-gang-mining`.
- **Audit isolation rule**: `pbc-history.*` external audit artifacts resolve strictly by entity/content (e.g., `RWH` -> `red-wash-pale-sun`, `PS` -> `pale-sun`, `BST` -> `blood-sweat-and-tears-railway`, `ARU` -> `american-resource-utility`, fallback `sable-harbor`) and never default to `j2`.

## History Isolation & Determinism

- **`history-01` (CLEAN / `HARBOR-OPERATIONS-A`) vs `history-02` (MESSY / `HARBOR-OPERATIONS-B`)**: Compiled into strictly separate directory trees (`<output-root>/history-01/` and `<output-root>/history-02/`) with distinct `manifest.json` files (`schema: "nailex-evidence-universe-v1"`), disjoint `artifact_id`s prefixed by `history_id::`, and zero cross-history `supersedes` pointers.
- **Bit-for-bit determinism**: Tasks are sorted deterministically by `(system, record, version, fmt, artifact_id)`, written atomically via PID-unique temporary files, and verified across `workers=1` vs `workers>1` and varying `PYTHONHASHSEED` values.
- **Public safety**: All outputs conform to `scripts/check_public_safety.py` and `manifest.py` safety checks (RFC 2606 `.invalid` email domains only, no local workstation paths, and no excluded third-party vendor brand strings).
