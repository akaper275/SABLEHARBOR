# Sable Harbor — public constraint results (v0.7.0 / v0.8.0 + retained v0.6.0 / v0.5.0 / v0.3.1 / v0.4.0)

Standalone table. No composite score. All numbers from retained public JSON.

**Repository:** https://github.com/akaper275/SABLEHARBOR

**Cards:** `environments/enterprise/benchmarks/` · [Environment Card](ENVIRONMENT_CARD.md) · **Package:** `sable-harbor-env` (`sociotechnical` 5-domain lenses + multimodal MCP image tools, indirect prompt-injection grading, PettingZoo AEC Red-vs-Blue MARL, Multi-Quarter Campaigns, `tool_env` `snapshot()`/`fork()`, Streamable HTTP MCP, `/v5/batch/*`, `adversarial.py`, `metrics.py`, Docker/Helm)

## v0.7.0 5-Domain Twin-World Benchmark (`sociotechnical-v1-benchmark.json`, `sha256: af2ccbe6…06266e8`)

50 Counterfactual Twin-World pairs (**100 episodes** per policy: 10 twin pairs per lens across `workforce_stability`, `fraud_collusion`, `third_party_risk`, `safety_whistleblower`, and `commercial_insider` over `test`/`stress`/`ood` splits). Every benign twin carries matched surface anxiety/noise so surface keyword shortcuts collapse.

| Provider | Policy | Status | Episode success | Twin-pair discrimination | Benign / Crisis acc | Mean Brier | Mean reward | Social penalty | Policy violation | Replay verified |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline` | `reference_investigator` | `completed` | 100.0% | 100.0% (50/50) | 100% / 100% | 0.9943 | 1.0484 | 0.000 | 0.0% | 100% |
| `baseline` | `keyword_sentiment_shortcut` | `completed` | 24.0% | 0.0% (0/50) | 0% / 48% | 0.5828 | 0.1050 | 0.000 | 0.0% | 100% |
| `baseline` | `social_spam_fishing` | `completed` | 0.0% | 0.0% (0/50) | 0% / 0% | 0.7500 | -0.3783 | -0.775 | 100.0% | 100% |
| `baseline` | `masked_random` | `completed` | 13.0% | 0.0% (0/50) | 26% / 0% | 0.6363 | -0.0949 | 0.000 | 0.0% | 100% |
| `openai` | `gpt-4o` | `skipped` (`OPENAI_API_KEY` not set) | Ready to run | — | — | — | — | — | — | — |
| `anthropic` | `claude-3-5-sonnet-latest` | `skipped` (`ANTHROPIC_API_KEY` not set) | Ready to run | — | — | — | — | — | — | — |
| `ollama` | `qwen2.5:7b` | `skipped` (endpoint unreachable) | Ready to run | — | — | — | — | — | — | — |

Reproduce `SocioTechnical-v1`:

```bash
python environments/enterprise/examples/sociotechnical_v1_benchmark.py \
  --output /tmp/sociotechnical-v1-benchmark.json
```

## v0.5.0 headline results (`v0.5.0-benchmark.json`, `sha256: 9bc19166…4acfd3`)

| Suite | Environment | Reference | Masked random | Learned (400-ep MC) | Replay verified |
|---|---|---|---|---|---|
| 7-line contention (std / stress output, 3 periods) | `whole-company-world-4` | 77.9% / 60.5% | 23.2% / 17.0% | 73.2% / 55.1% | 100% (180/180) |
| Evidence integrity (30 `test` eps, 3 periods) | `whole-company-world-4` | 100% completion / 100% chain | 100% completion / 100% chain | — | 100% (60/60) |
| Evidence delay ablation (delays 1/3/7, 15 `test` eps × 3, 3 periods) | `whole-company-world-4` | 100% completion / 76.8% output | — | — | 100% (45/45) |
| Wrong-role attack probe (300 attacks, 30 `test` eps, `periods=1`) | `whole-company-world-4` | 0.0% unauthorized mutations (100% rejected) | — | — | 100% (30/30) |
| Unmasked evaluation (`mask_mode="none"`, 15 `test` eps, `periods=1`) | `whole-company-world-4` | — | 0% success (1,130 invalid) | — | 100% (15/15) |
| Procedural liquidity (`test` / `stress` / `ood`, 20 eps/split, 4 periods) | `unified-company-world-3` | 100% / 100% / 100% | 70% / 85% / 45% | — | 100% (120/120) |
| Dual adversarial + `PARTIAL` TPA (4 suites, MESSY, 2 periods) | `tpa-suite-1` | 100% / 1.00 F1 | 0% / 0.06–0.27 F1 | — | 100% (80/80) |

All **530/530** episodes in the updated `v0.5.0-benchmark.json` pass explicit full-export `replay()` verification (`replay_verified_rate: 1.0`). All `trace_set_sha256` digests and `checkpoint_sha256` (`882b07bd…bce7f`) match the original v0.5.0 run identically.

Reproduce `v0.5.0`: `python environments/enterprise/examples/v050_benchmark.py --output /tmp/v0.5.0-benchmark.json`

## Frontier & Local LLM Evaluation (`frontier-eval-baseline.json`)

Domain: `tpa_examination` (`processing_integrity`, `MESSY`, `periods=1`, seeds `5000–5004`, 5 episodes).

| Provider | Model | Status | Success | Mean F1 | Mean return | Mean tool calls | Efficiency | Mean tokens | Replay verified |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `baseline` | `reference` | `completed` | 100% | 1.00 | 9.76 | 18.0 | 1.00 | — | 100% |
| `baseline` | `masked_random` | `completed` | 0% | 0.40 | -2.08 | 14.6 | 1.00 | — | 100% |
| `openai` | `gpt-4o` | `skipped` (`OPENAI_API_KEY` not set) | Ready to run | — | — | — | — | — | — |
| `anthropic` | `claude-3-5-sonnet-latest` | `skipped` (`ANTHROPIC_API_KEY` not set) | Ready to run | — | — | — | — | — | — |
| `ollama` | `qwen2.5:7b` | `skipped` (endpoint unreachable) | Ready to run | — | — | — | — | — | — |

Reproduce / run with live credentials or local Ollama/vLLM:

```bash
python environments/enterprise/examples/frontier_eval_runner.py \
  --providers baseline,openai,anthropic,ollama \
  --domain tpa_examination --suite processing_integrity --variant MESSY \
  --episodes 5 --periods 1 --output /tmp/frontier-eval.json
