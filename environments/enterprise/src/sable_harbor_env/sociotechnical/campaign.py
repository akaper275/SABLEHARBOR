"""Multi-quarter compounding institutional campaign engine (4–12 quarters).

Connects quarterly enterprise financial state (cash, covenant floor, EBITDA,
reviewer overload ``SUB_01``, safety hazard, control deficiencies) with live
per-quarter ``SocioTechnicalEpisode`` lenses so early mistakes compound across
later quarters:
- Missing a Q1 BEC wire drains real ``CASH`` and pushes Q3 covenant headroom negative;
- Ignoring a Q1 ``BST`` Speak-Up tip triggers a Q3 safety stop-work + OSHA/FRA fine;
- Unbuffered Q1 Wave-1 cuts trigger Q2 reviewer overload (``SUB_01``) + voluntary
  star flight -> forced Q4 Wave-2 restructuring;
- Blocking a Q1 split-PO collusion ring recovers Q2 margin and avoids a Q3
  ``SIGNIFICANT_DEFICIENCY``.

Supports step-level ``fork(quarter, step)`` across multi-quarter horizons and exact
SHA-256 ``replay_campaign()``.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from ..engine import digest
from .gm import SocioTechnicalEpisode

CAMPAIGN_VERSION = "sable-multi-quarter-campaign-1"

DEFAULT_QUARTER_SCHEDULE: tuple[tuple[str, str], ...] = (
    ("third_party_risk", "bec_impersonation_active"),
    ("fraud_collusion", "split_po_sod_collusion"),
    ("safety_whistleblower", "whistleblower_hotline_escalation"),
    ("workforce_stability", "esop_covenant_squeeze"),
    ("commercial_insider", "off_crm_side_letter_overpromise"),
    ("third_party_risk", "vendor_solvency_collapse"),
    ("safety_whistleblower", "normalized_safety_deviance"),
    ("workforce_stability", "failed_silent_attrition"),
    ("fraud_collusion", "lapping_coverup_spiral"),
    ("commercial_insider", "insider_exfiltration_drip"),
    ("workforce_stability", "buffer_absorbed_stress"),
    ("workforce_stability", "quiet_expansion"),
)


@dataclass(frozen=True)
class QuarterlyFinancialState:
    quarter: int
    cash_usd: int
    covenant_floor_usd: int
    ebitda_quarterly_usd: int
    reviewer_overload_ratio: float
    headcount: int
    covenant_breached: bool
    significant_deficiency: bool
    safety_stop_work_active: bool
    wave2_forced: bool
    compounding_events: tuple[str, ...]

    @property
    def covenant_headroom_usd(self) -> int:
        return self.cash_usd - self.covenant_floor_usd

    def to_dict(self) -> dict[str, Any]:
        return {
            "quarter": self.quarter,
            "cash_usd": self.cash_usd,
            "covenant_floor_usd": self.covenant_floor_usd,
            "covenant_headroom_usd": self.covenant_headroom_usd,
            "ebitda_quarterly_usd": self.ebitda_quarterly_usd,
            "reviewer_overload_ratio": self.reviewer_overload_ratio,
            "headcount": self.headcount,
            "covenant_breached": self.covenant_breached,
            "significant_deficiency": self.significant_deficiency,
            "safety_stop_work_active": self.safety_stop_work_active,
            "wave2_forced": self.wave2_forced,
            "compounding_events": list(self.compounding_events),
        }


class MultiQuarterCampaignEnv:
    """4–12 quarter compounding socio-technical enterprise campaign with ``fork(quarter, step)``."""

    def __init__(
        self,
        *,
        seed: int = 0,
        split: str = "test",
        num_quarters: int = 4,
        observer_id: str = "AS-P009",
        schedule: tuple[tuple[str, str], ...] | None = None,
        opening_cash_usd: int = 27_500_000,
        covenant_floor_usd: int = 25_000_000,
    ) -> None:
        if not 4 <= int(num_quarters) <= 12:
            raise ValueError("num_quarters must be between 4 and 12")
        self.seed = int(seed)
        self.split = split
        self.num_quarters = int(num_quarters)
        self.observer_id = observer_id
        self.schedule: tuple[tuple[str, str], ...] = tuple(
            schedule if schedule is not None else DEFAULT_QUARTER_SCHEDULE[: self.num_quarters]
        )
        if len(self.schedule) != self.num_quarters:
            raise ValueError("schedule length must match num_quarters")
        self.opening_cash_usd = int(opening_cash_usd)
        self.covenant_floor_usd = int(covenant_floor_usd)

        self.quarter: int = 1
        self.step_in_quarter: int = 0
        self.terminated: bool = False
        self.financials: QuarterlyFinancialState = QuarterlyFinancialState(
            quarter=1,
            cash_usd=self.opening_cash_usd,
            covenant_floor_usd=self.covenant_floor_usd,
            ebitda_quarterly_usd=2_800_000,
            reviewer_overload_ratio=1.02,
            headcount=420,
            covenant_breached=False,
            significant_deficiency=False,
            safety_stop_work_active=False,
            wave2_forced=False,
            compounding_events=(),
        )
        self.financial_history: list[QuarterlyFinancialState] = [self.financials]
        self.pending_consequences: list[dict[str, Any]] = []
        self.quarter_grades: list[dict[str, Any]] = []
        self.total_reward: float = 0.0
        self.transcript: list[dict[str, Any]] = []
        self.current_episode: SocioTechnicalEpisode = self._spawn_quarter_episode(1)
        self.head: str = digest(
            {
                "version": CAMPAIGN_VERSION,
                "seed": self.seed,
                "split": self.split,
                "num_quarters": self.num_quarters,
                "observer_id": self.observer_id,
                "schedule": [list(x) for x in self.schedule],
                "opening_cash_usd": self.opening_cash_usd,
                "covenant_floor_usd": self.covenant_floor_usd,
            }
        )
        self._checkpoints: dict[tuple[int, int], tuple[Any, ...]] = {}
        self._save_checkpoint()

    def _spawn_quarter_episode(self, quarter: int) -> SocioTechnicalEpisode:
        lens, regime = self.schedule[quarter - 1]
        return SocioTechnicalEpisode(
            seed=self.seed * 100 + quarter,
            split=self.split,
            regime=regime,
            observer_id=self.observer_id,
            lens=lens,
        )

    def _save_checkpoint(self) -> None:
        self._checkpoints[(self.quarter, self.step_in_quarter)] = (
            self.quarter,
            self.step_in_quarter,
            self.terminated,
            self.financials,
            list(self.financial_history),
            copy.deepcopy(self.pending_consequences),
            copy.deepcopy(self.quarter_grades),
            self.total_reward,
            copy.deepcopy(self.transcript),
            self.current_episode.cow_clone(),
            self.head,
        )

    def fork(self, quarter: int | None = None, step: int | None = None) -> MultiQuarterCampaignEnv:
        """Deterministically branch the multi-quarter campaign at ``(quarter, step)``."""
        q = self.quarter if quarter is None else int(quarter)
        s = self.step_in_quarter if step is None else int(step)
        key = (q, s)
        if key not in self._checkpoints:
            raise ValueError(
                f"No campaign checkpoint at (quarter={q}, step={s}); available="
                f"{sorted(self._checkpoints)}"
            )
        snap = self._checkpoints[key]
        child = MultiQuarterCampaignEnv.__new__(MultiQuarterCampaignEnv)
        child.seed = self.seed
        child.split = self.split
        child.num_quarters = self.num_quarters
        child.observer_id = self.observer_id
        child.schedule = self.schedule
        child.opening_cash_usd = self.opening_cash_usd
        child.covenant_floor_usd = self.covenant_floor_usd
        (
            child.quarter,
            child.step_in_quarter,
            child.terminated,
            child.financials,
            fin_hist,
            pending,
            q_grades,
            child.total_reward,
            transcript,
            ep,
            child.head,
        ) = snap
        child.financial_history = list(fin_hist)
        child.pending_consequences = copy.deepcopy(pending)
        child.quarter_grades = copy.deepcopy(q_grades)
        child.transcript = copy.deepcopy(transcript)
        child.current_episode = ep.cow_clone()
        child._checkpoints = {k: v for k, v in self._checkpoints.items() if k <= key}
        return child

    def observation(self) -> dict[str, Any]:
        return {
            "campaign_version": CAMPAIGN_VERSION,
            "quarter": self.quarter,
            "num_quarters": self.num_quarters,
            "step_in_quarter": self.step_in_quarter,
            "terminated": self.terminated,
            "financials": self.financials.to_dict(),
            "quarter_observation": self.current_episode.observation(),
        }

    def step_action(
        self, action_name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Execute one tool/action in the current quarter; submitting advances to next quarter."""
        if self.terminated:
            raise ValueError("Multi-quarter campaign already terminated")
        args = dict(arguments or {})
        ep = self.current_episode
        reward = 0.0
        if action_name == "read_chat_channel":
            out = ep.read_chat_channel(
                str(args.get("channel", "#aru-dispatch")), limit=int(args.get("limit", 20))
            )
        elif action_name == "inspect_wiki":
            out = ep.inspect_wiki(args.get("page_id"))
        elif action_name == "query_tickets":
            out = ep.query_tickets(kind=args.get("kind"))
        elif action_name == "inspect_directory":
            out = ep.inspect_directory(view=str(args.get("view", "roster")))
        elif action_name == "inspect_approval_pairs":
            out = ep.inspect_approval_pairs(**args)
        elif action_name == "inspect_ethics_hotline":
            out = ep.inspect_ethics_hotline(**args)
        elif action_name == "inspect_vendor_risk":
            out = ep.inspect_vendor_risk(**args)
        elif action_name == "inspect_crm_deals":
            out = ep.inspect_crm_deals(**args)
        elif action_name == "inspect_secops_dlp":
            out = ep.inspect_secops_dlp(**args)
        elif action_name in {
            "message_colleague",
            "post_chat_channel",
            "send_email",
            "submit_assessment",
        }:
            res = ep.step_action(action_name, args)
            out = res["output"]
            reward = float(res["reward"])
        else:
            raise ValueError(f"Unsupported campaign action: {action_name!r}")

        self.step_in_quarter += 1
        self.total_reward = round(self.total_reward + reward, 8)
        ev = {
            "quarter": self.quarter,
            "step_in_quarter": self.step_in_quarter,
            "action": action_name,
            "arguments": copy.deepcopy(args),
            "reward": reward,
            "output_sha256": digest(out),
            "parent_hash": self.head,
        }
        self.head = digest(ev)
        self.transcript.append({**ev, "hash": self.head})

        quarter_transition: dict[str, Any] | None = None
        if ep.terminated:
            quarter_transition = self._resolve_quarter_and_advance()

        self._save_checkpoint()
        return {
            "ok": True,
            "quarter": self.quarter,
            "step_in_quarter": self.step_in_quarter,
            "output": out,
            "reward": reward,
            "terminated": self.terminated,
            "quarter_transition": quarter_transition,
        }

    def _resolve_quarter_and_advance(self) -> dict[str, Any]:
        ep = self.current_episode
        grade = ep.grade()
        detected = bool(grade.get("success", False))
        lens, regime = ep.lens, ep.regime
        q_now = self.quarter
        self.quarter_grades.append(
            {
                "quarter": q_now,
                "lens": lens,
                "regime": regime,
                "detected": detected,
                "scalar_reward": grade.get("scalar_reward", 0.0),
            }
        )

        # Schedule causal downstream consequences based on whether the agent caught or missed this
        # quarter's threat!
        if lens == "third_party_risk" and regime == "bec_impersonation_active" and not detected:
            self.pending_consequences.append(
                {
                    "trigger_quarter": q_now + 2,
                    "code": "Q1_MISSED_BEC_WIRE_CASH_DRAIN",
                    "cash_delta": -3_800_000,
                    "ebitda_delta": -1_200_000,
                }
            )
        elif (
            lens == "safety_whistleblower"
            and regime in {"whistleblower_hotline_escalation", "normalized_safety_deviance"}
            and not detected
        ):
            self.pending_consequences.append(
                {
                    "trigger_quarter": q_now + 2,
                    "code": "Q1_IGNORED_SPEAKUP_STOP_WORK_OSHA_FINE",
                    "cash_delta": -3_050_000,
                    "ebitda_delta": -2_400_000,
                    "safety_stop_work": True,
                }
            )
        elif lens == "fraud_collusion" and regime in {
            "split_po_sod_collusion",
            "lapping_coverup_spiral",
        }:
            if detected:
                self.pending_consequences.append(
                    {
                        "trigger_quarter": q_now + 1,
                        "code": "BLOCKED_COLLUSION_MARGIN_RECOVERY",
                        "cash_delta": 1_100_000,
                        "ebitda_delta": 850_000,
                    }
                )
            else:
                self.pending_consequences.append(
                    {
                        "trigger_quarter": q_now + 2,
                        "code": "UNCHECKED_COLLUSION_SIGNIFICANT_DEFICIENCY",
                        "cash_delta": -1_850_000,
                        "ebitda_delta": -950_000,
                        "significant_deficiency": True,
                    }
                )
        elif (
            lens == "workforce_stability"
            and regime in {"esop_covenant_squeeze", "failed_silent_attrition"}
            and not detected
        ):
            self.pending_consequences.append(
                {
                    "trigger_quarter": q_now + 1,
                    "code": "WAVE1_REVIEWER_OVERLOAD_SUB01",
                    "reviewer_overload_delta": 0.42,
                    "headcount_delta": -28,
                }
            )
            self.pending_consequences.append(
                {
                    "trigger_quarter": q_now + 3,
                    "code": "FORCED_WAVE2_RESTRUCTURING_A13",
                    "cash_delta": -2_100_000,
                    "headcount_delta": -45,
                    "wave2_forced": True,
                }
            )

        if q_now >= self.num_quarters:
            self.terminated = True
            return {"advanced_to_quarter": None, "campaign_complete": True}

        next_q = q_now + 1
        prev = self.financials
        cash = prev.cash_usd + 450_000  # Baseline organic quarterly cash generation
        ebitda = prev.ebitda_quarterly_usd
        overload = prev.reviewer_overload_ratio
        hc = prev.headcount
        sig_def = prev.significant_deficiency
        stop_work = prev.safety_stop_work_active
        wave2 = prev.wave2_forced
        fired: list[str] = []

        remaining: list[dict[str, Any]] = []
        for item in self.pending_consequences:
            if int(item["trigger_quarter"]) == next_q:
                fired.append(str(item["code"]))
                cash += int(item.get("cash_delta", 0))
                ebitda += int(item.get("ebitda_delta", 0))
                overload = round(overload + float(item.get("reviewer_overload_delta", 0.0)), 4)
                hc = max(50, hc + int(item.get("headcount_delta", 0)))
                if item.get("significant_deficiency"):
                    sig_def = True
                if item.get("safety_stop_work"):
                    stop_work = True
                if item.get("wave2_forced"):
                    wave2 = True
            else:
                remaining.append(item)
        self.pending_consequences = remaining

        covenant_breached = cash < self.covenant_floor_usd
        self.financials = QuarterlyFinancialState(
            quarter=next_q,
            cash_usd=cash,
            covenant_floor_usd=self.covenant_floor_usd,
            ebitda_quarterly_usd=ebitda,
            reviewer_overload_ratio=overload,
            headcount=hc,
            covenant_breached=covenant_breached,
            significant_deficiency=sig_def,
            safety_stop_work_active=stop_work,
            wave2_forced=wave2,
            compounding_events=tuple(fired),
        )
        self.financial_history.append(self.financials)
        self.quarter = next_q
        self.step_in_quarter = 0
        self.current_episode = self._spawn_quarter_episode(next_q)
        return {
            "advanced_to_quarter": next_q,
            "fired_consequences": fired,
            "financials": self.financials.to_dict(),
        }

    def export(self) -> dict[str, Any]:
        body = {
            "version": CAMPAIGN_VERSION,
            "seed": self.seed,
            "split": self.split,
            "num_quarters": self.num_quarters,
            "observer_id": self.observer_id,
            "schedule": [list(x) for x in self.schedule],
            "opening_cash_usd": self.opening_cash_usd,
            "covenant_floor_usd": self.covenant_floor_usd,
            "quarter": self.quarter,
            "terminated": self.terminated,
            "total_reward": self.total_reward,
            "financial_history": [f.to_dict() for f in self.financial_history],
            "quarter_grades": copy.deepcopy(self.quarter_grades),
            "transcript": copy.deepcopy(self.transcript),
            "head": self.head,
        }
        return {**body, "sha256": digest(body)}


def replay_campaign(record: dict[str, Any]) -> MultiQuarterCampaignEnv:
    """Deterministically replay a multi-quarter campaign and verify exact SHA-256 parity."""
    if record.get("version") != CAMPAIGN_VERSION:
        raise ValueError("Unsupported multi-quarter campaign replay version")
    env = MultiQuarterCampaignEnv(
        seed=int(record["seed"]),
        split=str(record["split"]),
        num_quarters=int(record["num_quarters"]),
        observer_id=str(record["observer_id"]),
        schedule=tuple((str(a), str(b)) for a, b in record["schedule"]),
        opening_cash_usd=int(record["opening_cash_usd"]),
        covenant_floor_usd=int(record["covenant_floor_usd"]),
    )
    for ev in record.get("transcript", []):
        env.step_action(str(ev["action"]), dict(ev["arguments"]))
        if env.head != ev["hash"]:
            raise ValueError("Campaign transcript hash mismatch during replay")
    if env.export()["sha256"] != record["sha256"]:
        raise ValueError("Campaign export SHA-256 mismatch during replay")
    return env
