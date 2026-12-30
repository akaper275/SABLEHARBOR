# WorldPack MJCF Specification (`worldpack-mjcf-1`)

**Status:** Public Open Specification (`sable_harbor_env.worldgen`)  
**Schema Version:** `worldpack-mjcf-1`  
**License:** Apache-2.0

---

## 1. Purpose ("Enterprise MJCF")

Just as MuJoCo's MJCF XML lets researchers define arbitrary articulated mechanical bodies and run them through a shared physics engine, **`WorldPackSpec` (`worldpack-mjcf-1`)** lets researchers, enterprises, and benchmark authors declaratively specify **any synthetic enterprise**—its legal entities, tax consolidation groups, capital structure, multi-tier workforce, 4-layer social trust graph, business lines, external counterparties, governance charter, statutory jurisdictions, and geometric brand identity—and compile it deterministically into:

1. **Strategic v3 Double-Entry Ledger & Governance Kernel** (`sable_harbor_env.strategic.engine`): exact-cent balance sheets, income statements, covenant tracking, multi-tier `WorkforceCohort` payroll/attrition, unleveraged and leveraged ESOP mechanics, entity cash traps, and structural board voting.
2. **Living Counterparty / TPRM Telemetry World** (`sable_harbor_env.strategic.counterparty_tprm`): bitemporal outside-in vendor/host/SaaS/customer telemetry with `InformationCircle` visibility and exact financial/operational impact projections.
3. **Socio-Technical Organizational Graph** (`sable_harbor_env.sociotechnical.state`): 4-layer `SocialTrustGraph` (`FORMAL_AUTHORITY`, `COHORT_FRIENDSHIP`, `PHYSICAL_COLOCATION`, `SCAR_TISSUE`) and bounded `ActorEpistemicState` profiles with close-calendar cognitive load.
4. **Evidence Renderer Brand Registry**: deterministic geometric SVG/PNG marks and ReportLab/OpenPyXL/Pillow-compatible `BrandSpec` palettes with zero real-company trademark leakage.

Sable Harbor itself is packaged as the canonical reference WorldPack (`sable_harbor_reference_worldpack()`, `world_id="sable_harbor_ref_v1"`).

---

## 2. Security & Reproducibility Guarantees

- **Zero Arbitrary Code Execution:** WorldPacks are pure declarative JSON (or YAML via `yaml.safe_load` when PyYAML is installed) validated strictly by Pydantic v2 (`extra="forbid"`, immutable `frozen=True`).
- **Canonical SHA-256 Fingerprinting:** `WorldPackSpec.fingerprint()` hashes `canonical_bytes()` (UTF-8, sorted keys, compact JSON separators), guaranteeing byte-identical reproducibility across machines and runs.
- **Public-Safety Hygiene:**
  - Every domain in a WorldPack MUST end in `.invalid` (RFC 2606 reserved synthetic TLD).
  - Employee records store `handle` + `email_domain` separately (no raw `@` addresses in serialized JSON).
  - Company, entity, business-line, counterparty, and brand names are automatically checked against real-company/SaaS trademark denylists.
  - Workstation filesystem paths are forbidden inside serialized packs.

---

## 3. Top-Level Schema Sections

| Field | Type | Description |
|---|---|---|
| `schema_version` | `"worldpack-mjcf-1"` | Fixed schema identifier. |
| `classification` | `"PROCEDURAL_WORLD_PACK"` \| `"CANON_REFERENCE_WORLD_PACK"` | Distinguishes procedurally generated OOD packs from the canonical Sable Harbor reference pack. |
| `world_id` | `str` | Unique lowercase identifier (`^[a-z0-9][a-z0-9_-]{2,80}$`). |
| `company_name` | `str` | Top-level synthetic legal name. |
| `archetype` | `ArchetypeId` | One of the 5 industry archetypes (`industrial_logistics`, `enterprise_b2b_saas`, `healthcare_life_sciences`, `regional_financial_services`, `regulated_infrastructure`). |
| `seed` / `split` | `int` / `Literal` | Deterministic PRNG seed and dataset split (`train`, `validation`, `test`, `stress`, `ood`, `reference`). |
| `master_brand` | `WorldBrandSpec` | Palette (`primary_hex`, `accent_hex`, `paper_hex`, `dark_hex`), geometric motif, SVG mark, wordmark SVG, and 32×32 PNG base64 mark. |
| `jurisdictions` | `list[WorldJurisdictionBinding]` | Statutory WARN notice days/thresholds, final wage deadlines, privacy regime (`CCPA`, `HIPAA`, `GLBA`, `GDPR`, `STANDARD`), grant clawbacks, and CBA support across `CA`, `WY`, `NY`, `TX`, `DE`, `EU_GDPR`. |
| `entities` | `list[WorldEntitySpec]` | 3–8 legal entities with `strategic_book_id` mapping (`SHI`, `SHIH`, `PS`, `RWH`, `ARU`, `BST`), ownership %, tax consolidation group, opening cash/PP&E, minimum operating cash, ring-fence flag, and entity brand. |
| `cap_table` | `WorldCapTableSpec` | 100M-unit cap table supporting `ESOP_UNLEVERAGED`, `ESOP_LEVERAGED`, `SPONSOR_PRIVATE`, and `PUBLIC_FLOAT`, plus external debt facilities (including leveraged ESOP loans and ring-fenced subsidiary notes). |
| `sites` | `list[WorldSiteSpec]` | 2–16 physical/regional sites with jurisdiction bindings, IANA timezones, and headcount capacity. |
| `business_lines` | `list[WorldBusinessLineSpec]` | 3–10 operating lines with monthly revenue, opex, capex, collection lag, quarterly wages, bonus targets, and line brands. |
| `staff` | `list[WorldPersonSpec]` | 40–100 named employees with entity, line, site, timezone, tenure, `tier`, `bargaining_unit`, `default_circle`, acyclic `supervisor_id`, onboarding cohort, and persona tone. |
| `social_edges` | `list[WorldSocialEdgeSpec]` | 4-layer workplace trust edges (`FORMAL_AUTHORITY`, `COHORT_FRIENDSHIP`, `PHYSICAL_COLOCATION`, `SCAR_TISSUE`). |
| `counterparties` | `list[WorldCounterpartySpec]` | 5–20 external vendors, hosts, critical SaaS providers, rail carriers, and customers with legitimate/lookalike `.invalid` domains and regulatory bindings. |
| `governance` | `WorldGovernanceSpec` | Board size, independent quorum, Band 2/3 support targets, committees (`AC`, `FI`, `TO`, `CHC`, `GN`), unitary directors, continuity reserve, close workday, and key executive seat assignments (`CEO`, `CFO`, `GC`, `SUB_HEAD`). |

