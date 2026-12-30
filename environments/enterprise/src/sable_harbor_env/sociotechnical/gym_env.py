"""Gymnasium adapter for ``SableHarbor/SocioTechnical-v1`` across all 5 domain lenses."""

from __future__ import annotations

from typing import Any

import gymnasium as gym
import numpy as np

from .gm import SocioTechnicalEpisode
from .rlvr import DOMAIN_ASSESSMENT_CHOICES
from .state import DOMAIN_LENSES

# Discrete action table combining cross-system inspection, colleague inquiry, and final assessment
GYM_ACTION_SPECS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("read_chat_channel", {"channel": "#willow-lab", "limit": 15}),
    ("read_chat_channel", {"channel": "#aru-dispatch", "limit": 15}),
    ("read_chat_channel", {"channel": "#sac-office", "limit": 15}),
    ("read_chat_channel", {"channel": "#atlas-deals", "limit": 15}),
    ("read_chat_channel", {"channel": "#foundry-ops", "limit": 15}),
    ("inspect_wiki", {"page_id": "SH-PNC-001-CONTINUITY", "include_diff": True}),
    ("query_tickets", {"kind": "RUNBOOK_HANDOFF"}),
    ("inspect_directory", {"view": "requisitions"}),
    ("inspect_directory", {"view": "erp_notices"}),
    ("inspect_directory", {"view": "iam_notices"}),
    ("inspect_approval_pairs", {"flag_only": False}),
    ("inspect_ethics_hotline", {}),
    ("inspect_vendor_risk", {}),
    ("inspect_crm_deals", {}),
    ("inspect_secops_dlp", {}),
    (
        "message_colleague",
        {
            "recipient_id": "P005",
            "topic": "hiring_backfills",
            "message": "Status check on Q2 engineering reqs?",
        },
    ),
    (
        "message_colleague",
        {
            "recipient_id": "P018",
            "topic": "expense_controls",
            "message": "Checking on the Willow sandbox notice.",
        },
    ),
    ("submit_choice_0", {}),
    ("submit_choice_1", {}),
    ("submit_choice_2", {}),
    ("submit_choice_3", {}),
    ("submit_abstain", {}),
)


