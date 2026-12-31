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
- **Multi-agent (MARL; add `[marl]` for PettingZoo AEC):** `RolePartitionedWholeCompanyEnv` (5 role-scoped seats, SoD enforcement) and `AdversarialEnterpriseAECEnv` (Red-vs-Blue adversarial MARL)
- **HTTP server (`/v1`–`/v5`, `[server,postgres]`):** `sable-env serve --state /tmp/sable-state --port 8790 --enable-metrics --audit-log` (supports `/v5/batch/*`, full SQLite/PostgreSQL persistence across all 5 namespaces, live Prometheus `/metrics`, and structured JSON security audit logs)
- **MCP server (stdio & hardened Streamable HTTP):** `sable-mcp --domain sociotechnical --lens fraud_collusion --world-archetype regional_financial_services` or `sable-mcp serve --port 8791 --token-file /tmp/mcp-token` (enforces 32-char bearer tokens, body limits, `Origin`/`Host` DNS-rebinding guards, and audit logs)
- **Enterprise self-hosting:** [Dockerfile](environments/enterprise/Dockerfile) (digest-pinned, non-root) · [docker-compose.enterprise.yml](docker-compose.enterprise.yml) (Postgres + internal TLS) · [Helm chart](deploy/helm/sable-harbor/) (stateless Postgres HA default + `values-sqlite.yaml`) · [Security & CVD policy](SECURITY.md)

See [environments/enterprise/README.md](environments/enterprise/README.md) for full contracts, CLI flags, and baseline training scripts.

---

## Environments (`sable-harbor-env` v1.1.0)

| Environment | What the agent does | Key mechanics | CLI |
|---|---|---|---|
| **Accounting workflows** (`company-world-1`) | Close 5 linked accounting cycles (`procure_to_pay`, `freight_to_cash`, `revenue_cutoff`, `treasury_close`, `company_close`) | Role locks, delayed supporting docs, integer-cent ledger invariants | `sable-company` |
| **Seven-business operations** (`whole-company-world-4`) | Operate 7 businesses across 1–12 months under shared cash, IT capacity, and supply contention | 40 actions, multi-objective reward vector, optional 5-seat MARL & unmasked modes | `sable-world` |
| **Operations + strategy** (`unified-company-world-3`) | Balance monthly operating cash against capital projects, covenants, and regulatory shocks | Procedural scenario generator (`train`/`validation`/`test`/`stress`/`ood`), `world_pack` / `world_archetype` support, `fork_unified()` | `sable-unified` |
| **TPA / SOC 1 & SOC 2 audits** (`tpa-suite-1`) | Request evidence, declare populations, sample, test controls, draft report, and issue an opinion | `CLEAN`/`MESSY` histories, `DELAYED`/`PARTIAL` client modes, dual-mode adversarial operator | `sable-tpa` |
| **Socio-technical human & intranet layer** (`sociotechnical`) | Investigate fraud collusion, BEC wires, whistleblower tips, insider DLP, and workforce risk across chat, mail, wiki, ERP, IAM, HR, and ACS | Fraud Triangle, collusive SoD bypass, matched Honest-Sloppiness vs. Malice twin pairs, Red-vs-Blue MARL, `<1ms` CoW `fork()` | `sable-mcp` |
| **Procedural WorldGen** (`worldgen` / Enterprise MJCF) | Compile custom synthetic enterprises across 5 archetypes (`regional_financial_services`, `enterprise_b2b_saas`, `healthcare_life_sciences`, `regulated_infrastructure`, `sable_harbor_reference`) | US + `EU_GDPR` jurisdictions, cap structures, TPRM worlds, brand packs; pluggable directly into `EnterpriseToolEnv` & `sable-mcp` | `sable-worldgen` |
| **Tool-Use, MCP & Parallel RLVR** (`sable-tool-env-1`) | Drive any domain via typed JSON-Schema tool calls, MCP, or parallel worker pools | `snapshot()` / `fork(step)`, `ParallelToolEnvPool`, `/v5/batch/*`, hardened `sable-mcp`, `grpo_trl_adapter.py`, `frontier_eval_runner.py` | `sable-mcp` |
| **MRM Qualification Dossier** (`qualification.py`) | Compile replay-verified eval runs into audit-ready Model Risk Management packets | SHA-256-anchored JSON/Markdown/HTML dossiers mapped to SR 11-7, NIST AI RMF, SOC 2 TSC, and EU AI Act Art. 9/15 | `sable-qualify` |

**Benchmarks & methodology:** [Environment card](environments/enterprise/benchmarks/ENVIRONMENT_CARD.md) · [Citable note](environments/enterprise/benchmarks/CITABLE_NOTE.md) · [Results table](environments/enterprise/benchmarks/RESULTS_TABLE.md) · [Capability matrix](environments/enterprise/benchmarks/capability-matrix.md) · [Evaluation guide](environments/enterprise/EVALUATION.md)

**Opt-in research studies:** [Progress-tie policy](environments/enterprise/results/unified-progress-v1/README.md) · [Pooled decision-state MC](environments/enterprise/results/unified-state-pool-v1/README.md) · [Cradle capture rule](environments/enterprise/results/whole-company-capture-v1/README.md) · [Optional-capital abstention](environments/enterprise/results/unified-capital-abstention-v1/README.md)

The private control plane (Alexandria) lives in a separate repository; see [environments/enterprise/ARCHITECTURE.md](environments/enterprise/ARCHITECTURE.md) for the public/private boundary. The standalone `sable-harbor-env` wheel and GHCR container are 100% Apache-2.0 with zero reserved-archive dependencies (see [LICENSE.md](LICENSE.md)).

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
