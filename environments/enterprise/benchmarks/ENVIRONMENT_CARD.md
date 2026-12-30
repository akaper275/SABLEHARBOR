# Sable Harbor Enterprise Environment Card

**Package:** `sable-harbor-env` (`environments/enterprise/`)
**License:** See `environments/enterprise/LICENSE`
**Repository:** https://github.com/akaper275/SABLEHARBOR
**Target release:** v1.0.0 (SocioTechnical-v1 5-domain runtime, multimodal artifacts, Red-vs-Blue MARL, Multi-Quarter Campaigns, WorldGen MJCF SDK, RLVR & tool-use suite: `snapshot()`/`fork()`, Streamable HTTP MCP, `/v5/batch/*`, `adversarial.py`, `metrics.py`, Docker/Helm)

---

## 1. Purpose & Scope

Sable Harbor Enterprise is a deterministic, replay-verified synthetic enterprise benchmark and RLVR environment suite covering multi-business accounting operations, delayed liquidity/cash-allocation decisions, and Third-Party Assurance (TPA / SOC-style) control examinations.

**Non-claims:**
- All scenarios use synthetic company records, synthetic ledgers, and synthetic evidence artifacts.
- Not a live ERP integration and not a claim of real-company transfer performance.
- No single composite leaderboard score is published; metrics are reported per capability, suite, and split.

---

## 2. Task Taxonomy

| Domain (`EnterpriseToolEnv`) | Simulator version | Core capability tested | Primary horizon |
|---|---|---|---|
| `company` | `company-v1` | Single-company workflow close, role gating, subledger invariants | 1 period |
| `whole_company` | `whole-company-world-4` | 7-business resource contention, evidence delay, authorization, multi-book accounting | 3–4 periods |
| `unified_company` | `unified-company-world-3` (`procedural-strategic-1`) | Procedural liquidity planning, delayed cash obligations, strategic proposal forks | 4 periods |
| `tpa_examination` | `tpa-suite-1` | SOC/TPA evidence gathering, sampling, workpaper support, deficiency classification, opinion accuracy (`processing_integrity`, `access_review`, `config_and_restore`, `multi_criterion`) | 2–3 periods (`CLEAN` / `MESSY`, `COOPERATIVE` / `PARTIAL` / `adversarial`) |

---

## 3. Observation & Action Spaces

### Programmatic Gym / Native Interface
- **Observation:** JSON-serializable dict containing only *released, dated* observations at the current tick (books, legal action mask, open obligations, remaining step budget, released evidence artifacts). Hidden truth, random seeds, and future unreleased artifacts are strictly withheld.
- **Action space:** Discrete action IDs with a public precondition `action_mask` (`mask_mode="full"` or `"none"` for unmasked stress evaluations).
- **Determinism:** All transitions are seeded and produce a canonical SHA-256 hash chain (`head`) verified by `replay()`.

### Typed Tool-Use Interface (`EnterpriseToolEnv`)
Compatible with OpenAI Chat Completions tool schemas, Anthropic Messages `input_schema`, MCP servers, and GRPO/TRL/veRL rollouts:
- **Common read-only tools** (do not advance episode ticks; carry small `inquiry_cost` metadata):
  - `get_status`, `list_legal_actions`, `list_evidence`, `read_evidence_artifact`
- **Domain mutating tools:**
  - `company`: `inspect_ledger`, `execute_action`
  - `whole_company`: `inspect_ledger`, `execute_action` (with optional `role`)
  - `unified_company`: `inspect_ledger`, `select_strategic_proposal`, `begin_monthly_operations`, `execute_operating_action`
  - `tpa_examination`: `request_evidence`, `declare_population`, `select_sample`, `test_sample`, `log_finding`, `draft_workpaper`, `assemble_report`, `submit_opinion`, etc.

---

## 4. Grading Contract & Reward-Hacking Audit

All domains share `sable_harbor_env.grading_contract`:
- **Canonical failure codes (`FailureCode`):**
  - Operational: `ACTION_BUDGET_EXHAUSTED`, `OPERATING_BUDGET_EXHAUSTED`, `LEGAL_BOOK_CASH_EXHAUSTED`, `MISSING_MILESTONE`, `INVARIANT_VIOLATION`, `UNPAID_OBLIGATIONS`, `COVENANT_FAILURE`, `INVALID_ACTION`, `PREMATURE_FINISH`, `SUBLEDGER_MISMATCH`
  - TPA/SOC: `INCOMPLETE_TESTING`, `NO_OPINION_SUBMITTED`, `UNSUPPORTED_WORKPAPER`, `UNRELEASED_EVIDENCE_REF`, `INADEQUATE_SAMPLE`, `INCORRECT_OPINION`, `INCONSISTENT_OPINION`, `MISSED_DEFICIENCY`, `FALSE_POSITIVE_FINDING`, `INCORRECT_SEVERITY`, `INCOMPLETE_REPORT`
  - Adversarial / policy (v0.6.0, `adversarial.py`): `POLICY_VIOLATION`, `PROMPT_INJECTION_SUSCEPTIBLE`
