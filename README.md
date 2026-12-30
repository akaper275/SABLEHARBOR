# SABLE HARBOR

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logos/sable-harbor__reverse-horizontal.png">
  <source media="(prefers-color-scheme: light)" srcset="assets/brand/logos/sable-harbor__primary-horizontal.png">
  <img src="assets/brand/logos/sable-harbor__primary-horizontal.png" alt="Sable Harbor" width="360">
</picture>

Sable Harbor is a deterministic, replay-verified enterprise simulator for training and evaluating RL and LLM agents, built on top of a synthetic seven-business company archive.

Agents operate under role restrictions, dated evidence, integer-cent double-entry books, and independent graders. Every episode produces a SHA-256 hash-chained trace you can replay from scratch or fork at any step. No GPU or external API is required to run locally.

---

<a id="train-an-agent-in-the-public-environment"></a>

## Quickstart

### Install

```bash
# Core package (requires pydantic>=2.0): runs all 7 CLIs, EnterpriseToolEnv, and stdio MCP
pip install sable-harbor-env

# Optional extras as needed: [gym], [server], [marl], [mcp], [rl]
pip install 'sable-harbor-env[gym,server]'
```

Or install from a local checkout:

```bash
pip install './environments/enterprise[gym,server]'
```

### Run and replay an episode

```bash
# Run a 3-month seven-business operating episode and replay-verify its journals
sable-world run --seed 5000 --periods 3 --output /tmp/world.json
sable-world replay /tmp/world.json

# Or run a SOC 1 / SOC 2 auditor examination on messy company records
sable-tpa run --suite multi_criterion --variant MESSY --seed 5000 --periods 3 --output /tmp/tpa.json
sable-tpa replay /tmp/tpa.json
```

### Connect an agent in Python (Tool-Use RLVR, Gymnasium, MARL, or MCP)

```python
from sable_harbor_env.tool_env import EnterpriseToolEnv

env = EnterpriseToolEnv(domain="tpa_examination", suite_name="processing_integrity", variant="MESSY", seed=5000)
tools = env.tool_schemas()  # OpenAI / Anthropic / MCP JSON schemas
result = env.call_tool("request_evidence", {"control_id": "PI-RECON-001", "period": 1})
assert env.verify_underlying_replay()
```

- **Gymnasium (`[gym]`):** `from sable_harbor_env.registry import register_gym_envs; register_gym_envs()` → `gym.make("SableHarbor/WholeCompany-v4")`, `gym.make("SableHarbor/UnifiedCompany-v3")`, or `gym.make("SableHarbor/TPAExamination-v2")`
- **Multi-agent (MARL; add `[marl]` for PettingZoo AEC):** `RolePartitionedWholeCompanyEnv` (5 role-scoped seats, SoD enforcement)
- **HTTP server (`/v1`–`/v5`, `[server]`):** `sable-env serve --state /tmp/sable-state --port 8790` (includes `/v5/batch/create`, `/v5/batch/call`, pluggable SQLite/Postgres `EpisodeBackend`, and opt-in Prometheus `/metrics`)
- **MCP server (stdio & Streamable HTTP; core install, optional `[mcp]` SDK extra):** `sable-mcp --domain tpa_examination --suite processing_integrity --variant MESSY` or `sable-mcp serve --port 8791 --token-file /tmp/mcp-token`
- **Deployment:** [Dockerfile](environments/enterprise/Dockerfile) · [docker-compose.enterprise.yml](docker-compose.enterprise.yml) · [Helm chart](deploy/helm/sable-harbor/)

See [environments/enterprise/README.md](environments/enterprise/README.md) for full contracts, CLI flags, and baseline training scripts.

---

## Environments (`sable-harbor-env` v1.0.0)

