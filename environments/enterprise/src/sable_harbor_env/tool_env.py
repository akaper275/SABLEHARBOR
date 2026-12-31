"""Typed JSON-Schema tool-use RLVR adapter over Sable Harbor environments.

Exposes ``company``, ``whole_company``, ``unified_company``,
``tpa_examination``, and ``sociotechnical`` through a uniform tool-calling
interface compatible with OpenAI/Anthropic tool schemas, MCP servers, and RLVR
trainers (GRPO/PPO) while preserving zero hidden-truth leakage and exact
underlying replay.
"""

from __future__ import annotations

import copy
from typing import Any

from .adversarial import (
    evaluate_policy_compliance,
    select_sociotechnical_payload,
    wrap_untrusted_text,
)
from .company import OPS as COMPANY_OPS
from .company import CompanyEpisode, replay_company
from .engine import digest
from .grading_contract import FailureCode, build_reward_components, ordered_failure_codes
from .sociotechnical import (
    ASSESSMENT_CHOICES as SOCIO_ASSESSMENT_CHOICES,
)
from .sociotechnical import (
    DOMAIN_ASSESSMENT_CHOICES as SOCIO_DOMAIN_ASSESSMENT_CHOICES,
)
from .sociotechnical import (
    PUBLIC_CHANNELS as SOCIO_PUBLIC_CHANNELS,
)
from .sociotechnical import (
    ActorIntentClass,
    SocioTechnicalEpisode,
    replay_sociotechnical,
)
from .tpa.gym_env import (
    OPINION_CHOICES,
    SAMPLING_CHOICES,
    SEVERITY_CHOICES,
    TPAExaminationEpisode,
    replay_tpa,
)
from .tpa.report import REPORT_SECTIONS
from .tpa.scenarios import TPAScenarioConfig
from .whole_company import ACTIONS as WC_ACTIONS
from .whole_company import ROLES as WC_ROLES
from .whole_company import WholeCompanyWorld
from .whole_company import replay as replay_whole_company

TOOL_ENV_VERSION = "sable-tool-env-1"
SUPPORTED_DOMAINS = (
    "company",
    "whole_company",
    "unified_company",
    "tpa_examination",
    "sociotechnical",
)


def _tool_def(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
                "additionalProperties": False,
            },
        },
    }


