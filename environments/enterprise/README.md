# `sable-harbor-env` (v1.1.0)

Deterministic Python simulator for enterprise RL, multi-agent RL (MARL), and tool-use LLM evaluation (RLVR). Every episode enforces role locks, bitemporal evidence availability, double-entry integer-cent accounting invariants, and exact SHA-256 replay.

---

## Install

Core package depends only on `pydantic>=2.0,<3` and runs all 9 CLIs (`sable-env`, `sable-company`, `sable-world`, `sable-strategic`, `sable-unified`, `sable-tpa`, `sable-mcp`, `sable-worldgen`, `sable-qualify`) plus `EnterpriseToolEnv` out of the box.

```bash
# Core simulator, EnterpriseToolEnv, and all 7 CLIs (requires pydantic>=2.0)
pip install sable-harbor-env

# Optional extras as needed
pip install 'sable-harbor-env[gym,server]'   # Gymnasium + NumPy adapters, FastAPI + uvicorn HTTP runtime
pip install 'sable-harbor-env[marl]'         # PettingZoo AEC wrapper
pip install 'sable-harbor-env[mcp]'          # Optional third-party mcp SDK extra
pip install 'sable-harbor-env[rl]'           # MaskablePPO (sb3-contrib + PyTorch) baseline
# Note: `[strategic]` is retained as a backwards-compatible alias (pydantic is in core dependencies).
```

From a local clone of `SABLEHARBOR`:

```bash
pip install './environments/enterprise[gym,server]'
```

---

## 30-second quickstart

### 1. CLI (run + verify exact replay)

```bash
# Seven-business operating world (whole-company-world-4)
sable-world run --seed 5000 --periods 3 --output /tmp/world.json
sable-world replay /tmp/world.json

# TPA / SOC 1 & SOC 2 examination (supports CLEAN/MESSY, DELAYED/PARTIAL client, adversarial dual mode)
sable-tpa run --suite processing_integrity --variant MESSY --mode dual --client-mode PARTIAL --operating-policy adversarial --seed 5000 --periods 2 --output /tmp/tpa.json
sable-tpa replay /tmp/tpa.json

# Five accounting workflows
sable-company run --task company_close --seed 42 --output /tmp/company.json
sable-company replay /tmp/company.json
```

### 2. Typed Tool-Use RLVR (`EnterpriseToolEnv`)

```python
from sable_harbor_env.tool_env import EnterpriseToolEnv

env = EnterpriseToolEnv(
    domain="unified_company",
    procedural=True,
    split="test",
    difficulty="stress",
    periods=4,
    seed=9000,
)
tools = env.tool_schemas()  # OpenAI / Anthropic / MCP compatible
ledger = env.call_tool("inspect_ledger")
step = env.call_tool("begin_monthly_operations")
assert env.verify_underlying_replay()
```

### 3. Gymnasium & Vector Envs

```python
import gymnasium as gym
from sable_harbor_env.registry import register_gym_envs

register_gym_envs()
env = gym.make("SableHarbor/WholeCompany-v4", periods=3)
obs, info = env.reset(seed=42)
obs, reward, terminated, truncated, info = env.step(0)
```

Registered IDs: `SableHarbor/CompanyWorkflow-v1`, `SableHarbor/WholeCompany-v4`, `SableHarbor/UnifiedCompany-v3` (procedural), `SableHarbor/TPAExamination-v1`, `SableHarbor/TPAExamination-v2` (dual adversarial + partial client).

### 4. Multi-Agent RL (5 role-scoped seats)

```python
from sable_harbor_env.marl import RolePartitionedWholeCompanyEnv

env = RolePartitionedWholeCompanyEnv(seed=5, split="test", periods=2)
obs_by_seat = env.reset(seed=5)  # operations, treasury, finance, compliance_reviewer, controller
```

Pass `pettingzoo_aec_env(...)` for a standard PettingZoo `AECEnv`.

### 5. HTTP Runtime (`/v1`–`/v5`, Postgres HA, Metrics) & Hardened MCP Server

```bash
# Start local HTTP runtime with live Prometheus /metrics and JSON security audit logs
sable-env serve --state /tmp/sable-runtime --port 8790 --enable-metrics --audit-log

# Or run stateless multi-replica mode backed by PostgreSQL (install [server,postgres])
sable-env serve --state /tmp/sable-runtime --postgres-dsn postgresql://sable:pass@db:5432/sable --enable-metrics --audit-log

# Start stdio MCP server on a custom WorldGen archetype + Fraud Collusion lens
sable-mcp --domain sociotechnical --lens fraud_collusion --world-archetype regional_financial_services --seed 5000

# Or start hardened Streamable HTTP MCP server (>=32-char token, body cap, Origin/Host checks, audit logs)
sable-mcp serve --host 127.0.0.1 --port 8791 --token-file /tmp/mcp-token --session-ttl 1800
```

Active episodes use an in-memory LRU cache (`ActiveEpisodeCache`) validated by cryptographic `head` hash for `O(1)` stepping across both single-node SQLite and multi-replica PostgreSQL deployments, with full replay verification on export/fork.