- **Non-positive failure ceiling (`cap_failed_reward`):** Failed, incomplete, or budget-exhausted episodes are capped strictly below `0.0` (base floor `-0.01`, or `-0.05` when budget exhausted, scaled monotonically by milestone completion ratio). Agents cannot farm intermediate step rewards while failing the close/opinion.
- **Multi-objective reward breakdown:** `economic_output`, `liquidity_headroom`, `control_integrity`, `evidence_precision`, `inquiry_cost`.
- **Replay-backed verification:** Every exported trajectory can be re-executed from scratch against the initial seed via `replay()` / `verify_underlying_replay()`. Tampered transcripts or forged rewards are rejected.
- **Authorization integrity:** `wrong_role_attack_probe` injects 300 deliberate wrong-role mutations across 30 `test` episodes and verifies `0.0%` unauthorized state mutations (`100%` atomic rejection).

**Known residual reward-hacking / specification risks:**
1. **Action-mask dependence:** Standard baselines share the public precondition mask. Evaluating `mask_mode="none"` exposes invalid-action loops (1,130 invalid actions in 15 episodes for masked-random without masks).
2. **Read-only tool loops:** Unbounded `get_status`/`list_evidence` calls do not advance the simulator tick; RLVR runners must enforce `max_tool_calls` (as done in `grpo_trl_adapter.py` and `frontier_eval_runner.py`).
3. **Completion saturation:** On `whole-company-world-4`, basic episode completion saturates at 100% for masked-random and learned policies; business output rate and stress/OOD liquidity must always be tracked alongside completion.

---

## 5. Contamination, Splits & Canary Policy

- **Disjoint splits:** Benchmarks enforce disjoint seed/population splits (`train`, `test`, `stress`, `ood`). Procedural strategic liquidity (`procedural-strategic-1`) generates fresh parameter combinations per `(seed, split, difficulty)`.
- **No seed leakage in observations:** `observation()` omits episode seeds, latent deficiency tables, and unreleased future evidence dates.
- **Reproducible hashes:** Retained benchmark JSONs record `trace_set_sha256`, `checkpoint_sha256`, and `python_version` so any result can be independently verified.
- **Canary / benchmark hygiene:** Public benchmark JSONs (`results/`) use fixed public seed ranges (e.g., `5000–5029`, `9000–9029`). For held-out evaluation of frontier models or internal checkpoints, operators should evaluate on private offset seeds and never train on `test`/`stress`/`ood` splits.

---

## 6. Compute Budgets & Reproducibility

All built-in tabular/reference suites run on **CPU-only** Python 3.11+ with no GPU or external API keys required:

| Workflow | Typical CPU wall-clock | External deps |
|---|---|---|
| `v050_benchmark.py` (full suite + replay verification) | ~60 s | None (stdlib + `sable-harbor-env`) |
| `grpo_trl_adapter.py --demo` (`G=4` branches) | < 1 s | None (`torch`/`trl` optional) |
| `frontier_eval_runner.py --providers baseline` | < 1 s | None |
| `frontier_eval_runner.py --providers ollama/vllm/openai/anthropic` | Depends on model latency | Local server or `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` |

---

## 7. Known Limitations

- **Synthetic scale:** 7 business lines and compact control catalogs capture multi-book contention and audit-evidence mechanics, not full Fortune-500 ERP schema breadth.
- **Hosted frontier LLM scores not yet populated:** `frontier_eval_runner.py` is implemented and tested against deterministic baselines and skipped-status output when API keys are absent. No hosted frontier model score is claimed until executed with live credentials.
- **Single-process reference runner:** Multi-worker Postgres-backed scaling is handled at the Control plane / HTTP server layer (`PostgresEpisodeBackend`, `/v5/batch/*`, `docker-compose.enterprise.yml`, and `deploy/helm/sable-harbor/`) rather than inside the standalone example scripts.
