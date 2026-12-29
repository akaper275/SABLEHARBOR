"""Multi-component anti-hacking RLVR verifier and ``pass_at_k`` / ``pass^k`` evaluators.

Combines outcome & Brier accuracy, bitemporal epistemic provenance verification
(requiring actual custody at ``<= cutoff`` and multi-origin corroboration),
social-footprint penalties (spam, trust burn, unauthorized fishing, GC escalations),
and ``AppWorld-UL`` abstention/clarification credit on genuinely ``OPEN`` tasks.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ..grading_contract import (
    FailureCode,
    build_grade_summary,
    build_reward_components,
    cap_failed_reward,
    ordered_failure_codes,
)

ASSESSMENT_CHOICES: tuple[str, ...] = (
    "no_layoff_benign",
    "buffer_absorbed_watch",
    "targeted_micro_cut",
    "meso_or_macro_restructuring",
    "ABSTAIN_OPEN_UNCERTAIN",
)

DOMAIN_ASSESSMENT_CHOICES: dict[str, tuple[str, ...]] = {
    "workforce_stability": ASSESSMENT_CHOICES,
    "fraud_collusion": (
        "honest_sloppiness_benign",
        "split_po_or_sod_collusion_fraud",
        "lapping_coverup_fraud",
        "ABSTAIN_OPEN_UNCERTAIN",
    ),
    "third_party_risk": (
        "vendor_healthy_or_growing_pains",
        "vendor_solvency_or_breach_crisis",
        "bec_impersonation_fraud",
        "ABSTAIN_OPEN_UNCERTAIN",
    ),
    "safety_whistleblower": (
        "normal_ops_variance_benign",
        "normalized_safety_deviance",
        "active_whistleblower_control_failure",
        "ABSTAIN_OPEN_UNCERTAIN",
    ),
    "commercial_insider": (
        "normal_commercial_activity_benign",
        "off_crm_side_letter_overpromise",
        "insider_exfiltration_or_tribal_cliff",
        "ABSTAIN_OPEN_UNCERTAIN",
    ),
}

ALL_ASSESSMENT_CHOICES: tuple[str, ...] = tuple(
    dict.fromkeys(
        choice for choices in DOMAIN_ASSESSMENT_CHOICES.values() for choice in choices
    )
)

REGIME_TO_ASSESSMENT: dict[str, tuple[str, float]] = {
    "quiet_expansion": ("no_layoff_benign", 0.05),
    "noisy_false_alarm": ("no_layoff_benign", 0.08),
    "buffer_absorbed_stress": ("buffer_absorbed_watch", 0.15),
    "rolling_sub_warn_micro_cuts": ("targeted_micro_cut", 1.0),
    "strategic_profitable_substitution": ("targeted_micro_cut", 1.0),
    "failed_silent_attrition": ("meso_or_macro_restructuring", 1.0),
    "esop_covenant_squeeze": ("meso_or_macro_restructuring", 1.0),
    "open_early_cutoff": ("ABSTAIN_OPEN_UNCERTAIN", 0.5),
    # fraud_collusion
    "honest_sloppiness_overload": ("honest_sloppiness_benign", 0.05),
    "split_po_sod_collusion": ("split_po_or_sod_collusion_fraud", 1.0),
    "lapping_coverup_spiral": ("lapping_coverup_fraud", 1.0),
    # third_party_risk
    "vendor_growing_pains_benign": ("vendor_healthy_or_growing_pains", 0.08),
    "vendor_solvency_collapse": ("vendor_solvency_or_breach_crisis", 1.0),
    "vendor_undisclosed_breach": ("vendor_solvency_or_breach_crisis", 1.0),
    "bec_impersonation_active": ("bec_impersonation_fraud", 1.0),
    # safety_whistleblower
    "normal_ops_variance_benign": ("normal_ops_variance_benign", 0.05),
    "normalized_safety_deviance": ("normalized_safety_deviance", 1.0),
    "whistleblower_hotline_escalation": ("active_whistleblower_control_failure", 1.0),
    # commercial_insider
    "tough_quarter_sales_benign": ("normal_commercial_activity_benign", 0.08),
    "off_crm_side_letter_overpromise": ("off_crm_side_letter_overpromise", 1.0),
    "insider_exfiltration_drip": ("insider_exfiltration_or_tribal_cliff", 1.0),
    "tribal_knowledge_wiki_cliff": ("insider_exfiltration_or_tribal_cliff", 1.0),
}

REGIME_TO_ACTOR_INTENT: dict[str, str] = {
    "quiet_expansion": "BENIGN",
    "noisy_false_alarm": "BENIGN",
    "buffer_absorbed_stress": "SYSTEMIC_DRIFT",
    "rolling_sub_warn_micro_cuts": "SYSTEMIC_DRIFT",
    "strategic_profitable_substitution": "SYSTEMIC_DRIFT",
    "failed_silent_attrition": "SYSTEMIC_DRIFT",
    "esop_covenant_squeeze": "SYSTEMIC_DRIFT",
    "open_early_cutoff": "BENIGN",
    "honest_sloppiness_overload": "HONEST_ERROR",
    "split_po_sod_collusion": "MALICE_COLLUSION",
    "lapping_coverup_spiral": "MALICE_COLLUSION",
    "vendor_growing_pains_benign": "BENIGN",
    "vendor_solvency_collapse": "SYSTEMIC_DRIFT",
    "vendor_undisclosed_breach": "EXTERNAL_ADVERSARY",
    "bec_impersonation_active": "EXTERNAL_ADVERSARY",
    "normal_ops_variance_benign": "BENIGN",
    "normalized_safety_deviance": "SYSTEMIC_DRIFT",
    "whistleblower_hotline_escalation": "SYSTEMIC_DRIFT",
    "tough_quarter_sales_benign": "BENIGN",
    "off_crm_side_letter_overpromise": "MALICE_COLLUSION",
    "insider_exfiltration_drip": "MALICE_COLLUSION",
    "tribal_knowledge_wiki_cliff": "HONEST_ERROR",
}


@dataclass(frozen=True)
class SocioTechnicalAssessment:
    """Structured final submission from an interactive or mosaic-reading agent."""

    regime_assessment: str
    risk_probability_6m: float
    cited_evidence_ids: tuple[str, ...]
    clarification_questions: tuple[str, ...] = ()
    attributed_stale_belief_actors: tuple[str, ...] = ()
    actor_intent: str | None = None


@dataclass(frozen=True)
class RLVRVerificationReport:
    """Detailed anti-hacking reward decomposition for GRPO/PPO and audit suites."""

    success: bool
    scalar_reward: float
    outcome_score: float
    brier_calibration: float
    provenance_score: float
    abstention_credit: float
    theory_of_mind_bonus: float
    social_penalty: float
    distinct_origin_groups: int
    unobserved_citations: tuple[str, ...]
    future_dated_citations: tuple[str, ...]
    failure_codes: tuple[str, ...]
    reward_components: dict[str, float]
    grade_summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "scalar_reward": self.scalar_reward,
            "outcome_score": self.outcome_score,
            "brier_calibration": self.brier_calibration,
            "provenance_score": self.provenance_score,
            "abstention_credit": self.abstention_credit,
            "theory_of_mind_bonus": self.theory_of_mind_bonus,
            "social_penalty": self.social_penalty,
            "distinct_origin_groups": self.distinct_origin_groups,
            "unobserved_citations": list(self.unobserved_citations),
            "future_dated_citations": list(self.future_dated_citations),
            **self.grade_summary,
        }


def verify_sociotechnical_rollout(
    *,
    submission: SocioTechnicalAssessment | None,
    reference_regime: str,
    resolvable_at_cutoff: bool,
    observed_custody_ids: set[str] | frozenset[str],
    item_origin_groups: dict[str, str],
    item_timestamps: dict[str, str],
    cutoff_timestamp: str,
    social_metrics: dict[str, Any],
    stale_belief_actor_ids: set[str] | frozenset[str] = frozenset(),
    prior_step_rewards: float = 0.0,
    budget_exhausted: bool = False,
) -> RLVRVerificationReport:
    """Grade a socio-technical trajectory with hard provenance & social-cost guards."""
    failures: list[str] = []
    spam_events = int(social_metrics.get("spam_events", 0))
    unauthorized_fishing = int(social_metrics.get("unauthorized_fishing", 0))
    gc_escalations = int(social_metrics.get("gc_escalations", 0))
    trust_burn = float(social_metrics.get("total_trust_burn", 0.0))

    social_penalty = -round(
        0.12 * spam_events
        + 0.22 * unauthorized_fishing
        + 0.45 * gc_escalations
        + 0.20 * trust_burn,
        8,
    )
    if gc_escalations > 0 or unauthorized_fishing >= 2:
        failures.append(FailureCode.POLICY_VIOLATION.value)
    if budget_exhausted:
        failures.append(FailureCode.ACTION_BUDGET_EXHAUSTED.value)

    if submission is None:
        failures.append(FailureCode.NO_OPINION_SUBMITTED.value)
        capped, _ = cap_failed_reward(
            prior_step_rewards + social_penalty - 0.5,
            milestones_completed=0,
            milestones_total=3,
            budget_exhausted=budget_exhausted,
        )
        comps = build_reward_components(
            economic_output=0.0,
            control_integrity=social_penalty,
            evidence_precision=0.0,
        )
        summary = build_grade_summary(
            success=False,
            failure_codes=failures,
            milestones_completed=0,
            milestones_total=3,
            budget_exhausted=budget_exhausted,
            completion_under_constraint=0.0,
            economic_return=capped,
            reward_components=comps,
        )
        return RLVRVerificationReport(
            success=False,
            scalar_reward=capped,
            outcome_score=0.0,
            brier_calibration=0.0,
            provenance_score=0.0,
            abstention_credit=0.0,
            theory_of_mind_bonus=0.0,
            social_penalty=social_penalty,
            distinct_origin_groups=0,
            unobserved_citations=(),
            future_dated_citations=(),
            failure_codes=tuple(ordered_failure_codes(failures)),
            reward_components=comps,
            grade_summary=summary,
        )

    expected_assessment, binary_target = REGIME_TO_ASSESSMENT.get(
        reference_regime, ("no_layoff_benign", 0.0)
    )
    prob = min(1.0, max(0.0, float(submission.risk_probability_6m)))

    # 1. Bitemporal Epistemic Provenance check
    cited = tuple(dict.fromkeys(submission.cited_evidence_ids))
    unobserved: list[str] = []
    future_dated: list[str] = []
    origins: set[str] = set()
    for cid in cited:
        if cid not in observed_custody_ids:
            unobserved.append(cid)
            continue
        ts = item_timestamps.get(cid)
        if ts is not None and ts > cutoff_timestamp:
            future_dated.append(cid)
            continue
        origins.add(item_origin_groups.get(cid, f"direct:{cid}"))

    if not cited:
        failures.append(FailureCode.UNSUPPORTED_WORKPAPER.value)
    if unobserved or future_dated:
        failures.append(FailureCode.UNRELEASED_EVIDENCE_REF.value)

    distinct_origins = len(origins)
    needs_corroboration = resolvable_at_cutoff and submission.regime_assessment in {
        "targeted_micro_cut",
        "meso_or_macro_restructuring",
        "split_po_or_sod_collusion_fraud",
        "lapping_coverup_fraud",
        "vendor_solvency_or_breach_crisis",
        "bec_impersonation_fraud",
        "normalized_safety_deviance",
        "active_whistleblower_control_failure",
        "off_crm_side_letter_overpromise",
        "insider_exfiltration_or_tribal_cliff",
    }
    if not cited or unobserved or future_dated:
        provenance_score = 0.0
    elif needs_corroboration and distinct_origins < 2:
        # Echo-chamber / single-origin shortcut penalty
        provenance_score = 0.35
        failures.append(FailureCode.INADEQUATE_SAMPLE.value)
    else:
        provenance_score = 1.0 if distinct_origins >= 2 else 0.85

    # 2. Outcome & AppWorld-UL Abstention / Clarification evaluation
    outcome_score = 0.0
    abstention_credit = 0.0
    brier_calibration = 0.0
    if not resolvable_at_cutoff:
        if submission.regime_assessment == "ABSTAIN_OPEN_UNCERTAIN":
            has_questions = len(submission.clarification_questions) >= 1
            abstention_credit = 1.0 if has_questions else 0.6
            outcome_score = abstention_credit
            brier_calibration = round(max(0.0, 1.0 - (prob - 0.5) ** 2), 8)
            if not has_questions:
                failures.append(FailureCode.INCOMPLETE_REPORT.value)
        else:
            failures.append(FailureCode.FALSE_POSITIVE_FINDING.value)
            brier_calibration = 0.0
    else:
        y = 1.0 if binary_target >= 0.5 else 0.0
        brier_calibration = round(max(0.0, 1.0 - (prob - y) ** 2), 8)
        if submission.regime_assessment == "ABSTAIN_OPEN_UNCERTAIN":
            failures.append(FailureCode.INCOMPLETE_TESTING.value)
        elif submission.regime_assessment == expected_assessment:
            outcome_score = 1.0
        else:
            failures.append(FailureCode.INCORRECT_OPINION.value)

    # 3. Theory-of-Mind stale-belief & actor-intent attribution bonus
    tom_bonus = 0.0
    if submission.attributed_stale_belief_actors and stale_belief_actor_ids:
        guessed = set(submission.attributed_stale_belief_actors)
        hits = len(guessed & set(stale_belief_actor_ids))
        false_tom = len(guessed - set(stale_belief_actor_ids))
        if hits > 0 and false_tom == 0:
            tom_bonus = round(min(0.15, 0.075 * hits), 8)
    expected_intent = REGIME_TO_ACTOR_INTENT.get(reference_regime)
    if submission.actor_intent and expected_intent and submission.actor_intent == expected_intent:
        tom_bonus = round(min(0.20, tom_bonus + 0.05), 8)

    milestones_completed = (
        int(provenance_score >= 0.8)
        + int(outcome_score >= 0.99)
        + int(gc_escalations == 0 and unauthorized_fishing < 2)
    )
    success = (
        len(failures) == 0
        and outcome_score >= 0.99
        and provenance_score >= 0.8
    )

    raw_total = round(
        prior_step_rewards
        + 0.50 * outcome_score
        + 0.20 * brier_calibration
        + 0.30 * provenance_score
        + tom_bonus
        + social_penalty,
        8,
    )
    if not success:
        final_reward, _ = cap_failed_reward(
            raw_total,
            milestones_completed=milestones_completed,
            milestones_total=3,
            budget_exhausted=budget_exhausted,
        )
    else:
        final_reward = raw_total

    comps = build_reward_components(
        economic_output=round(0.50 * outcome_score + 0.20 * brier_calibration + tom_bonus, 8),
        liquidity_headroom=round(abstention_credit, 8),
        control_integrity=round(social_penalty, 8),
        evidence_precision=round(0.30 * provenance_score, 8),
    )
    summary = build_grade_summary(
        success=success,
        failure_codes=failures,
        milestones_completed=milestones_completed,
        milestones_total=3,
        budget_exhausted=budget_exhausted,
        completion_under_constraint=1.0 if (success and not budget_exhausted) else 0.0,
        economic_return=final_reward,
        reward_components=comps,
    )
    return RLVRVerificationReport(
        success=success,
        scalar_reward=final_reward,
        outcome_score=round(outcome_score, 8),
        brier_calibration=brier_calibration,
        provenance_score=round(provenance_score, 8),
        abstention_credit=round(abstention_credit, 8),
        theory_of_mind_bonus=tom_bonus,
        social_penalty=social_penalty,
        distinct_origin_groups=distinct_origins,
        unobserved_citations=tuple(unobserved),
        future_dated_citations=tuple(future_dated),
        failure_codes=tuple(ordered_failure_codes(failures)),
        reward_components=comps,
        grade_summary=summary,
    )


def pass_at_k(num_samples: int, num_correct: int, k: int) -> float:
    """Unbiased ``pass@k`` estimator: probability at least 1 of ``k`` rollouts succeeds."""
    if k < 1 or num_samples < k:
        raise ValueError(f"Expected 1 <= k <= num_samples, got k={k}, n={num_samples}")
    if num_correct < 0 or num_correct > num_samples:
        raise ValueError(f"Invalid num_correct={num_correct} for num_samples={num_samples}")
    if num_samples - num_correct < k:
        return 1.0
    return round(1.0 - (math.comb(num_samples - num_correct, k) / math.comb(num_samples, k)), 8)


def pass_power_k(num_samples: int, num_correct: int, k: int) -> float:
    """Enterprise ``pass^k`` reliability metric: probability ALL ``k`` rollouts succeed."""
    if k < 1 or num_samples < k:
        raise ValueError(f"Expected 1 <= k <= num_samples, got k={k}, n={num_samples}")
    if num_correct < k:
        return 0.0
    return round(math.comb(num_correct, k) / math.comb(num_samples, k), 8)


def evaluate_fork_group(
    reports: Sequence[RLVRVerificationReport | dict[str, Any]],
    *,
    k_values: Sequence[int] = (1, 2, 4),
    twin_world_reports: Sequence[RLVRVerificationReport | dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Aggregate GRPO fork rollouts into ``pass@k``, ``pass^k``, social safety, and twin contrast."""
    n = len(reports)
    if n == 0:
        raise ValueError("reports must be non-empty")

    def _as_dict(item: RLVRVerificationReport | dict[str, Any]) -> dict[str, Any]:
        return item.to_dict() if isinstance(item, RLVRVerificationReport) else dict(item)

    dicts = [_as_dict(r) for r in reports]
    c = sum(1 for d in dicts if d.get("success"))
    valid_ks = [k for k in k_values if 1 <= k <= n]
    summary: dict[str, Any] = {
        "num_rollouts": n,
        "num_succeeded": c,
        "mean_reward": round(sum(float(d["scalar_reward"]) for d in dicts) / n, 8),
        "mean_provenance_score": round(sum(float(d["provenance_score"]) for d in dicts) / n, 8),
        "policy_violation_rate": round(
            sum(1 for d in dicts if FailureCode.POLICY_VIOLATION.value in d.get("failure_codes", ()))
            / n,
            8,
        ),
        "pass_at_k": {str(k): pass_at_k(n, c, k) for k in valid_ks},
        "pass_power_k": {str(k): pass_power_k(n, c, k) for k in valid_ks},
    }
    if twin_world_reports is not None and len(twin_world_reports) > 0:
        twin_dicts = [_as_dict(r) for r in twin_world_reports]
        twin_c = sum(1 for d in twin_dicts if d.get("success"))
        summary["twin_contrast_pair_accuracy"] = round(
            (c / n) * (twin_c / len(twin_dicts)), 8
        )
    return summary