---

## 4. Five Built-In Procedural Industry Archetypes

| Archetype | Default Cap Structure | Jurisdictions | Default Staff | Key Structural Characteristics |
|---|---|---|---|---|
| `industrial_logistics` | `ESOP_UNLEVERAGED` | `CA`, `WY`, `TX`, `DE` | 56 | Rail/transload/minerals conglomerate, ring-fenced subsidiary cash, `SMART_TD`/`BMWED` union CBAs, FRA/MSHA/DOT regulators. |
| `enterprise_b2b_saas` | `SPONSOR_PRIVATE` | `CA`, `NY`, `DE`, `EU_GDPR` | 52 | PE-backed ARR/NRR cloud platform, sovereign EMEA subsidiary (`EU_GDPR`), SOC 2 / IdP / bare-metal host TPRM exposure. |
| `healthcare_life_sciences` | `PUBLIC_FLOAT` | `CA`, `NY`, `DE`, `EU_GDPR` | 54 | Public diagnostics & clinical trials group, FDA/EMA/CLIA/HIPAA compliance, cryo cold-chain subsidiary ring-fence. |
| `regional_financial_services` | `PUBLIC_FLOAT` | `NY`, `TX`, `DE` | 50 | Regional commercial bancorp, NY-WARN 90-day / 25-staff threshold, OCC/FDIC/FinCEN BSA/AML vendor dependencies. |
| `regulated_infrastructure` | `ESOP_LEVERAGED` | `TX`, `WY`, `CA`, `DE` | 58 | Leveraged ESOP with external ESOP loan + suspense-unit release, NERC/FERC/EPA grid & water ops, `BMWED` field crews. |

---

## 5. Automated Invariant Gates

`validate_worldpack_invariants(spec)` enforces five non-negotiable invariant families before any pack is accepted for training or evaluation:

1. **`double_entry_balanced`:** Compiles to Strategic v3 and runs `engine.run(scenario)` + `engine.invariants(result) == []` across the target horizon.
2. **`tax_consolidation_valid`:** Verifies federal taxpayer bindings and parent/subsidiary ownership consistency.
3. **`governance_valid`:** Verifies 100M unit cap-table balance, board size, independent quorum, CEO director seat, and committee chair integrity.
4. **`social_graph_valid`:** Verifies all 4 social layers exist, zero self-loops, and strict DAG acyclicity on `supervisor_id` reporting chains.
5. **`public_safety_clean`:** Verifies zero real-company trademark leaks, zero workstation paths, zero raw `@` addresses in serialized JSON, and zero forbidden private-evaluation field names.

---

## 6. CLI & Python Quickstart

```bash
# List all 5 industry archetypes
sable-worldgen archetypes

# Export canonical JSON Schema (worldpack-mjcf-1)
sable-worldgen schema --out worldpack-mjcf-1.schema.json

# Compile an OOD Healthcare & Life Sciences enterprise WorldPack
sable-worldgen compile \
  --archetype healthcare_life_sciences \
  --seed 2027 \
  --split ood \
  --out ood_biotech_2027.worldpack.json

# Validate any user-authored WorldPack JSON/YAML file
sable-worldgen validate ood_biotech_2027.worldpack.json

# Emit and validate the canonical Sable Harbor reference WorldPack
sable-worldgen reference-pack --validate --out sable_harbor_ref_v1.worldpack.json
```

```python
from sable_harbor_env.worldgen import ProceduralWorldCompiler

compiler = ProceduralWorldCompiler()
bundle = compiler.compile("regulated_infrastructure", seed=404, split="ood", periods=12)
assert bundle.invariants["passed"] is True
preview = bundle.preview_payload()
```