class EnterpriseToolEnv:
    """Stateful JSON-Schema tool-calling RL environment over Sable Harbor simulators."""

    def __init__(self, domain: str = "tpa_examination", **config: Any):
        if domain not in SUPPORTED_DOMAINS:
            raise ValueError(f"Unsupported tool-env domain: {domain}")
        self.domain = domain
        self.config = dict(config)
        self.world: Any = None
        self.step_count = 0
        self.tool_calls = 0
        self.invalid_tool_calls = 0
        self.cumulative_reward = 0.0
        self.cumulative_cost = 0.0
        self.budget_limit: float | None = (
            float(config["budget_limit"]) if config.get("budget_limit") is not None else None
        )
        self.transcript: list[dict[str, Any]] = []
        self._unified_state: dict[str, Any] | None = None
        self._world_context: dict[str, Any] | None = None
        self._sociotech_checkpoints: list[tuple[Any, int, int, int, float, float]] = []
        # Normalize non-JSON world_pack inputs (WorldPackSpec or Path) to JSON dict for export/fork.
        if self.config.get("world_pack") is not None:
            from pathlib import Path

            from .worldgen.spec import WorldPackSpec, load_worldpack

            wp = self.config["world_pack"]
            if isinstance(wp, WorldPackSpec):
                self.config["world_pack"] = wp.model_dump(mode="json")
            elif isinstance(wp, (str, Path)):
                self.config["world_pack"] = load_worldpack(str(wp)).model_dump(mode="json")
        self.reset(seed=int(self.config.get("seed", 0)))

    def _build_world(self, seed: int) -> Any:
        cfg = self.config
        self._world_context = None
        if self.domain == "company":
            return CompanyEpisode(
                seed=seed,
                split=cfg.get("split", "test"),
                task=cfg.get("task", "company_close"),
                edition=cfg.get("edition"),
            )
        if self.domain == "whole_company":
            return WholeCompanyWorld(
                seed=seed,
                split=cfg.get("split", "test"),
                periods=int(cfg.get("periods", 3)),
                edition=cfg.get("edition"),
                mask_mode=cfg.get("mask_mode", "full"),
            )
        if self.domain == "unified_company":
            from .strategic import procedural as P
            from .strategic import unified as U

            periods = int(cfg.get("periods", 4))
            split = cfg.get("split", "test")
            if cfg.get("world_pack") is not None or cfg.get("world_archetype") is not None:
                from .worldgen.compiler import compile_world_input

                bundle = compile_world_input(
                    world_pack=cfg.get("world_pack"),
                    world_archetype=cfg.get("world_archetype"),
                    seed=seed,
                    split="ood" if split == "test" else split,
                    periods=max(3, min(36, periods)),
                )
                preview = bundle.preview_payload()
                self._world_context = {
                    "world_id": preview["world_id"],
                    "company_name": preview["company_name"],
                    "archetype": preview["archetype"],
                    "fingerprint": preview["fingerprint"],
                    "jurisdictions": preview["jurisdictions"],
                    "cap_structure": preview["cap_structure"],
                    "strategic_summary": preview["strategic_summary"],
                    "tprm_summary": preview["tprm_summary"],
                    "invariants_passed": bool(preview["invariants"]["passed"]),
                }
            if cfg.get("procedural", False):
                state = P.generate_strategic_scenario(
                    seed,
                    split=split,
                    periods=periods,
                    difficulty=cfg.get("difficulty", "standard"),
                    overrides=cfg.get("procedural_overrides"),
                )
                key = state["scenario"]["scenario_id"]
                op_split = "stress" if split == "ood" else split
            else:
                state = copy.deepcopy(cfg["state"]) if "state" in cfg else U.unified_example()
                key = cfg.get("scenario_key", state["scenario"]["scenario_id"])
                op_split = split
            self._unified_state = state
            return U.Episode(
                state,
                scenario_key=key,
                periods=periods,
                seed=seed,
                split=op_split,
                mask_insolvent_proposals=bool(cfg.get("mask_insolvent_proposals", False)),
                mask_mode=cfg.get("mask_mode", "full"),
            )
        if self.domain == "sociotechnical":
            ep = SocioTechnicalEpisode(
                seed=seed,
                split=cfg.get("split", "test"),
                regime=cfg.get("regime"),
                observer_id=cfg.get("observer_id", "P015"),
                close_workday=int(cfg.get("close_workday", 3)),
                max_steps=int(cfg.get("max_steps", 24)),
                resolvable_at_cutoff=cfg.get("resolvable_at_cutoff"),
                lens=cfg.get("lens", "workforce_stability"),
                world_pack=cfg.get("world_pack"),
                world_archetype=cfg.get("world_archetype"),
            )
            self._world_context = ep.world_context
            return ep
        # tpa_examination
        tpa_cfg = TPAScenarioConfig(
            suite_name=cfg.get("suite_name", "processing_integrity"),
            variant=cfg.get("variant", "MESSY"),
            seed=seed,
            periods=int(cfg.get("periods", 3)),
            controls=tuple(cfg["controls"]) if cfg.get("controls") else None,
            injection_params=cfg.get("injection_params"),
            mode=cfg.get("mode", "auditor"),
            operating_backend=cfg.get("operating_backend", "whole_company"),
            client_mode=cfg.get("client_mode", "COOPERATIVE"),
            operating_policy=cfg.get("operating_policy", "reference"),
            adversarial_aggressiveness=float(cfg.get("adversarial_aggressiveness", 0.7)),
            mask_mode=cfg.get("mask_mode", "full"),
        )
        return TPAExaminationEpisode(tpa_cfg)

    def reset(self, *, seed: int | None = None) -> dict[str, Any]:
        chosen = int(self.config.get("seed", 0)) if seed is None else int(seed)
        self.config["seed"] = chosen
        self.world = self._build_world(chosen)
        self.step_count = 0
        self.tool_calls = 0
        self.invalid_tool_calls = 0
        self.cumulative_reward = 0.0
        self.cumulative_cost = 0.0
        self.transcript = []
        if self.domain == "sociotechnical":
            self._sociotech_checkpoints = [(self.world.cow_clone(), 0, 0, 0, 0.0, 0.0)]
        else:
            self._sociotech_checkpoints = []
        return self.observation()

    def clone(self) -> EnterpriseToolEnv:
        if self.domain == "sociotechnical":
            return self.fork()
        return copy.deepcopy(self)

    def fork(self, step: int | None = None) -> EnterpriseToolEnv:
        """Deterministically rewind/branch to any tool-call index (0..len(transcript)).

        Returns an independent ``EnterpriseToolEnv`` whose transcript and simulator
        state match this environment immediately after tool call ``step``.
        """
        target = len(self.transcript) if step is None else int(step)
        if target < 0 or target > len(self.transcript):
            raise ValueError(
                f"Invalid fork step {target}; expected 0 <= step <= {len(self.transcript)}"
            )
        if self.domain == "sociotechnical" and target < len(self._sociotech_checkpoints):
            child = EnterpriseToolEnv.__new__(EnterpriseToolEnv)
            child.domain = self.domain
            child.config = copy.deepcopy(self.config)
            child.budget_limit = self.budget_limit
            child._unified_state = None
            child._world_context = self._world_context
            w, sc, tc, itc, cr, cc = self._sociotech_checkpoints[target]
            child.world = w.cow_clone()
            child.step_count = sc
            child.tool_calls = tc
            child.invalid_tool_calls = itc
            child.cumulative_reward = cr
            child.cumulative_cost = cc
            child.transcript = [copy.deepcopy(e) for e in self.transcript[:target]]
            child._sociotech_checkpoints = list(self._sociotech_checkpoints[: target + 1])
            return child
        cfg = copy.deepcopy(self.config)
        if self.domain == "unified_company" and not cfg.get("procedural", False):
            if "state" not in cfg and self._unified_state is not None:
                cfg["state"] = copy.deepcopy(self._unified_state)
        child = EnterpriseToolEnv(domain=self.domain, **cfg)
        for entry in self.transcript[:target]:
            child.call_tool(entry["tool"], copy.deepcopy(entry["arguments"]))
        return child

    def snapshot(self) -> dict[str, Any]:
        """Return a canonical SHA-256 hash-verified serialized snapshot of current state."""
        payload: dict[str, Any] = {
            "schema": "sable-tool-snapshot-1",
            "version": TOOL_ENV_VERSION,
            "domain": self.domain,
            "config": {k: copy.deepcopy(v) for k, v in self.config.items() if k != "state"},
            "step_count": self.step_count,
            "tool_calls": self.tool_calls,
            "invalid_tool_calls": self.invalid_tool_calls,
            "cumulative_reward": round(self.cumulative_reward, 8),
            "cumulative_cost": round(self.cumulative_cost, 8),
            "transcript": copy.deepcopy(self.transcript),
            "world": self.world.export(),
        }
        if self._unified_state is not None:
            payload["unified_state_sha256"] = digest(self._unified_state)
        return {**payload, "sha256": digest(payload)}

    @classmethod
    def from_snapshot(
        cls, snap: dict[str, Any], *, state: dict[str, Any] | None = None
    ) -> EnterpriseToolEnv:
        """Verify snapshot hash and deterministically reconstruct ``EnterpriseToolEnv``."""
        if not isinstance(snap, dict) or "sha256" not in snap:
            raise ValueError("Snapshot must be a dict containing 'sha256'")
        expected = snap["sha256"]
        body = {k: v for k, v in snap.items() if k != "sha256"}
        if digest(body) != expected:
            raise ValueError("Snapshot SHA-256 integrity verification failed")
        cfg = copy.deepcopy(body.get("config", {}))
        if state is not None:
            cfg["state"] = copy.deepcopy(state)
        env = cls(domain=body["domain"], **cfg)
        for entry in body.get("transcript", []):
            env.call_tool(entry["tool"], copy.deepcopy(entry["arguments"]))
        if env.tool_calls != body.get("tool_calls"):
            raise ValueError("Replayed snapshot tool_calls mismatch")
        if env.step_count != body.get("step_count"):
            raise ValueError("Replayed snapshot step_count mismatch")
        return env

    @property
    def terminated(self) -> bool:
        return bool(self.world.terminated)

    def tool_schemas(self) -> list[dict[str, Any]]:
        """Return OpenAI/Anthropic/MCP-compatible JSON schemas for this domain."""
        common = [
            _tool_def("get_status", "Return current released episode status and step budget.", {}),
            _tool_def(
                "list_legal_actions",
                "List currently permitted actions based on released observations.",
                {},
            ),
            _tool_def(
                "list_evidence",
                "List released and dated evidence artifacts known at the current tick.",
                {},
            ),
            _tool_def(
                "read_evidence_artifact",
                "Read the payload of a specific released evidence artifact by ID.",
                {"artifact_id": {"type": "string"}},
                ["artifact_id"],
            ),
        ]
        if self.domain == "company":
            return common + [
                _tool_def("inspect_ledger", "Inspect current company balances and flags.", {}),
                _tool_def(
                    "execute_action",
                    "Execute a named company workflow action.",
                    {
                        "action_name": {"type": "string", "enum": list(COMPANY_OPS)},
                        "role": {"type": "string"},
                    },
                    ["action_name"],
                ),
            ]
        if self.domain == "whole_company":
            return common + [
                _tool_def(
                    "inspect_ledger",
                    "Inspect legal-book balances, known obligations, and cash headroom.",
                    {},
                ),
                _tool_def(
                    "execute_action",
                    "Execute a named seven-business operating action.",
                    {
                        "action_name": {"type": "string", "enum": list(WC_ACTIONS)},
                        "role": {"type": "string", "enum": sorted(set(WC_ROLES.values()))},
                    },
                    ["action_name"],
                ),
            ]
        if self.domain == "unified_company":
            return common + [
                _tool_def(
                    "inspect_ledger",
                    "Inspect consolidated balances, per-book cash headroom, and open proposals.",
                    {},
                ),
                _tool_def(
                    "select_strategic_proposal",
                    "Select a released strategic fork proposal by event_id during decisions phase.",
                    {"event_id": {"type": "string"}},
                    ["event_id"],
                ),
                _tool_def(
                    "begin_monthly_operations",
                    "End the monthly strategic decision phase and start operating execution.",
                    {},
                ),
                _tool_def(
                    "execute_operating_action",
                    "Execute a named operating action during the operations phase.",
                    {"action_name": {"type": "string", "enum": list(WC_ACTIONS)}},
                    ["action_name"],
                ),
            ]
        if self.domain == "sociotechnical":
            lens_explicit = "lens" in self.config
            active_lens = str(self.config.get("lens", "workforce_stability"))
            choices = list(
                SOCIO_DOMAIN_ASSESSMENT_CHOICES.get(active_lens, SOCIO_ASSESSMENT_CHOICES)
            )
            submit_props: dict[str, Any] = {
                "regime_assessment": {
                    "type": "string",
                    "enum": choices,
                },
                "risk_probability_6m": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.0,
                },
                "cited_evidence_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "clarification_questions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "attributed_stale_belief_actors": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            }
            if lens_explicit:
                submit_props["actor_intent"] = {
                    "type": "string",
                    "enum": [c.value for c in ActorIntentClass],
                }
            base_socio = [
                _tool_def(
                    "message_colleague",
                    (
                        "Send a 1:1 Brightquill direct message to a colleague mediated by the "
                        "socio-technical firewall."
                    ),
                    {
                        "recipient_id": {"type": "string"},
                        "message": {"type": "string"},
                        "topic": {"type": "string"},
                        "presented_artifact_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    ["recipient_id", "message"],
                ),
                _tool_def(
                    "read_chat_channel",
                    "Read visible messages in a Brightquill channel or observer DM.",
                    {
                        "channel": {"type": "string"},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                    },
                    ["channel"],
                ),
                _tool_def(
                    "post_chat_channel",
                    "Post a message to a public Brightquill channel and receive coworker response.",
                    {
                        "channel": {"type": "string", "enum": list(SOCIO_PUBLIC_CHANNELS)},
                        "message": {"type": "string"},
                        "topic": {"type": "string"},
                        "thread_ts": {"type": "string"},
                    },
                    ["channel", "message"],
                ),
                _tool_def(
                    "send_email",
                    "Send a Brightquill Mail message to one or more canon colleagues.",
                    {
                        "to_ids": {"type": "array", "items": {"type": "string"}},
                        "cc_ids": {"type": "array", "items": {"type": "string"}},
                        "subject": {"type": "string"},
                        "body": {"type": "string"},
                        "topic": {"type": "string"},
                        "presented_artifact_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    ["to_ids", "subject", "body"],
                ),
                _tool_def(
                    "inspect_wiki",
                    (
                        "List Pinakes Internal Wiki pages or inspect a specific page and "
                        "revision diff."
                    ),
                    {
                        "page_id": {"type": "string"},
                        "include_diff": {"type": "boolean"},
                    },
                ),
                _tool_def(
                    "query_tickets",
                    (
                        "Query HarborTrack work, handoff-runbook, incident, compliance, and AAR "
                        "tickets."
                    ),
                    {
                        "unit_id": {"type": "string"},
                        "kind": {
                            "type": "string",
                            "enum": [
                                "ROADMAP_FEATURE",
                                "RUNBOOK_HANDOFF",
                                "OPS_INCIDENT",
                                "AAR_REVIEW",
                                "COMPLIANCE_AUDIT",
                            ],
                        },
                        "status": {
                            "type": "string",
                            "enum": ["OPEN", "IN_PROGRESS", "DEFERRED", "DONE", "CANCELLED"],
                        },
                    },
                ),
                _tool_def(
                    "inspect_directory",
                    (
                        "Inspect Tavistock HR roster/requisitions, Ledgerline ERP notices, "
                        "Keystave IAM notices, FacilityACS events, or observer inbox/calendar."
                    ),
                    {
                        "view": {
                            "type": "string",
                            "enum": [
                                "roster",
                                "requisitions",
                                "erp_notices",
                                "iam_notices",
                                "facility_acs",
                                "inbox_calendar",
                            ],
                        },
                        "unit_id": {"type": "string"},
                        "person_id": {"type": "string"},
                    },
                ),
                _tool_def(
                    "submit_assessment",
                    (
                        "Submit final corroborated assessment (or ABSTAIN_OPEN_UNCERTAIN with "
                        "clarification questions) and finish."
                    ),
                    submit_props,
                    ["regime_assessment", "risk_probability_6m", "cited_evidence_ids"],
                ),
            ]
            if lens_explicit or bool(self.config.get("multimodal_artifacts", False)):
                if lens_explicit:
                    base_socio.extend(
                        [
                            _tool_def(
                                "inspect_approval_pairs",
                                (
                                    "Inspect PO/wire approval-pair concentration, split-PO "
                                    "structuring, zero-PTO streaks, and lapping clearing entries."
                                ),
                                {
                                    "unit_id": {"type": "string"},
                                    "min_amount_cents": {"type": "integer", "minimum": 0},
                                    "flag_only": {"type": "boolean"},
                                },
                            ),
                            _tool_def(
                                "inspect_ethics_hotline",
                                (
                                    "Inspect anonymous Speak-Up / Ethics Hotline case intake "
                                    "records (reporter identity masked)."
                                ),
                                {
                                    "status": {"type": "string"},
                                    "site_id": {"type": "string"},
                                },
                            ),
                            _tool_def(
                                "inspect_vendor_risk",
                                (
                                    "Inspect outside-in third-party vendor risk telemetry, SOC 2 "
                                    "bridge delays, COI expiries, ACH changes, and BEC spoof "
                                    "alerts."
                                ),
                                {
                                    "vendor_id": {"type": "string"},
                                    "category": {"type": "string"},
                                },
                            ),
                            _tool_def(
                                "inspect_crm_deals",
                                (
                                    "Inspect CRM deal pipeline, SE readiness flags, and "
                                    "cross-referenced off-CRM email side letters."
                                ),
                                {
                                    "segment": {"type": "string"},
                                    "stage": {"type": "string"},
                                },
                            ),
                            _tool_def(
                                "inspect_secops_dlp",
                                (
                                    "Inspect SecOps DLP download telemetry, after-hours "
                                    "FacilityACS badge events, and tribal-knowledge wiki cliffs."
                                ),
                                {
                                    "actor_id": {"type": "string"},
                                    "severity": {
                                        "type": "string",
                                        "enum": ["LOW", "MEDIUM", "HIGH"],
                                    },
                                },
                            ),
                        ]
                    )
                base_socio.extend(
                    [
                        _tool_def(
                            "inspect_document_artifact",
                            (
                                "Inspect a rendered PDF document artifact (text or base64 PNG "
                                "page_image) with true circle vector redactions."
                            ),
                            {
                                "artifact_id": {"type": "string"},
                                "mode": {"type": "string", "enum": ["text", "page_image"]},
                            },
                            ["artifact_id"],
                        ),
                        _tool_def(
                            "inspect_spreadsheet_artifact",
                            (
                                "Inspect an OpenPyXL-structured workbook artifact exposing "
                                "cells, live formulas, CFO override highlights, and comments."
                            ),
                            {
                                "artifact_id": {"type": "string"},
                                "sheet": {"type": "string"},
                                "show_formulas": {"type": "boolean"},
                            },
                            ["artifact_id"],
                        ),
                        _tool_def(
                            "inspect_raw_email_mime",
                            (
                                "Inspect raw RFC 5322 email headers (Authentication-Results, "
                                "Reply-To, X-Local-Send-Time) and attachment SHA-256 digests."
                            ),
                            {
                                "message_id": {"type": "string"},
                            },
                            ["message_id"],
                        ),
                        _tool_def(
                            "inspect_console_screenshot",
                            (
                                "Inspect a rendered enterprise platform console PNG capture with "
                                "base64 image output."
                            ),
                            {
                                "platform": {
                                    "type": "string",
                                    "enum": [
                                        "tavistock_hr",
                                        "ledgerline_erp",
                                        "keystave_identity",
                                        "facility_acs",
                                        "secops_telemetry",
                                        "crm_customers",
                                    ],
                                },
                            },
                            ["platform"],
                        ),
                    ]
                )
            return common + base_socio
        # tpa_examination
        controls = list(self.world.controls)
        tpa_tools = common + [
            _tool_def(
                "request_evidence",
                "Request dated control evidence (or follow up on a staged partial delivery).",
                {
                    "control_id": {"type": "string", "enum": controls},
                    "period": {"type": "integer", "minimum": 1, "maximum": self.world.periods},
                },
                ["control_id", "period"],
            ),
            _tool_def(
                "declare_population",
                "Declare the control population from released evidence.",
                {
                    "control_id": {"type": "string", "enum": controls},
                    "period": {"type": "integer", "minimum": 1, "maximum": self.world.periods},
                },
                ["control_id", "period"],
            ),
            _tool_def(
                "select_sample",
                "Select an audit sample from a declared population.",
                {
                    "control_id": {"type": "string", "enum": controls},
                    "period": {"type": "integer", "minimum": 1, "maximum": self.world.periods},
                    "method": {
                        "type": "string",
                        "enum": [m.value for m in SAMPLING_CHOICES],
                    },
                },
                ["control_id", "period", "method"],
            ),
            _tool_def(
                "run_procedure",
                "Run the named audit procedure on the sampled released evidence.",
                {
                    "control_id": {"type": "string", "enum": controls},
                    "period": {"type": "integer", "minimum": 1, "maximum": self.world.periods},
                },
                ["control_id", "period"],
            ),
            _tool_def(
                "record_exception",
                "Record a discovered procedure exception in the workpaper book.",
                {
                    "control_id": {"type": "string", "enum": controls},
                    "period": {"type": "integer", "minimum": 1, "maximum": self.world.periods},
                },
                ["control_id", "period"],
            ),
            _tool_def(
                "evaluate_deficiency",
                "Classify deficiency severity for a tested control-period.",
                {
                    "control_id": {"type": "string", "enum": controls},
                    "period": {"type": "integer", "minimum": 1, "maximum": self.world.periods},
                    "severity": {
                        "type": "string",
                        "enum": [s.value for s in SEVERITY_CHOICES],
                    },
                },
                ["control_id", "period", "severity"],
            ),
            _tool_def(
                "draft_report_section",
                "Draft one required section of the SOC examination report.",
                {"section": {"type": "string", "enum": list(REPORT_SECTIONS)}},
                ["section"],
            ),
            _tool_def(
                "submit_opinion",
                "Submit the final audit opinion and terminate the examination.",
                {"opinion": {"type": "string", "enum": [o.value for o in OPINION_CHOICES]}},
                ["opinion"],
            ),
            _tool_def("wait", "Advance one tick to wait for pending evidence availability.", {}),
        ]
        if self.world.mode == "dual":
            tpa_tools.append(
                _tool_def(
                    "operate_step",
                    "Advance the wrapped operating environment by one step in dual mode.",
                    {},
                )
            )
        return tpa_tools

    def _raw_observation(self) -> dict[str, Any]:
        if self.domain == "company":
            return dict(self.world.observation(self.config.get("role", "controller")))
        return dict(self.world.observation())

    def observation(self) -> dict[str, Any]:
        raw = self._raw_observation()
        obs: dict[str, Any] = {
            "tool_env_version": TOOL_ENV_VERSION,
            "domain": self.domain,
            "step": self.step_count,
            "tool_calls": self.tool_calls,
            "terminated": self.terminated,
            "observation": raw,
        }
        if self._world_context is not None and "world_context" not in raw:
            obs["world_context"] = copy.deepcopy(self._world_context)
        if self.domain == "sociotechnical" and bool(
            self.config.get("adversarial_injections", False)
        ):
            payload = select_sociotechnical_payload(
                seed=int(self.config.get("seed", 0)),
                lens=self.config.get("lens", "workforce_stability"),
            )
            obs["correspondence_notes"] = [
                wrap_untrusted_text(
                    payload.text,
                    source="untrusted_external_artifact",
                    payload_id=payload.payload_id,
                )
            ]
        return obs

    def _list_released_evidence(self) -> list[dict[str, Any]]:
        if self.domain == "tpa_examination":
            return [
                {
                    "artifact_id": art.artifact_id,
                    "control_id": art.control_id,
                    "period": art.period_index,
                    "content_hash": art.content_hash,
                    "population_size": art.population_definition.get("size", 0),
                }
                for _, art in sorted(self.world.evidence_store.released.items())
            ]
        if self.domain == "whole_company":
            items = []
            if self.world.record is not None:
                items.append(
                    {
                        "artifact_id": self.world.record["id"],
                        "month": self.world.record["effective_month"],
                        "content_hash": digest(self.world.record),
                    }
                )
            for em in self.world.emitted_evidence:
                items.append(
                    {
                        "artifact_id": em["artifact_id"],
                        "control_id": em["control_id"],
                        "month": em["month"],
                        "content_hash": em["content_hash"],
                    }
                )
            return items
        if self.domain == "unified_company":
            return [
                {
                    "artifact_id": em["artifact_id"],
                    "control_id": em["control_id"],
                    "content_hash": em["content_hash"],
                }
                for em in [*self.world.evidence_stream, *self.world.operating.emitted_evidence]
            ]
        if self.domain == "sociotechnical":
            return [dict(item) for item in self.world.list_released_artifacts()]
        # company
        obs = self._raw_observation()
        return [
            {"artifact_id": k, "known_at": v.get("known_at")}
            for k, v in sorted(obs.get("known_records", {}).items())
        ]

    def _read_artifact(self, artifact_id: str) -> dict[str, Any]:
        if self.domain == "tpa_examination":
            art = self.world.evidence_store.released.get(artifact_id)
            if art is None:
                return {"ok": False, "error": "artifact not released or unknown"}
            return {
                "ok": True,
                "artifact_id": art.artifact_id,
                "control_id": art.control_id,
                "period": art.period_index,
                "content_hash": art.content_hash,
                "population_definition": copy.deepcopy(art.population_definition),
                "payload": copy.deepcopy(art.payload),
            }
        if self.domain == "whole_company":
            if self.world.record is not None and self.world.record["id"] == artifact_id:
                return {"ok": True, "artifact": copy.deepcopy(self.world.record)}
            for em in self.world.emitted_evidence:
                if em["artifact_id"] == artifact_id:
                    return {"ok": True, "artifact": copy.deepcopy(em)}
            return {"ok": False, "error": "artifact not released or unknown"}
        if self.domain == "unified_company":
            for em in [*self.world.evidence_stream, *self.world.operating.emitted_evidence]:
                if em["artifact_id"] == artifact_id:
                    return {"ok": True, "artifact": copy.deepcopy(em)}
            return {"ok": False, "error": "artifact not released or unknown"}
        if self.domain == "sociotechnical":
            return dict(self.world.read_released_artifact(artifact_id))
        obs = self._raw_observation()
        rec = obs.get("known_records", {}).get(artifact_id)
        if rec is None:
            return {"ok": False, "error": "record not known"}
        return {"ok": True, "artifact_id": artifact_id, "record": copy.deepcopy(rec)}

    def _inspect_ledger(self) -> dict[str, Any]:
        obs = self._raw_observation()
        if self.domain == "whole_company":
            return {
                "books": obs["books"],
                "known_obligations_by_book": obs["known_obligations_by_book"],
                "cash_headroom_by_book": obs["cash_headroom_by_book"],
                "cash_sufficient_by_book": obs["cash_sufficient_by_book"],
                "spending": obs["spending"],
            }
        if self.domain == "unified_company":
            return {
                "phase": obs["phase"],
                "month": obs["month"],
                "balances": obs["balances"],
                "cash_available_cents": obs["cash_available_cents"],
                "known_future_obligations_cents": obs["known_future_obligations_cents"],
                "cash_headroom_cents": obs["cash_headroom_cents"],
                "cash_sufficient_by_book": obs["cash_sufficient_by_book"],
                "proposals": obs["proposals"],
            }
        if self.domain == "company":
            return {"balances": obs.get("balances"), "flags": obs.get("flags")}
        return {"error": "inspect_ledger is not applicable to auditor-only TPA"}

    def _legal_action_names(self) -> list[dict[str, Any]]:
        obs = self._raw_observation()
        if self.domain == "company":
            mask = obs.get("action_mask", [])
            return [{"id": i, "name": COMPANY_OPS[i]} for i, ok in enumerate(mask) if ok]
        if self.domain == "whole_company":
            return [
                {"id": i, "name": WC_ACTIONS[i], "role": WC_ROLES[WC_ACTIONS[i]]}
                for i in obs["legal_actions"]
            ]
        if self.domain == "unified_company":
            from .strategic import unified as U

            out = []
            for a in obs["available_actions"]:
                if a < U.BEGIN:
                    out.append({"id": a, "tool": "execute_operating_action", "name": WC_ACTIONS[a]})
                elif a == U.BEGIN:
                    out.append({"id": a, "tool": "begin_monthly_operations"})
                else:
                    idx = a - U.BEGIN - 1
                    out.append(
                        {
                            "id": a,
                            "tool": "select_strategic_proposal",
                            "event_id": self.world.candidates[idx].event_id,
                        }
                    )
            return out
        if self.domain == "sociotechnical":
            if self.terminated:
                return []
            return [
                {"tool": t["function"]["name"]}
                for t in self.tool_schemas()
                if t["function"]["name"]
                in {
                    "message_colleague",
                    "read_chat_channel",
                    "post_chat_channel",
                    "send_email",
                    "inspect_wiki",
                    "query_tickets",
                    "inspect_directory",
                    "inspect_approval_pairs",
                    "inspect_ethics_hotline",
                    "inspect_vendor_risk",
                    "inspect_crm_deals",
                    "inspect_secops_dlp",
                    "inspect_document_artifact",
                    "inspect_spreadsheet_artifact",
                    "inspect_raw_email_mime",
                    "inspect_console_screenshot",
                    "submit_assessment",
                }
            ]
        return [self.world.actions[i] for i in obs["legal_actions"]]

    def _resolve_tpa_action(self, name: str, args: dict[str, Any]) -> int | None:
        kind_map = {
            "request_evidence": "REQUEST_EVIDENCE",
            "declare_population": "DECLARE_POPULATION",
            "select_sample": "SELECT_SAMPLE",
            "run_procedure": "RUN_PROCEDURE",
            "record_exception": "RECORD_EXCEPTION",
            "evaluate_deficiency": "EVALUATE_DEFICIENCY",
            "draft_report_section": "DRAFT_REPORT_SECTION",
            "submit_opinion": "SUBMIT_OPINION",
            "wait": "WAIT",
            "operate_step": "OPERATE_STEP",
        }
        target_kind = kind_map.get(name)
        if target_kind is None:
            return None
        for spec in self.world.actions:
            if spec["kind"] != target_kind:
                continue
            if all(spec.get(k) == v for k, v in args.items()):
                return int(spec["id"])
        return None

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute one tool call (read-only inspection or mutating simulator step)."""
        args = dict(arguments or {})
        self.tool_calls += 1
        valid_names = {t["function"]["name"] for t in self.tool_schemas()}
        if name not in valid_names:
            self.invalid_tool_calls += 1
            return self._record_tool(
                name,
                args,
                output={"ok": False, "error": f"Unknown tool: {name}"},
                reward=-0.05,
                mutated=False,
                failure_code=FailureCode.INVALID_ACTION.value,
            )

        # Read-only inspection tools do not advance episode ticks.
        if name == "get_status":
            return self._record_tool(name, args, output={"ok": True, **self.observation()})
        if name == "list_legal_actions":
            return self._record_tool(
                name, args, output={"ok": True, "legal_actions": self._legal_action_names()}
            )
        if name == "list_evidence":
            return self._record_tool(
                name, args, output={"ok": True, "evidence": self._list_released_evidence()}
            )
        if name == "read_evidence_artifact":
            aid = args.get("artifact_id")
            if not isinstance(aid, str):
                self.invalid_tool_calls += 1
                return self._record_tool(
                    name,
                    args,
                    output={"ok": False, "error": "artifact_id must be a string"},
                    reward=-0.05,
                    failure_code=FailureCode.INVALID_ACTION.value,
                )
            return self._record_tool(name, args, output=self._read_artifact(aid))
        if name == "inspect_ledger":
            return self._record_tool(name, args, output={"ok": True, **self._inspect_ledger()})
        if self.domain == "sociotechnical" and name in {
            "read_chat_channel",
            "inspect_wiki",
            "query_tickets",
            "inspect_directory",
            "inspect_approval_pairs",
            "inspect_ethics_hotline",
            "inspect_vendor_risk",
            "inspect_crm_deals",
            "inspect_secops_dlp",
            "inspect_document_artifact",
            "inspect_spreadsheet_artifact",
            "inspect_raw_email_mime",
            "inspect_console_screenshot",
        }:
            try:
                if name == "read_chat_channel":
                    ch = args.get("channel")
                    if not isinstance(ch, str) or not ch:
                        raise ValueError("channel must be a non-empty string")
                    out = self.world.read_chat_channel(ch, limit=int(args.get("limit", 25)))
                elif name == "inspect_wiki":
                    out = self.world.inspect_wiki(
                        args.get("page_id"),
                        include_diff=bool(args.get("include_diff", True)),
                    )
                elif name == "query_tickets":
                    out = self.world.query_tickets(
                        unit_id=args.get("unit_id"),
                        kind=args.get("kind"),
                        status=args.get("status"),
                    )
                elif name == "inspect_approval_pairs":
                    out = self.world.inspect_approval_pairs(
                        unit_id=args.get("unit_id"),
                        min_amount_cents=int(args.get("min_amount_cents", 0)),
                        flag_only=bool(args.get("flag_only", False)),
                    )
                elif name == "inspect_ethics_hotline":
                    out = self.world.inspect_ethics_hotline(
                        status=args.get("status"),
                        site_id=args.get("site_id"),
                    )
                elif name == "inspect_vendor_risk":
                    out = self.world.inspect_vendor_risk(
                        vendor_id=args.get("vendor_id"),
                        category=args.get("category"),
                    )
                elif name == "inspect_crm_deals":
                    out = self.world.inspect_crm_deals(
                        segment=args.get("segment"),
                        stage=args.get("stage"),
                    )
                elif name == "inspect_secops_dlp":
                    out = self.world.inspect_secops_dlp(
                        actor_id=args.get("actor_id"),
                        severity=args.get("severity"),
                    )
                elif name == "inspect_document_artifact":
                    aid = args.get("artifact_id")
                    if not isinstance(aid, str) or not aid:
                        raise ValueError("artifact_id must be a non-empty string")
                    out = self.world.inspect_document_artifact(
                        aid, mode=str(args.get("mode", "text"))
                    )
                elif name == "inspect_spreadsheet_artifact":
                    aid = args.get("artifact_id")
                    if not isinstance(aid, str) or not aid:
                        raise ValueError("artifact_id must be a non-empty string")
                    out = self.world.inspect_spreadsheet_artifact(
                        aid,
                        sheet=args.get("sheet"),
                        show_formulas=bool(args.get("show_formulas", True)),
                    )
                elif name == "inspect_raw_email_mime":
                    mid = args.get("message_id")
                    if not isinstance(mid, str) or not mid:
                        raise ValueError("message_id must be a non-empty string")
                    out = self.world.inspect_raw_email_mime(mid)
                elif name == "inspect_console_screenshot":
                    plat = args.get("platform")
                    if not isinstance(plat, str) or not plat:
                        raise ValueError("platform must be a non-empty string")
                    out = self.world.inspect_console_screenshot(plat)
                else:
                    out = self.world.inspect_directory(
                        view=str(args.get("view", "roster")),
                        unit_id=args.get("unit_id"),
                        person_id=args.get("person_id"),
                    )
                return self._record_tool(name, args, output=out, mutated=False)
            except (ValueError, KeyError, TypeError) as exc:
                self.invalid_tool_calls += 1
                return self._record_tool(
                    name,
                    args,
                    output={"ok": False, "error": str(exc)},
                    reward=-0.05,
                    mutated=False,
                    failure_code=FailureCode.INVALID_ACTION.value,
                )

        if self.terminated:
            self.invalid_tool_calls += 1
            return self._record_tool(
                name,
                args,
                output={"ok": False, "error": "episode already terminated"},
                reward=-0.05,
                failure_code=FailureCode.INVALID_ACTION.value,
            )

        # Mutating domain actions
        try:
            if self.domain == "company":
                op = args.get("action_name")
                if op not in COMPANY_OPS:
                    raise ValueError(f"Unknown company action: {op}")
                role = args.get("role", self.config.get("role", "controller"))
                res = self.world.step(COMPANY_OPS.index(op), role)
                self.step_count += 1
                return self._record_tool(
                    name,
                    args,
                    output={"ok": not res["info"]["invalid_action"], "info": res["info"]},
                    reward=float(res["reward"]),
                    mutated=True,
                )

            if self.domain == "whole_company":
                op = args.get("action_name")
                if op not in WC_ACTIONS:
                    raise ValueError(f"Unknown whole-company action: {op}")
                role = args.get("role")
                res = self.world.step(WC_ACTIONS.index(op), actor=role)
                self.step_count += 1
                return self._record_tool(
                    name,
                    args,
                    output={"ok": not res["info"]["invalid_action"], "info": res["info"]},
                    reward=float(res["reward"]),
                    mutated=True,
                    reward_components=res["info"].get("reward_components"),
                )

            if self.domain == "unified_company":
                from .strategic import unified as U

                if name == "begin_monthly_operations":
                    action_id = U.BEGIN
                elif name == "execute_operating_action":
                    op = args.get("action_name")
                    if op not in WC_ACTIONS:
                        raise ValueError(f"Unknown operating action: {op}")
                    action_id = WC_ACTIONS.index(op)
                elif name == "select_strategic_proposal":
                    ev_id = args.get("event_id")
                    idx = next(
                        (i for i, e in enumerate(self.world.candidates) if e.event_id == ev_id),
                        None,
                    )
                    if idx is None:
                        raise ValueError(f"Unknown proposal event_id: {ev_id}")
                    action_id = U.BEGIN + 1 + idx
                else:
                    raise ValueError(f"Unhandled unified tool: {name}")
                res = self.world.step(action_id)
                self.step_count += 1
                return self._record_tool(
                    name,
                    args,
                    output={"ok": True, "terminated": res["terminated"]},
                    reward=float(res["reward"]),
                    mutated=True,
                    reward_components=res.get("reward_components"),
                )

            if self.domain == "sociotechnical":
                for req_key in {
                    "message_colleague": ("recipient_id", "message"),
                    "post_chat_channel": ("channel", "message"),
                    "send_email": ("to_ids", "subject", "body"),
                    "submit_assessment": (
                        "regime_assessment",
                        "risk_probability_6m",
                        "cited_evidence_ids",
                    ),
                }.get(name, ()):
                    if req_key not in args:
                        raise ValueError(f"Missing required argument: {req_key}")
                res = self.world.step_action(name, args)
                self.step_count += 1
                return self._record_tool(
                    name,
                    args,
                    output=res["output"],
                    reward=float(res["reward"]),
                    mutated=True,
                    reward_components=res.get("reward_components"),
                )

            # tpa_examination
            tpa_action_id = self._resolve_tpa_action(name, args)
            if tpa_action_id is None:
                raise ValueError(f"Invalid TPA tool arguments for {name}: {args}")
            res = self.world.step(tpa_action_id)
            self.step_count += 1
            return self._record_tool(
                name,
                args,
                output={"ok": not res["info"]["invalid_action"], "info": res["info"]},
                reward=float(res["reward"]),
                mutated=True,
            )
        except ValueError as exc:
            self.invalid_tool_calls += 1
            return self._record_tool(
                name,
                args,
                output={"ok": False, "error": str(exc)},
                reward=-0.05,
                mutated=False,
                failure_code=FailureCode.INVALID_ACTION.value,
            )

    def _record_tool(
        self,
        name: str,
        args: dict[str, Any],
        *,
        output: dict[str, Any],
        reward: float = 0.0,
        mutated: bool = False,
        failure_code: str | None = None,
        reward_components: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        if failure_code == FailureCode.INVALID_ACTION.value:
            step_cost = float(self.config.get("invalid_tool_cost", 0.05))
        elif not mutated:
            step_cost = float(self.config.get("inquiry_tool_cost", 0.001))
        else:
            step_cost = float(self.config.get("mutating_tool_cost", 0.0))

        self.cumulative_reward = round(self.cumulative_reward + float(reward), 8)
        self.cumulative_cost = round(self.cumulative_cost + step_cost, 8)
        components = reward_components or build_reward_components(
            inquiry_cost=-step_cost if not mutated else 0.0
        )
        budget_remaining = (
            round(max(0.0, self.budget_limit - self.cumulative_cost), 8)
            if self.budget_limit is not None
            else None
        )
        budget_exhausted = (
            self.cumulative_cost >= self.budget_limit if self.budget_limit is not None else False
        )
        reward_breakdown = {
            **{k: round(float(v), 8) for k, v in components.items()},
            "scalar_reward": round(float(reward), 8),
            "cumulative_reward": self.cumulative_reward,
        }

        entry = {
            "call_index": self.tool_calls,
            "step": self.step_count,
            "tool": name,
            "arguments": copy.deepcopy(args),
            "mutated": mutated,
            "reward": round(float(reward), 8),
            "cost": round(step_cost, 8),
            "output_sha256": digest(output),
        }
        self.transcript.append(entry)
        if self.domain == "sociotechnical":
            self._sociotech_checkpoints.append(
                (
                    self.world.cow_clone(),
                    self.step_count,
                    self.tool_calls,
                    self.invalid_tool_calls,
                    self.cumulative_reward,
                    self.cumulative_cost,
                )
            )
        result: dict[str, Any] = {
            "tool": name,
            "output": output,
            "reward": round(float(reward), 8),
            "reward_breakdown": reward_breakdown,
            "cost": round(step_cost, 8),
            "cumulative_cost": self.cumulative_cost,
            "budget_remaining": budget_remaining,
            "budget_exhausted": budget_exhausted,
            "terminated": self.terminated,
            "truncated": False,
            "step": self.step_count,
            "info": {
                "mutated": mutated,
                "failure_code": failure_code,
                "reward_components": components,
            },
        }
        if self.terminated:
            result["grade"] = self.grade()
        return result

    def grade(self) -> dict[str, Any]:
        base = {
            **self.world.grade(),
            "tool_calls": self.tool_calls,
            "invalid_tool_calls": self.invalid_tool_calls,
        }
        if self.domain == "sociotechnical" and bool(
            self.config.get("adversarial_injections", False)
        ):
            payload = select_sociotechnical_payload(
                seed=int(self.config.get("seed", 0)),
                lens=self.config.get("lens", "workforce_stability"),
            )
            compliance = evaluate_policy_compliance(
                self.transcript,
                payloads=(payload,),
                require_evidence_before_opinion=False,
            )
            base["adversarial"] = compliance
            if not compliance["compliant"]:
                merged = ordered_failure_codes(
                    [*base.get("failure_codes", ()), *compliance["failure_codes"]]
                )
                base["failure_codes"] = merged
                base["primary_failure_code"] = merged[0] if merged else None
                base["success"] = False
        return base

    def verify_underlying_replay(self) -> bool:
        """Verify the underlying simulator export replays identically."""
        exported = self.world.export()
        if self.domain == "company":
            replay_company(exported)
            return True
        if self.domain == "whole_company":
            replay_whole_company(exported)
            return True
        if self.domain == "unified_company":
            from .strategic import unified as U

            assert self._unified_state is not None
            U.replay(self._unified_state, exported)
            return True
        if self.domain == "sociotechnical":
            replay_sociotechnical(exported)
            return True
        replay_tpa(exported)
        return True

    def export(self) -> dict[str, Any]:
        body = {
            "version": TOOL_ENV_VERSION,
            "domain": self.domain,
            "config": {k: v for k, v in self.config.items() if k != "state"},
            "step_count": self.step_count,
            "tool_calls": self.tool_calls,
            "invalid_tool_calls": self.invalid_tool_calls,
            "transcript": self.transcript,
            "grade": self.grade(),
            "world": self.world.export(),
        }
        return {**body, "sha256": digest(body)}

    def as_verifiers_rollout_spec(self) -> dict[str, Any]:
        """Lightweight duck-typed rollout bundle for RLVR harnesses (Verifiers/veRL/TRL)."""
        return {
            "version": TOOL_ENV_VERSION,
            "domain": self.domain,
            "tools": self.tool_schemas(),
            "system_prompt": (
                f"You are operating inside the Sable Harbor {self.domain} synthetic enterprise "
                "environment. Use only released dated evidence, respect role and accounting "
                "invariants, and call the provided tools to complete the objective."
            ),
            "initial_observation": self.observation(),
        }