For containerized or Kubernetes deployments, see [Dockerfile](Dockerfile) (digest-pinned, non-root), [docker-compose.enterprise.yml](../../docker-compose.enterprise.yml) (Postgres + internal TLS), and the Helm chart at [deploy/helm/sable-harbor/](../../deploy/helm/sable-harbor/) (stateless Postgres HA default + `values-sqlite.yaml` overlay).

---

## Environments & contracts

| Class / Module | Version | Action / Tool Surface | Mask & Integrity Features |
|---|---|---|---|
| `CompanyWorkflowEnv` (`company.py`) | `company-world-1` | 13 discrete actions, 25 features | Role-only mask; atomic rejection; `fork_company()` |
| `WholeCompanyEnv` (`whole_company.py`) | `whole-company-world-4` | 40 actions across 7 contending lines | `mask_mode` (`full`/`role_only`/`none`), `reward_components`, `.clone()` / `fork()`, legacy v1–v3 replay |
| `UnifiedCompanyEnv` (`strategic/unified.py`) | `unified-company-world-3` | Operating + up to 64 strategic proposals | `procedural=True`, `world_pack` / `world_archetype` support, legal-book cash headroom, `fork_unified()` |
| `TPAExaminationEnv` (`tpa/gym_env.py`) | `tpa-suite-1` | Auditor & dual-mode SOC 1/2 actions | `CLEAN`/`MESSY`, `COOPERATIVE`/`DELAYED`/`PARTIAL` client, `AdversarialOperatingPolicy`, `fork_tpa()` |
| `SocioTechnicalEpisode` (`sociotechnical/`) | `sociotechnical-1` | 5 enterprise lenses across chat/mail/wiki/ERP/IAM/HR/ACS | Fraud Triangle & collusive SoD, BEC/insider DLP, Honest-Sloppiness vs. Malice twin pairs, Red/Blue MARL, `<1ms` CoW `fork()` |
| `ProceduralWorldCompiler` (`worldgen/`) | `worldgen-compiler-1` | 5 enterprise archetypes + custom `WorldPackSpec` JSON | US + `EU_GDPR` jurisdictions, cap structures, TPRM worlds; directly runnable in `EnterpriseToolEnv`, `/v5`, and `sable-mcp` |
| `EnterpriseToolEnv` (`tool_env.py`) | `sable-tool-env-1` | JSON-Schema tools over all 5 domains | `snapshot()`, `fork(step)`, `ParallelToolEnvPool`, `/v5/batch/*`, hardened `sable-mcp`, exact replay |
| `qualification.py` (`sable-qualify`) | v1.1.0 | Model Risk Management (MRM) Qualification Dossier CLI | SHA-256-anchored JSON/MD/HTML dossiers mapped to SR 11-7, NIST AI RMF, SOC 2 TSC, EU AI Act Art. 9/15 |

Every grader shares [grading_contract.py](src/sable_harbor_env/grading_contract.py): machine-readable `FailureCode`, non-positive failure reward ceiling (`cap_failed_reward`), and decomposed `reward_components`.

---

## Baselines, metrics & verification

- **Tabular training:** `sable-company train`, `sable-world train`, `sable-unified train`
- **MaskablePPO baseline:** `python environments/enterprise/examples/sb3_maskable_ppo_baseline.py --env whole_company`
- **LLM tool-use baseline:** `python environments/enterprise/examples/llm_tool_agent_baseline.py --model <model> --base-url http://127.0.0.1:11434/v1`
- **Unified frontier & local LLM eval runner:** `python environments/enterprise/examples/frontier_eval_runner.py --providers baseline,openai,anthropic,ollama --domain sociotechnical --lens fraud_collusion --world-archetype regional_financial_services --episodes 5 --output /tmp/frontier-eval.json --qualification-dossier /tmp/dossier`
- **Parallel CPU & Ray/veRL rollout recipe:** `python environments/enterprise/examples/ray_verl_rollout_recipe.py --benchmark-local --workers 4 --episodes 16`
- **GRPO / TRL rollout adapter (`fork()` + replay-verified rewards):** `python environments/enterprise/examples/grpo_trl_adapter.py --demo --domain whole_company --periods 1 --group-size 4 --fork-step 2`
- **Integrity probes (`integrity_metrics.py`):** `wrong_role_attack_probe`, `evidence_delay_ablation`, and unmasked `evaluate_integrity_suite`

```bash
pytest environments/enterprise/tests -q
python environments/enterprise/examples/verify_source_audit.py
python environments/enterprise/examples/verify_whole_company_source_audit.py
```

**Docs:** [Architecture & Alexandria split](ARCHITECTURE.md) · [Environment card](benchmarks/ENVIRONMENT_CARD.md) · [Results table](benchmarks/RESULTS_TABLE.md) · [Workflow contract](CONTRACT.md) · [Whole-company guide](WHOLE_COMPANY.md) · [Unified guide](UNIFIED_COMPANY.md) · [Benchmarks & results](EVALUATION.md) · [Capability matrix](benchmarks/capability-matrix.md) · [Back to archive](../../README.md#train-an-agent-in-the-public-environment)