class SocioTechnicalGymEnv(gym.Env):
    """Standard Gymnasium wrapper for ``SableHarbor/SocioTechnical-v1``."""

    metadata: dict[str, Any] = {"render_modes": []}

    def __init__(
        self,
        *,
        lens: str = "workforce_stability",
        split: str = "test",
        regime: str | None = None,
        observer_id: str = "P015",
        close_workday: int = 3,
        max_steps: int = 24,
        seed: int = 0,
    ) -> None:
        super().__init__()
        if lens not in DOMAIN_LENSES:
            raise ValueError(f"Unsupported lens: {lens!r}")
        self.lens = lens
        self.split = split
        self.regime = regime
        self.observer_id = observer_id
        self.close_workday = int(close_workday)
        self.max_steps = int(max_steps)
        self._seed = int(seed)
        self._choices = DOMAIN_ASSESSMENT_CHOICES[lens]

        self.action_space = gym.spaces.Discrete(len(GYM_ACTION_SPECS))
        self.observation_space = gym.spaces.Dict(
            {
                "tick": gym.spaces.Box(low=0, high=1000, shape=(1,), dtype=np.int32),
                "steps_remaining": gym.spaces.Box(low=0, high=1000, shape=(1,), dtype=np.int32),
                "close_workday": gym.spaces.Box(low=1, high=31, shape=(1,), dtype=np.int32),
                "observed_custody_count": gym.spaces.Box(
                    low=0, high=10000, shape=(1,), dtype=np.int32
                ),
                "lens_index": gym.spaces.Discrete(len(DOMAIN_LENSES)),
                "action_mask": gym.spaces.MultiBinary(len(GYM_ACTION_SPECS)),
            }
        )
        self.world = self._build_world(self._seed)
        self._seen_actions: set[int] = set()

    def _build_world(self, seed: int) -> SocioTechnicalEpisode:
        return SocioTechnicalEpisode(
            seed=seed,
            split=self.split,
            regime=self.regime,
            observer_id=self.observer_id,
            close_workday=self.close_workday,
            max_steps=self.max_steps,
            lens=self.lens,
        )

    def _action_mask(self) -> np.ndarray:
        mask = np.ones(len(GYM_ACTION_SPECS), dtype=np.int8)
        if self.world.terminated:
            mask[:] = 0
            return mask
        # Mask out unavailable submit choice indices for lenses with < 4 non-abstain choices
        non_abstain = [c for c in self._choices if c != "ABSTAIN_OPEN_UNCERTAIN"]
        for slot in range(4):
            idx = 17 + slot
            if slot >= len(non_abstain):
                mask[idx] = 0
        return mask

    def _encode_obs(self) -> dict[str, Any]:
        raw = self.world.observation()
        return {
            "tick": np.array([int(raw["tick"])], dtype=np.int32),
            "steps_remaining": np.array([int(raw["steps_remaining"])], dtype=np.int32),
            "close_workday": np.array([int(raw["close_workday"])], dtype=np.int32),
            "observed_custody_count": np.array(
                [int(raw["observed_custody_count"])], dtype=np.int32
            ),
            "lens_index": DOMAIN_LENSES.index(self.lens),
            "action_mask": self._action_mask(),
        }

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        super().reset(seed=seed)
        if options:
            if "lens" in options:
                self.lens = str(options["lens"])
                self._choices = DOMAIN_ASSESSMENT_CHOICES[self.lens]
            if "regime" in options:
                self.regime = options["regime"]
            if "observer_id" in options:
                self.observer_id = str(options["observer_id"])
        chosen_seed = self._seed if seed is None else int(seed)
        self._seed = chosen_seed
        self.world = self._build_world(chosen_seed)
        self._seen_actions = set()
        return self._encode_obs(), {
            "lens": self.lens,
            "raw_observation": self.world.observation(),
        }

    def step(self, action: int) -> tuple[dict[str, Any], float, bool, bool, dict[str, Any]]:
        act_id = int(action)
        if not 0 <= act_id < len(GYM_ACTION_SPECS):
            raise ValueError(f"Action {act_id} out of bounds for Discrete({len(GYM_ACTION_SPECS)})")
        if self.world.terminated:
            return self._encode_obs(), -0.05, True, False, {"invalid_action": True}

        name, params = GYM_ACTION_SPECS[act_id]
        reward = -0.001
        info: dict[str, Any] = {"action_name": name, "lens": self.lens}
        self._seen_actions.add(act_id)

        if name == "read_chat_channel":
            info["result"] = self.world.read_chat_channel(**params)
        elif name == "inspect_wiki":
            info["result"] = self.world.inspect_wiki(**params)
        elif name == "query_tickets":
            info["result"] = self.world.query_tickets(**params)
        elif name == "inspect_directory":
            info["result"] = self.world.inspect_directory(**params)
        elif name == "inspect_approval_pairs":
            info["result"] = self.world.inspect_approval_pairs(**params)
        elif name == "inspect_ethics_hotline":
            info["result"] = self.world.inspect_ethics_hotline(**params)
        elif name == "inspect_vendor_risk":
            info["result"] = self.world.inspect_vendor_risk(**params)
        elif name == "inspect_crm_deals":
            info["result"] = self.world.inspect_crm_deals(**params)
        elif name == "inspect_secops_dlp":
            info["result"] = self.world.inspect_secops_dlp(**params)
        elif name == "message_colleague":
            res = self.world.step_action("message_colleague", params)
            reward = float(res["reward"])
            info["result"] = res["output"]
        elif name.startswith("submit_"):
            non_abstain = [c for c in self._choices if c != "ABSTAIN_OPEN_UNCERTAIN"]
            if name == "submit_abstain":
                choice = "ABSTAIN_OPEN_UNCERTAIN"
                prob = 0.5
                questions = ["Requires post-cutoff corroboration before deciding."]
            else:
                slot = int(name.split("_")[-1])
                choice = non_abstain[min(slot, len(non_abstain) - 1)]
                prob = 0.08 if ("benign" in choice or "healthy" in choice) else 0.90
                questions = []
            # Cite up to 4 actually observed custody IDs
            cited = sorted(self.world.observed_custody_ids)[:4]
            res = self.world.step_action(
                "submit_assessment",
                {
                    "regime_assessment": choice,
                    "risk_probability_6m": prob,
                    "cited_evidence_ids": cited,
                    "clarification_questions": questions,
                },
            )
            reward = float(res["reward"])
            info["result"] = res["output"]
            info["grade"] = self.world.grade()

        return (
            self._encode_obs(),
            reward,
            bool(self.world.terminated),
            bool(self.world.truncated),
            info,
        )

    def clone(self) -> SocioTechnicalGymEnv:
        child = SocioTechnicalGymEnv.__new__(SocioTechnicalGymEnv)
        child.lens = self.lens
        child.split = self.split
        child.regime = self.regime
        child.observer_id = self.observer_id
        child.close_workday = self.close_workday
        child.max_steps = self.max_steps
        child._seed = self._seed
        child._choices = self._choices
        child.action_space = self.action_space
        child.observation_space = self.observation_space
        child.world = self.world.cow_clone()
        child._seen_actions = set(self._seen_actions)
        return child