| Environment | What the agent does | Key mechanics | CLI |
|---|---|---|---|
| **Accounting workflows** (`company-world-1`) | Close 5 linked accounting cycles (`procure_to_pay`, `freight_to_cash`, `revenue_cutoff`, `treasury_close`, `company_close`) | Role locks, delayed supporting docs, integer-cent ledger invariants | `sable-company` |
| **Seven-business operations** (`whole-company-world-4`) | Operate 7 businesses across 1–12 months under shared cash, IT capacity, and supply contention | 40 actions, multi-objective reward vector, optional 5-seat MARL & unmasked modes | `sable-world` |
| **Operations + strategy** (`unified-company-world-3`) | Balance monthly operating cash against capital projects, covenants, and regulatory shocks | Procedural scenario generator (`train`/`validation`/`test`/`stress`/`ood`), `fork_unified()` | `sable-unified` |
| **TPA / SOC 1 & SOC 2 audits** (`tpa-suite-1`) | Request evidence, declare populations, sample, test controls, draft report, and issue an opinion | `CLEAN`/`MESSY` histories, `DELAYED`/`PARTIAL` client modes, dual-mode adversarial operator | `sable-tpa` |
| **Tool-Use & MCP** (`sable-tool-env-1`) | Drive any environment above via typed JSON-Schema tool calls | `snapshot()` / `fork(step)`, `reward_breakdown` & cost hooks, `/v5/batch/*`, `sable-mcp` stdio & Streamable HTTP, exact replay | `sable-mcp` |
| **RLVR, Evals & Safety** (v0.6.0) | GRPO branching, frontier/local LLM evals, prompt-injection tests, telemetry | `grpo_trl_adapter.py`, `frontier_eval_runner.py`, opt-in `adversarial.py` & `metrics.py` | `python` |

**Benchmarks & methodology:** [Environment card](environments/enterprise/benchmarks/ENVIRONMENT_CARD.md) · [Citable note](environments/enterprise/benchmarks/CITABLE_NOTE.md) · [Results table](environments/enterprise/benchmarks/RESULTS_TABLE.md) · [Capability matrix](environments/enterprise/benchmarks/capability-matrix.md) · [Evaluation guide](environments/enterprise/EVALUATION.md)

**Opt-in research studies:** [Progress-tie policy](environments/enterprise/results/unified-progress-v1/README.md) · [Pooled decision-state MC](environments/enterprise/results/unified-state-pool-v1/README.md) · [Cradle capture rule](environments/enterprise/results/whole-company-capture-v1/README.md) · [Optional-capital abstention](environments/enterprise/results/unified-capital-abstention-v1/README.md)

The private control plane (Alexandria) lives in a separate repository; see [environments/enterprise/ARCHITECTURE.md](environments/enterprise/ARCHITECTURE.md) for the public/private boundary.

---

<a id="explore-the-synthetic-company"></a>

## Explore the company archive

Alongside the simulator, this repo contains the fictional company's source-linked record library (operating models, accounting workpapers, legal agreements, org charts, facility maps, and separate CLEAN/MESSY audit histories). Browse it directly on GitHub without installing anything.

<a id="find-what-interests-you"></a>

| Area | Start here |
|---|---|
| **Archive home & wiki** | [Wiki home](docs/wiki/Home.md) · [All files](https://github.com/akaper275/SABLEHARBOR/wiki/Files) · [Businesses & people](docs/wiki/businesses/README.md) · [Source decisions](docs/wiki/Records-and-Decisions.md) · [Sources & formats](docs/reader/SOURCES_AND_FORMATS.md) |
| **Audit & accounting** | [Audit guide](docs/wiki/Audit.md) · [CLEAN/MESSY intake](docs/audit-suite/CLEAN_MESSY_INTAKE.md) · [Company source library](docs/audit-suite/company-records/README.md) |
| **Exercises & legal** | [Exercise index](docs/reader/exercises/README.md) · [Legal & transactions](docs/reader/transactions/README.md) · [Finance guide](docs/finance/READER_EXERCISES.md) |
| **Maps & facilities** | [Locations](docs/wiki/Locations.md) · [Maps and floor plans](geospatial/maps/facilities/ARTIFACT_INDEX.md) · [Facility atlas PDF](geospatial/maps/SABLE_HARBOR_Facility_Atlas_v0.2.0.pdf) · [US footprint overview](geospatial/maps/illustrated/us-operations-footprint.png) |
| **Models & data** | [Company models](enterprise/README.md) · [Industrial cases](industrial/README.md) · [Blackridge](blackridge/README.md) · [Database guide](db/README.md) |

[<img src="geospatial/facilities/visitor/v08/artifacts/visitor-map-v08.png" alt="Sacramento campus visitor map" width="760">](geospatial/facilities/visitor/v08/artifacts/visitor-map-v08.png)

---

## License & scope

- Software and public environment fixtures (`environments/enterprise/`): **Apache-2.0**.
- Fictional company records, artwork, and third-party materials: see [LICENSE.md](LICENSE.md).
- Everything in this repository is synthetic. Benchmark results measure performance on public synthetic tasks and do not claim transfer to real companies or live ERPs.
- [Contributing](CONTRIBUTING.md) · [Maintainer rules](MAINTAINERS.md) · [Security](SECURITY.md)
