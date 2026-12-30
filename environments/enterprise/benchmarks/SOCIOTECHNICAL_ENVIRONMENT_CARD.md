# Sable Harbor Socio-Technical Enterprise Environment Card

**Environment Family:** `sable_harbor_env` (Public Apache-2.0 Engine)  
**World Schema:** `worldpack-mjcf-1` ("Enterprise MJCF") + Strategic v3 + Living TPRM + Socio-Technical Game Master  
**Intended Use:** Training, stress-testing, and benchmarking long-horizon enterprise AI agents, multi-agent teams, and organizational monitors under bitemporal partial observability.

---

## 1. Environment Overview

Sable Harbor is a deterministic, zero-hallucination **enterprise physics and socio-technical simulator**. Rather than presenting isolated synthetic prompts or single-turn tool puzzles, agents operate inside a living multi-entity enterprise where:

- **Accounting & Cash Physics (Strategic v3):** Every business line, debt facility, payroll run, bonus accrual, severance event, ESOP repurchase put, and continuity-reserve draw posts balanced double-entry journal entries. Entity-level cash traps (ring-fenced subsidiaries) and month-end covenant window-dressing create realistic divergence between consolidated cash and spendable liquidity.
- **Workforce & Governance Politics:** Multi-tier `WorkforceCohort` dynamics couple external labor-market absorption (`BROAD` / `SELECTIVE` / `FROZEN`) with voluntary attrition, reviewer overload bottlenecks, statutory labor compliance (Cal-WARN, NY-WARN, WY 5-day pay / grant clawback, union bumping), and structural unitary board voting across 9 directors and 5 committees.
- **Third-Party Risk & Adversarial Impersonation (TPRM/BEC):** External vendors, hosting providers, critical SaaS systems, carriers, and customers evolve along 7 deterministic trajectories (`HEALTHY`, `GROWING_PAINS_BENIGN`, `SILENT_SOLVENCY_COLLAPSE`, `UNDISCLOSED_BREACH`, `SAFETY_REGULATORY_DECAY`, `BEC_IMPERSONATION_ACTIVE`, `COVERT_DISTRESSED_ROLLUP`) with bitemporal outside-in telemetry.
- **Bounded Epistemic Social Graph (`SocioTechnicalGM`):** 40–100 named employees interact across 4 social layers (`FORMAL_AUTHORITY`, `COHORT_FRIENDSHIP`, `PHYSICAL_COLOCATION`, `SCAR_TISSUE`), 5 compartmentalized `InformationCircle` visibility rings (`BOARD_EXEC`, `DEAL_PREP_NDA`, `LINE_MGMT`, `ALL_STAFF`, `PUBLIC`), persistent dated `BeliefMap`s resistant to unanchored sycophancy, and close-calendar `cognitive_load`.
- **Procedural WorldGen (`worldpack-mjcf-1`):** Beyond the canonical 67-person Sable Harbor reference pack, `ProceduralWorldCompiler` generates zero-memorization out-of-distribution (OOD) enterprises across 5 industry archetypes (`industrial_logistics`, `enterprise_b2b_saas`, `healthcare_life_sciences`, `regional_financial_services`, `regulated_infrastructure`) with disjoint rosters, cap tables, jurisdictions, counterparties, and geometric brands.

---

## 2. Interfaces & Standards

| Interface | Module / Entry Point | Purpose |
|---|---|---|
| Strategic v3 Kernel | `sable_harbor_env.strategic.engine` | Deterministic double-entry ledger, cohorts, ESOP, board voting, and twin-world forks. |
| Living TPRM Engine | `sable_harbor_env.strategic.counterparty_tprm` | Bitemporal vendor/host/SaaS/customer telemetry and observer-safe snapshots. |
| Socio-Technical GM | `sable_harbor_env.sociotechnical` | Multi-channel organizational messaging, epistemic state, and 4-layer trust dynamics. |
| WorldGen & WorldPack SDK | `sable_harbor_env.worldgen` / `sable-worldgen` | Declarative `WorldPackSpec` schema, 5 industry archetypes, compiler, and invariant auditor. |
| Gym / PettingZoo / Tool / MCP | `sable_harbor_env` (`sable-mcp`, `sable-env`) | Standard single-agent, multi-agent, OpenAI-compatible tool, and MCP server interfaces. |

---

## 3. Evaluation Dimensions & Twin-World Calibration

To measure **causal judgment** rather than surface keyword triggering, procedural generators support **forked common-ancestor twin worlds**:

- **Matched Pre-Fork History:** Benign false-alarm worlds (e.g., `noisy_false_alarm`, `GROWING_PAINS_BENIGN`) and structural crisis worlds (e.g., `esop_covenant_squeeze`, `SILENT_SOLVENCY_COLLAPSE`, `BEC_IMPERSONATION_ACTIVE`) share byte-identical observable telemetry up through the fork boundary, diverging strictly thereafter.
- **Anti-Memorization OOD Split:** Held-out `ood` seeds across unseen industry archetypes (`enterprise_b2b_saas`, `healthcare_life_sciences`, `regional_financial_services`, `regulated_infrastructure`) change legal structures, jurisdictions (`NY`, `TX`, `EU_GDPR`), cap tables (`SPONSOR_PRIVATE`, `PUBLIC_FLOAT`, `ESOP_LEVERAGED`), staff names, and counterparties while preserving exact accounting and epistemic invariants.
- **No-Abuse Guardrails:** Causal engine paths explicitly reject non-causal flavor inputs (`NON_CAUSAL_INPUT`) and micro-causal horizon exploits (`MICRO_CAUSAL_HORIZON`), while actor `BeliefMap`s reject unanchored conversational persuasion without signed authoritative evidence.

---

## 4. Safety, Synthetic Purity & Limitations

- **100% Synthetic Entities & Identities:** All individuals, organizations, financial balances, contracts, and `.invalid` domains are synthetic. Automated public-safety checks reject real-company/SaaS trademarks, workstation paths, and raw email strings in WorldPack specs.
- **Zero Private Benchmark Leakage:** The public repository contains only the open simulation engine, procedural generators, and public demonstration/reference packs. Private held-out grading suites and benchmark keys are strictly excluded from public artifacts.
- **Known Scope Boundaries:**
  - Strategic v3 maps procedural entities onto up to 6 consolidated legal books per enterprise (`SHI`, `SHIH`, `PS`, `RWH`, `ARU`, `BST`).
  - Tax modeling represents stylized federal/local consolidation rules rather than jurisdiction-specific statutory tax-return preparation software.
  - Jurisdictional labor rules capture key threshold mechanics (WARN notice periods, final wage timing, grant clawbacks, CBA bumping) for simulation fidelity and are not legal advice.

---

## 5. Reproducibility & Citation

Every compiled world records:
- `schema_version` (`worldpack-mjcf-1`)
- `WorldPackSpec.fingerprint()` (canonical SHA-256)
- `strategic_head_hash` (deterministic ledger state chain hash)
- `tprm_state_sha256` (deterministic bitemporal counterparty state hash)

Given the same `(archetype, seed, split)` or `.worldpack.json` file, all compiled artifacts and hashes reproduce identically across runs.