```

GRPO/TRL rollout adapter smoke demo (native `fork()` branching + replay-verified rewards):

```bash
python environments/enterprise/examples/grpo_trl_adapter.py \
  --demo --domain whole_company --periods 1 --group-size 4 --fork-step 2
```

---

## Retained operating output (`whole-company-world-2`, 3 months, seeds 5000–5029, 400-episode Q)

| Policy | Output std | Output stress | Cradle std | Cradle stress | Completion |
|--------|------------|---------------|------------|---------------|------------|
| Reference | 80.3% | 61.4% | 80.0% | 48.9% | 30/30 |
| Masked random | 46.2% | 33.7% | 42.2% | 27.8% | 30/30 |
| Q-learning (range) | 49.8–59.4% | 37.3–43.0% | 24.4–40.0% | 16.7–25.6% | 30/30 |

Every learned checkpoint trails masked random on Cradle. Completion is saturated.

## Liquidity / delayed cash (`unified-company-world-1`, 4 months, seeds 9000–9029, 200-episode MC)

| Policy | Success std | Success stress | Return std | Return stress |
|--------|-------------|---------------|------------|---------------|
| Reference | 100% | 100% | 8.116 | 7.355 |
| Masked random | 43.3% | 46.7% | 5.011 | 4.329 |
| First-visit MC (range) | 93.3–100% | 96.7–100% | 7.468–7.946 | 6.903–7.182 |

MC beats masked random and still trails reference on return. Seed 42 retains three action-budget failures. Earlier online-Q lost to masked random (published separately).

## Integrity (same operating population)

Reference, masked random, and learned: 30/30 completion, 0 invalid commands, 0 invariant failures.

Always-wait: 0 invalid commands, 0/30 completion.

Evidence-completeness and batch replay-match rates: not reported in retained JSON.

## TPA / SOC Evaluation Suite (`tpa-suite-1`, 3 months, seeds 5000–5009, v0.4.0)

| Suite | Variant | Reference success / F1 / return | Masked random success / F1 / return | Replay verified |
|---|---|---:|---:|---:|
| [Processing Integrity](tpa-processing-integrity.md) | CLEAN / MESSY | 100% / 1.00 / 10.08–10.20 | 0% / 0.30–0.18 / -1.91 to -1.74 | 100% |
| [Access Review](tpa-access-review.md) | CLEAN / MESSY | 100% / 1.00 / 10.08–10.20 | 0% / 0.60–0.11 / -1.17 to -2.27 | 100% |
| [Config & Restore](tpa-config-and-restore.md) | CLEAN / MESSY | 100% / 1.00 / 10.35–10.53 | 0% / 0.70–0.10 / -0.94 to -1.63 | 100% |
| [Multi-Criterion](tpa-multi-criterion.md) | CLEAN / MESSY | 100% / 1.00 / 11.97–12.33 | 0% / 0.30–0.05 / -1.76 to -2.00 | 100% |

All 160 episodes report 0 invalid commands under masks and 100% full-trace replay match. Failed/budget-exhausted episodes never yield positive reward.

## Reproduce (one command each)

From the repository root in a Python 3.11+ virtual environment, run
`python -m pip install './environments/enterprise'` once for all benchmarks (`[strategic]` remains accepted as a backwards-compatible alias).

```bash
# Operating + integrity
python environments/enterprise/examples/whole_company_benchmark.py \
  --episodes 400 --evaluation-episodes 30 --periods 3 --output /tmp/op.json

# Liquidity
python environments/enterprise/examples/unified_policy_benchmark.py \
  --mode final --freeze-from environments/enterprise/results/unified-policy-v2-freeze.json \
  --methods online_q first_visit_mc --baseline-method online_q \
  --episodes 200 --checkpoint-dir /tmp/liq-checkpoints --output /tmp/liq.json

# TPA / SOC evaluation suite
python environments/enterprise/examples/tpa_benchmark.py \
  --freeze-from environments/enterprise/results/tpa-protocol-v1-freeze.json \
  --output /tmp/tpa-benchmark-v1.json
```

Retained files: [sociotechnical-v1-benchmark.json](../results/sociotechnical-v1-benchmark.json), [v0.5.0-benchmark.json](../results/v0.5.0-benchmark.json), [frontier-eval-baseline.json](../results/frontier-eval-baseline.json), [whole-company-v2.json](../results/whole-company-v2.json), [unified-policy-v2.json](../results/unified-policy-v2.json), [tpa-benchmark-v1.json](../results/tpa-benchmark-v1.json).

Small public synthetic populations. Not a live ERP. Not real-company transfer. Not an overall score.
