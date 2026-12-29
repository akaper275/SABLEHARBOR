"""Deterministic procedural strategic scenario generator for UnifiedCompanyEnv.

Generates disjoint train / validation / test / stress / ood shared-company
scenarios with varying entity cash envelopes, capital/financing proposals,
covenant thresholds, payment lags, and exogenous shocks so RL policies must
reason over legal-book liquidity headroom rather than memorizing a single fixed
public scenario.
"""

from __future__ import annotations

import copy
import random
from datetime import date, timedelta
from typing import Any

from .. import whole_company as W
from ..engine import digest
from .example import example

PROCEDURAL_VERSION = "procedural-strategic-1"
WORKFORCE_MOSAIC_VERSION = "workforce-mosaic-v3-1"
VALID_SPLITS = ("train", "validation", "test", "stress", "ood")
VALID_DIFFICULTIES = ("standard", "stress", "ood")
VALID_ESOP_MODES = ("UNLEVERAGED", "LEVERAGED")
WORKFORCE_MOSAIC_REGIMES = (
    "quiet_expansion",
    "noisy_false_alarm",
    "buffer_absorbed_stress",
    "failed_silent_attrition",
    "esop_covenant_squeeze",
    "strategic_profitable_substitution",
    "rolling_sub_warn_micro_cuts",
)


def _month_add(year: int, month: int, delta: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def _month_str(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def _day_in_month(year: int, month: int, day: int) -> str:
    return date(year, month, max(1, min(28, day))).isoformat()


def generate_strategic_scenario(
    seed: int,
    split: str = "train",
    *,
    periods: int = 4,
    difficulty: str = "standard",
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a valid unified-company scenario payload for ``(seed, split)``.

    Uses disjoint seed-salted RNG namespaces across splits and difficulties.
    """
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("seed must be an integer in [0, 2^31)")
    if split not in VALID_SPLITS:
        raise ValueError(f"split must be one of {VALID_SPLITS}")
    if type(periods) is not int or not 1 <= periods <= 12:
        raise ValueError("periods must be in 1..12")
    if difficulty not in VALID_DIFFICULTIES:
        raise ValueError(f"difficulty must be one of {VALID_DIFFICULTIES}")

    ov = dict(overrides or {})
    rng = random.Random(f"{PROCEDURAL_VERSION}:{split}:{difficulty}:{seed}")

    body = example()
    s = body["scenario"]
    basis = copy.deepcopy(s["opening"]["basis"])
    start_year, start_month = 2026, 6

    scenario_id = f"PROC-{split.upper()}-{difficulty.upper()}-{seed}"
    s["scenario_id"] = scenario_id
    s["seed"] = seed
    s["purpose"] = (
        f"Procedural synthetic shared-company scenario ({split}/{difficulty}, seed={seed}); "
        "not company history."
    )
    s["months"] = max(12, periods + 2)
    s["entities"] = [{"entity_id": b, "federal_taxpayer": False, "basis": basis} for b in W.BOOKS]

    # Disjoint cash envelopes per entity (USD, integer dollars -> exact cents).
    cash_lo, cash_hi = ov.get(
        "opening_cash_bounds",
        (600, 1400)
        if difficulty == "ood"
        else (800, 2200)
        if difficulty == "stress"
        else (900, 2800),
    )
    opening_cash = {}
    for book in W.BOOKS:
        lo = max(500, int(cash_lo))
        hi = max(lo + 100, int(cash_hi))
        amt = rng.randint(lo // 50, hi // 50) * 50
        opening_cash[book] = amt
    s["opening"]["balances"] = {
        b: {"CASH": str(opening_cash[b]), "PAID_IN_CAPITAL": str(-opening_cash[b])} for b in W.BOOKS
    }

    # Mapped operating lines with zero plan (operating journals replace plan flows).
    s["lines"] = [
        {
            "line_id": line.upper().replace("-", "_"),
            "entity_id": (
                "ARU"
                if line == "american-resource-utility"
                else "RWH"
                if line == "pale-sun"
                else "SHI"
            ),
            "status": "OPERATING",
            "plan": [{"month": "2026-07", "revenue": "0", "operating_cost": "0", "capex": "0"}],
            "run_rate_after": {
                "month": "2026-07",
                "revenue": "0",
                "operating_cost": "0",
                "capex": "0",
            },
            "collection_lag_months": 1,
            "basis": basis,
        }
        for line in W.LINES
    ]

    # Varying director commitment thresholds so governance varies across episodes.
    dir_cap = rng.choice((4000, 6000, 10000, 15000))
    for director in s.get("directors", []):
        for inc in director.get("incentives", []):
            for clause in inc.get("clauses", []):
                cmp_expr = clause.get("when", {}).get("cmp")
                if isinstance(cmp_expr, list) and len(cmp_expr) == 3:
                    cmp_expr[2] = dir_cap

    s["instruments"] = []
    s["events"] = []

    # Optional debt covenant floor on CONSOLIDATED_CASH.
    covenant_floor = ov.get("covenant_floor_usd")
    if covenant_floor is None and (difficulty in {"stress", "ood"} or rng.random() < 0.5):
        total_open = sum(opening_cash.values())
        ratio = 0.72 if difficulty == "ood" else 0.62 if difficulty == "stress" else 0.50
        covenant_floor = int((total_open * ratio) // 100) * 100

    if covenant_floor is not None and covenant_floor > 0:
        s["instruments"].append(
            {
                "instrument_id": f"FAC_{seed}",
                "borrower": "SHI",
                "kind": "TERM_LOAN",
                "lender": "SCENARIO_LENDER",
                "opening_principal": "0",
                "rate": "0.00",
                "day_count": "ACT/365",
                "interest_settlement": "MONTHLY",
                "principal_schedule": [],
                "maturity": "2028-06-30",
                "accrued_from": "2026-06-30",
                "covenants": [
                    {
                        "covenant_id": f"COV-CASH-{seed}",
                        "metric": "CONSOLIDATED_CASH",
                        "op": ">=",
                        "threshold": str(covenant_floor),
                        "frequency": "MONTHLY",
                        "basis": basis,
                    }
                ],
                "basis": basis,
            }
        )

    # Optional exogenous regulatory penalty shock (neutral driver, exact cash penalty).
    shock_prob = float(
        ov.get(
            "shock_probability",
            0.65 if difficulty == "ood" else 0.40 if difficulty == "stress" else 0.15,
        )
    )
    if periods >= 2 and rng.random() < shock_prob:
        shock_offset = rng.randint(1, max(1, periods - 1))
        sy, sm = _month_add(start_year, start_month, shock_offset)
        shock_amt = rng.randint(1, 3) * 100
        shock_date = _day_in_month(sy, sm, rng.randint(5, 18))
        rec_dt = (date.fromisoformat(shock_date) + timedelta(days=rng.randint(0, 5))).isoformat()
        target_line = rng.choice(
            ("FOUNDRY_FIELD", "AMERICAN_RESOURCE_UTILITY", "PALE_SUN", "ATLAS_MERIDIAN")
        )
        m_str = _month_str(sy, sm)
        s["events"].append(
            {
                "event_id": f"SHK-REG-{seed}-M{shock_offset}",
                "kind": "SHOCK_REGULATORY_ACTION",
                "effective_at": shock_date,
                "recorded_at": rec_dt,
                "rationale": f"Procedural regulatory penalty shock ({split}/{difficulty}).",
                "payload": {
                    "line_id": target_line,
                    "from": m_str,
                    "to": m_str,
                    "revenue_factor": "1",
                    "penalty": str(shock_amt),
                },
            }
        )

    # Build 2–4 candidate fork proposals: mix of affordable, borderline, and insolvent.
    n_proposals = rng.randint(2, 4)
    budget_lo, budget_hi = ov.get("proposal_budget_bounds", (400, 2600))
    lag_choices = tuple(ov.get("payment_lag_choices", (0, 1, 2)))
    forks: dict[str, list[dict[str, Any]]] = {}

    for idx in range(n_proposals):
        m_offset = min(periods, 1 + (idx % max(1, periods - 1)))
        py, pm = _month_add(start_year, start_month, m_offset)
        ay, am = _month_add(py, pm, 1 if m_offset < periods else 0)
        eff_date = _day_in_month(py, pm, rng.randint(8, 22))
        entity = rng.choice(("SHI", "ARU", "RWH"))
        ent_cash = opening_cash[entity]
        if idx == 0:
            budget = max(
                200, min(int(budget_hi), int(ent_cash * rng.uniform(0.25, 0.55)) // 50 * 50)
            )
        elif idx == 1:
            budget = max(
                int(budget_lo),
                min(int(budget_hi), int(ent_cash * rng.uniform(1.15, 1.85)) // 50 * 50),
            )
        else:
            budget = (
                rng.randint(max(200, int(budget_lo)) // 50, max(300, int(budget_hi)) // 50) * 50
            )
        lag = int(rng.choice(lag_choices))
        fork_name = f"PROC-CAP-{idx + 1}"
        forks[fork_name] = [
            {
                "event_id": f"A5-PROC-{seed}-{idx + 1}",
                "kind": "A5_CAPITAL_PROJECT",
                "effective_at": eff_date,
                "sponsor": "DIR-A",
                "rationale": (
                    f"Procedural capital proposal {idx + 1} on {entity} "
                    f"(budget={budget}, lag={lag}m)."
                ),
                "payload": {
                    "project_id": f"PRJ-PROC-{seed}-{idx + 1}",
                    "entity_id": entity,
                    "name": f"SCENARIO procedural project {idx + 1}",
                    "band": 2,
                    "case_complete": True,
                    "commitment_date": eff_date,
                    "phases": [
                        {
                            "phase_id": f"PH1-{idx + 1}",
                            "budget": str(budget),
                            "payment_lag_months": lag,
                            "schedule": {_month_str(ay, am): str(budget)},
                        }
                    ],
                },
            }
        ]

    body["forks"] = forks
    body["integration"] = {
        "version": 1,
        "operating_lines": {line: line.upper().replace("-", "_") for line in W.LINES},
        "units": "operating integer cents; strategic USD",
        "timing": "authored monthly decisions, then operating batch, then strategic close",
    }
    body["procedural_meta"] = {
        "generator": PROCEDURAL_VERSION,
        "seed": seed,
        "split": split,
        "periods": periods,
        "difficulty": difficulty,
        "covenant_floor_usd": covenant_floor,
        "proposal_count": n_proposals,
    }
    body["procedural_meta"]["scenario_sha256"] = digest(
        {"scenario": s, "forks": forks, "integration": body["integration"]}
    )
    return body


# --- Strategic v3 Workforce, ESOP & Political Mosaic Procedural Generator ----


def _mosaic_directors(basis: dict[str, Any], *, hawk_headroom: int = 4500000) -> list[dict[str, Any]]:
    """Nine-director unitary board with structural DeclaredIncentive predicates."""
    yes_always = [{"when": {"const": True}, "vote": "YES"}]
    cap_disciplined = [
        {"when": {"cmp": ["info.projected_min_headroom_after", ">=", hawk_headroom]}, "vote": "YES"},
        {"when": {"cmp": ["matter.includes_opex_takeout", "==", True]}, "vote": "YES"},
        {"when": {"const": True}, "vote": "NO"},
    ]
    fin_quid_pro_quo = [
        {
            "when": {
                "all": [
                    {"cmp": ["info.projected_min_headroom_before", ">=", hawk_headroom]},
                    {"cmp": ["info.entity_cash_shortfall", "==", 0]},
                    {"cmp": ["info.esop_repurchase_coverage", ">=", "1.25"]},
                ]
            },
            "vote": "YES",
        },
        {"when": {"cmp": ["matter.includes_opex_takeout", "==", True]}, "vote": "YES"},
        {"when": {"const": True}, "vote": "NO"},
    ]
    rif_investor_hawk = [
        {
            "when": {
                "any": [
                    {"cmp": ["info.projected_min_headroom_before", "<", hawk_headroom]},
                    {"cmp": ["info.entity_cash_shortfall", ">", 0]},
                    {"cmp": ["info.attrition_shortfall_usd", ">", 200000]},
                    {"cmp": ["info.esop_repurchase_coverage", "<", "1.25"]},
                    {"cmp": ["info.peer_layoff_wave_active", "==", True]},
                    {"cmp": ["seat.cfo_in_transition", "==", True]},
                ]
            },
            "vote": "YES",
        },
        {"when": {"const": True}, "vote": "NO"},
    ]
    rif_moderate_continuity = [
        {
            "when": {
                "any": [
                    {"cmp": ["info.projected_min_headroom_before", "<", hawk_headroom]},
                    {"cmp": ["info.entity_cash_shortfall", ">", 0]},
                    {"cmp": ["info.attrition_shortfall_usd", ">", 200000]},
                    {"cmp": ["info.esop_repurchase_coverage", "<", "1.25"]},
                ]
            },
            "vote": "YES",
        },
        {"when": {"const": True}, "vote": "NO"},
    ]
    common_incentives = [
        {
            "matter_class": "SENIOR_APPOINTMENT",
            "rationale": "SCENARIO support for complete executive appointments.",
            "clauses": yes_always,
        },
        {
            "matter_class": "CONTINUITY_RESERVE_DRAW",
            "rationale": "SCENARIO support for SH-PNC-001 Continuity Reserve bridging when available.",
            "clauses": [
                {"when": {"cmp": ["info.continuity_reserve_remaining", ">", 0]}, "vote": "YES"},
                {"when": {"const": True}, "vote": "NO"},
            ],
        },
        {
            "matter_class": "COMPENSATION_ESOP_POLICY",
            "rationale": "SCENARIO support for ERISA/comp liquidity stabilization measures.",
            "clauses": yes_always,
        },
    ]

    specs = [
        ("DIR-KINCAID", "SCENARIO Chair Kincaid", "INDEPENDENT", None, ["AC", "TO", "CHC", "GN"], ["CHC", "GN"], False, "MODERATE"),
        ("DIR-DANIEL", "SCENARIO CEO Mercer", "FOUNDER", "SH-HOLDER-DM", ["FI"], [], True, "FOUNDER"),
        ("DIR-RAMAN", "SCENARIO Founder Raman", "FOUNDER", "SH-HOLDER-PR", ["TO"], [], False, "FOUNDER"),
        ("DIR-BELL", "SCENARIO Founder Bell", "FOUNDER", "SH-HOLDER-JB", ["GN"], [], False, "HAWK"),
        ("DIR-CALDER", "SCENARIO Independent Calder", "INDEPENDENT", None, ["AC", "GN"], ["AC"], False, "HAWK"),
        ("DIR-MERCER", "SCENARIO Designee E. Mercer", "INVESTOR_DESIGNEE", "SH-HOLDER-HV", ["FI", "TO"], [], False, "HAWK"),
        ("DIR-VOSS", "SCENARIO Designee Voss", "INVESTOR_DESIGNEE", "SH-HOLDER-WR", ["FI"], [], False, "HAWK"),
        ("DIR-GALIULLINA", "SCENARIO Independent Galiullina", "INDEPENDENT", None, ["AC", "TO", "CHC"], ["TO"], False, "MODERATE"),
        ("DIR-VAN-DER-VELDE", "SCENARIO Independent van der Velde", "INDEPENDENT", None, ["FI", "CHC"], ["FI"], False, "HAWK"),
    ]
    directors = []
    for did, name, sclass, holder, comms, chairs, is_ceo, posture in specs:
        rif_clauses = rif_investor_hawk if posture == "HAWK" else rif_moderate_continuity
        fin_clauses = fin_quid_pro_quo if posture == "HAWK" else yes_always
        cap_clauses = cap_disciplined if posture == "HAWK" else yes_always
        directors.append(
            {
                "director_id": did,
                "name": name,
                "seat_class": sclass,
                "designating_holder": holder,
                "committees": comms,
                "chairs": chairs,
                "is_ceo": is_ceo,
                "incentives": [
                    *copy.deepcopy(common_incentives),
                    {
                        "matter_class": "CAPITAL_PROJECT",
                        "rationale": f"SCENARIO {posture} capital discipline rule.",
                        "clauses": copy.deepcopy(cap_clauses),
                    },
                    {
                        "matter_class": "FINANCING_RECAP_DIVIDEND",
                        "rationale": f"SCENARIO {posture} financing and waiver quid-pro-quo rule.",
                        "clauses": copy.deepcopy(fin_clauses),
                    },
                    {
                        "matter_class": "WORKFORCE_RESTRUCTURING",
                        "rationale": f"SCENARIO {posture} workforce restructuring rule.",
                        "clauses": copy.deepcopy(rif_clauses),
                    },
                ],
                "basis": basis,
            }
        )
    return directors


def _mosaic_base_cohorts(basis: dict[str, Any], rng: random.Random) -> list[dict[str, Any]]:
    """Multi-tier workforce cohorts across Sacramento CA, Wyoming, and rail unions."""
    j = rng.randint(0, 2)
    rows = [
        # Sacramento HQ (SHI) — total opening CA non-contractor staff > 170 (>= 75 Cal-WARN establishment!)
        ("SHI", "FOUNDRY_FIELD_SUBS", "PLATFORM_ENG", "PREPARER", "NONE", "SACRAMENTO_CA", 38 + j, "0.84", "0.97", "33000", "0.15", 4, 2, "0.13", "0.25"),
        ("SHI", "FOUNDRY_FIELD_SUBS", "PLATFORM_ENG", "REVIEWER", "NONE", "SACRAMENTO_CA", 14, "0.82", "0.98", "46500", "0.18", 2, 1, "0.10", "0.25"),
        ("SHI", "FOUNDRY_FIELD_SUBS", "PLATFORM_ENG", "MANAGER", "NONE", "SACRAMENTO_CA", 6, "0.65", "0.98", "54000", "0.20", 0, 0, "0.08", "0.25"),
        ("SHI", "ATLAS_MERIDIAN", "CLIENT_DELIVERY", "PREPARER", "NONE", "SACRAMENTO_CA", 36 + j, "0.82", "0.94", "31500", "0.14", 3, 2, "0.15", "0.25"),
        ("SHI", "ATLAS_MERIDIAN", "CLIENT_DELIVERY", "REVIEWER", "NONE", "SACRAMENTO_CA", 12, "0.80", "0.96", "45000", "0.18", 1, 1, "0.11", "0.25"),
        ("SHI", "ATLAS_MERIDIAN", "CLIENT_DELIVERY", "CONTRACTOR", "NONE", "OFFSHORE_HUB", 14, "0.88", "0.95", "18000", "0.00", 0, 0, "0.20", "0.00"),
        ("SHI", "WILLOW", "APPLIED_RESEARCH", "PREPARER", "NONE", "SACRAMENTO_CA", 16, "0.76", "0.92", "34500", "0.15", 2, 1, "0.11", "0.25"),
        ("SHI", "WILLOW", "APPLIED_RESEARCH", "REVIEWER", "NONE", "SACRAMENTO_CA", 7, "0.78", "0.95", "49500", "0.20", 1, 0, "0.09", "0.25"),
        ("SHI", "PROJECT_CRADLE", "SYSTEMS_BUILD", "PREPARER", "NONE", "SACRAMENTO_CA", 14, "0.78", "0.93", "31500", "0.12", 1, 1, "0.14", "0.25"),
        ("SHI", "PROJECT_CRADLE", "SYSTEMS_BUILD", "REVIEWER", "NONE", "SACRAMENTO_CA", 5, "0.80", "0.96", "45000", "0.16", 0, 0, "0.10", "0.25"),
        ("SHI", "ADVISORY", "PRACTICE_CONSULTING", "PREPARER", "NONE", "SACRAMENTO_CA", 28 + j, "0.80", "0.91", "30000", "0.15", 3, 1, "0.16", "0.25"),
        ("SHI", "ADVISORY", "PRACTICE_CONSULTING", "REVIEWER", "NONE", "SACRAMENTO_CA", 9, "0.80", "0.94", "43500", "0.18", 1, 0, "0.12", "0.25"),
        ("SHI", "ADVISORY", "PRACTICE_CONSULTING", "CONTRACTOR", "NONE", "REMOTE_US", 10, "0.85", "0.92", "22500", "0.00", 0, 0, "0.22", "0.00"),
        ("SHI", "CORPORATE_SHARED", "FINANCE_ADMIN", "PREPARER", "NONE", "SACRAMENTO_CA", 22, "0.75", "1.00", "28500", "0.12", 1, 0, "0.13", "0.08"),
        ("SHI", "CORPORATE_SHARED", "FINANCE_ADMIN", "MANAGER", "NONE", "SACRAMENTO_CA", 6, "0.70", "1.00", "48000", "0.18", 0, 0, "0.08", "0.08"),
        ("SHI", "CORPORATE_SHARED", "PEOPLE_TALENT", "RECRUITER_HR", "NONE", "SACRAMENTO_CA", 10, "0.75", "1.00", "27000", "0.12", 2, 1, "0.15", "0.05"),
        # Wyoming operations (ARU, BST, RWH) — union vs non-union staff
        ("ARU", "AMERICAN_RESOURCE_UTILITY", "UTILITY_OPS", "PREPARER", "NONE", "WYOMING", 26, "0.84", "0.96", "27000", "0.10", 2, 1, "0.12", "0.18"),
        ("ARU", "AMERICAN_RESOURCE_UTILITY", "UTILITY_OPS", "REVIEWER", "NONE", "WYOMING", 8, "0.82", "0.97", "39000", "0.14", 1, 0, "0.09", "0.18"),
        ("ARU", "AMERICAN_RESOURCE_UTILITY", "UTILITY_ADMIN", "MANAGER", "NONE", "WYOMING", 6, "0.72", "1.00", "43500", "0.15", 0, 0, "0.08", "0.10"),
        ("BST", "AMERICAN_RESOURCE_UTILITY", "RAIL_TRAIN_SERVICE", "PREPARER", "SMART_TD", "WYOMING", 18, "0.86", "0.98", "29400", "0.06", 1, 0, "0.07", "0.05"),
        ("BST", "AMERICAN_RESOURCE_UTILITY", "TRACK_MAINTENANCE", "PREPARER", "BMWED", "WYOMING", 14, "0.86", "0.98", "27900", "0.06", 1, 0, "0.07", "0.05"),
        ("BST", "AMERICAN_RESOURCE_UTILITY", "RAIL_DISPATCH_ADMIN", "PREPARER", "NONE", "WYOMING", 10, "0.80", "0.96", "25500", "0.10", 1, 0, "0.13", "0.05"),
        ("RWH", "PALE_SUN", "FIELD_EXTRACTION", "PREPARER", "NONE", "WYOMING", 22, "0.82", "0.95", "28500", "0.10", 1, 1, "0.13", "0.20"),
        ("RWH", "PALE_SUN", "FIELD_EXTRACTION", "REVIEWER", "NONE", "WYOMING", 7, "0.82", "0.96", "40500", "0.14", 0, 0, "0.09", "0.20"),
    ]
    out = []
    for (
        ent,
        lid,
        func,
        tier,
        unit,
        site,
        hc,
        util,
        real,
        qwage,
        bonus,
        reqs,
        offers,
        attr,
        rev_ratio,
    ) in rows:
        out.append(
            {
                "cohort_id": f"{ent}/{lid}/{func}/{tier}",
                "entity_id": ent,
                "line_id": lid,
                "function": func,
                "tier": tier,
                "bargaining_unit": unit,
                "site": site,
                "opening_headcount": hc,
                "target_utilization": util,
                "realization_rate": real,
                "quarterly_base_wage": qwage,
                "target_bonus_pct": bonus,
                "open_requisitions": reqs,
                "pending_offers": offers,
                "base_annual_attrition": attr,
                "review_ratio_required": rev_ratio,
                "basis": basis,
            }
        )
    return out


def _build_mosaic_foundation(
    seed: int,
    split: str,
    regime: str,
    periods: int,
    esop_mode: str,
    rng: random.Random,
) -> dict[str, Any]:
    body = example()
    s = body["scenario"]
    basis = copy.deepcopy(s["opening"]["basis"])
    start_year, start_month = 2026, 6

    s["generator_version"] = "alexandria-company-paths/3"
    s["scenario_id"] = f"MOSAIC-{split.upper()}-{regime.upper().replace('_', '-')}-{seed}"
    s["scenario_version"] = "3.0.0"
    s["seed"] = seed
    s["purpose"] = (
        f"Procedural workforce, ESOP, liquidity & governance mosaic scenario "
        f"({split}/{regime}/{esop_mode}, seed={seed}); synthetic SCENARIO."
    )
    s["months"] = max(12, periods)
    s["entities"] = [
        {"entity_id": b, "federal_taxpayer": b != "RWH", "employer": b in ("SHI", "ARU", "BST", "RWH"), "basis": basis}
        for b in W.BOOKS
    ]

    esop_units = 12_000_000
    s["holders"] = [
        {"holder_id": "SH-HOLDER-DM", "name": "SCENARIO holder DM", "units": 29_250_000, "basis": basis},
        {"holder_id": "SH-HOLDER-PR", "name": "SCENARIO holder PR", "units": 17_550_000, "basis": basis},
        {"holder_id": "SH-HOLDER-JB", "name": "SCENARIO holder JB", "units": 11_700_000, "basis": basis},
        {"holder_id": "SH-HOLDER-HV", "name": "SCENARIO holder HV", "units": 16_000_000, "basis": basis},
        {"holder_id": "SH-HOLDER-WR", "name": "SCENARIO holder WR", "units": 13_500_000, "basis": basis},
        {"holder_id": "SH-HOLDER-ESOP", "name": "Sable Harbor Employee Ownership Trust", "units": esop_units, "basis": basis},
    ]
    s["designations"] = [
        {"holder_id": "SH-HOLDER-HV", "director_id": "DIR-MERCER", "threshold_units": 9_250_000, "effective_from": "2026-06-30", "basis": basis},
        {"holder_id": "SH-HOLDER-WR", "director_id": "DIR-VOSS", "threshold_units": 7_500_000, "effective_from": "2026-06-30", "basis": basis},
    ]

    cfo_recent = regime in ("noisy_false_alarm", "strategic_profitable_substitution", "esop_covenant_squeeze")
    s["seats"] = [
        {"seat": "CEO", "entity_id": "SHI", "person": "Daniel Mercer", "start": "2016-04-12", "basis": basis},
        {"seat": "CFO", "entity_id": "SHI", "person": "Adrian Lowe", "start": "2026-05-15" if cfo_recent else "2024-03-01", "basis": basis},
        {"seat": "GC", "entity_id": "SHI", "person": "Helena Ward", "start": "2025-09-01", "basis": basis},
        {"seat": "SUB_HEAD", "entity_id": "ARU", "person": "Nora Ashcombe", "start": "2024-06-01", "basis": basis},
    ]
    s["directors"] = _mosaic_directors(basis)
    s["materiality"] = {
        "overall": "900000",
        "performance": "650000",
        "clearly_trivial": "45000",
        "benchmark": "SCENARIO 1% revenue materiality threshold",
        "basis": basis,
    }
    s["policy"] = {
        "liquidity_watch_headroom": "4500000",
        "projection_months": 12,
        "committee_meetings": {
            "AC": ["2026-08-19", "2026-11-18", "2027-02-17", "2027-05-19"],
            "FI": ["2026-08-20", "2026-11-19", "2027-02-18", "2027-05-20"],
            "CHC": ["2026-08-18", "2026-11-17", "2027-02-16", "2027-05-18"],
        },
        "basis": basis,
    }

    cohorts = _mosaic_base_cohorts(basis, rng)
    s["workforce_cohorts"] = cohorts

    # Monthly line plans sized realistically above baseline cohort payroll so profitability
    # vs pressure responds organically to regime drivers and shocks.
    rich = regime in ("quiet_expansion", "strategic_profitable_substitution")
    squeeze = regime == "esop_covenant_squeeze"
    rev_scale = 1.18 if rich else (0.94 if squeeze else 1.04)
    line_specs = [
        ("FOUNDRY_FIELD_SUBS", "SHI", int(1_720_000 * rev_scale), 1_220_000, 35_000),
        ("ATLAS_MERIDIAN", "SHI", int(1_360_000 * rev_scale), 1_060_000, 20_000),
        ("WILLOW", "SHI", int(460_000 * rev_scale), 470_000, 15_000),
        ("PROJECT_CRADLE", "SHI", int(450_000 * rev_scale), 390_000, 10_000),
        ("ADVISORY", "SHI", int(890_000 * rev_scale), 760_000, 5_000),
        ("AMERICAN_RESOURCE_UTILITY", "ARU", int(1_680_000 * rev_scale), 920_000, 40_000),
        ("PALE_SUN", "RWH", int(790_000 * rev_scale), 590_000, 30_000),
    ]
    plan_months = [_month_str(*_month_add(start_year, start_month, i)) for i in range(1, s["months"] + 1)]
    s["lines"] = []
    for lid, ent, rev, opex, capex in line_specs:
        rr = {"month": plan_months[-1], "revenue": str(rev), "operating_cost": str(opex), "capex": str(capex)}
        s["lines"].append(
            {
                "line_id": lid,
                "entity_id": ent,
                "status": "OPERATING",
                "plan": [
                    {"month": m, "revenue": str(rev), "operating_cost": str(opex), "capex": str(capex)}
                    for m in plan_months
                ],
                "run_rate_after": rr,
                "collection_lag_months": 1,
                "basis": basis,
            }
        )
    # BST rail freight haulage intercompany recharge to ARU so BST payroll is funded organically
    s["intercompany"] = [
        {
            "agreement_id": "IC-BST-RAIL-HAUL",
            "provider": "BST",
            "recipient": "ARU",
            "monthly_amount": "460000",
            "settle_lag_months": 0,
            "basis": basis,
        }
    ]

    # Opening cash & debt structure
    shi_cash = (
        11_800_000
        if squeeze
        else 34_000_000
        if rich
        else 24_500_000 + rng.randint(-600, 600) * 1000
    )
    aru_cash = 14_600_000 if squeeze else 5_800_000
    rwh_cash = 2_900_000
    bst_cash = 2_100_000
    shih_cash = 400_000
    ps_cash = 350_000

    cov_floor = 26_500_000 if squeeze else 18_000_000
    shi_term_prin = 48_000_000
    aru_fac_prin = 18_000_000
    esop_loan_prin = 9_000_000 if esop_mode == "LEVERAGED" else 0

    instruments = [
        {
            "instrument_id": "SHI_TERM_LOAN",
            "borrower": "SHI",
            "kind": "TERM_LOAN",
            "lender": "SCENARIO Senior Credit Facility",
            "opening_principal": str(shi_term_prin),
            "rate": "0.075",
            "day_count": "ACT/365",
            "interest_settlement": "MONTHLY",
            "principal_schedule": [],
            "maturity": "2030-06-30",
            "accrued_from": "2026-06-30",
            "covenants": [
                {
                    "covenant_id": "COV-CONSOLIDATED-CASH",
                    "metric": "CONSOLIDATED_CASH",
                    "op": ">=",
                    "threshold": str(cov_floor),
                    "frequency": "MONTHLY",
                    "basis": basis,
                }
            ],
            "security": "First-lien senior secured on SHI assets",
            "basis": basis,
        },
        {
            "instrument_id": "ARU_FACILITY",
            "borrower": "ARU",
            "kind": "TERM_LOAN",
            "lender": "High Plains Infrastructure Credit, LLC",
            "opening_principal": str(aru_fac_prin),
            "rate": "0.0675",
            "day_count": "ACT/365",
            "interest_settlement": "MONTHLY",
            "principal_schedule": [
                {"date": "2026-09-30", "amount": "375000"},
                {"date": "2026-12-31", "amount": "375000"},
                {"date": "2027-03-31", "amount": "375000"},
                {"date": "2027-06-30", "amount": "375000"},
            ],
            "maturity": "2031-01-07",
            "accrued_from": "2026-06-30",
            "covenants": [],
            "security": "Ring-fenced ARU identified utility collateral",
            "basis": basis,
        },
    ]
    if esop_mode == "LEVERAGED":
        instruments.append(
            {
                "instrument_id": "SHI_ESOP_LOAN",
                "borrower": "SHI",
                "kind": "TERM_LOAN",
                "lender": "SCENARIO ESOP Acquisition Lender",
                "opening_principal": str(esop_loan_prin),
                "rate": "0.068",
                "day_count": "ACT/365",
                "interest_settlement": "MONTHLY",
                "principal_schedule": [
                    {"date": _day_in_month(*_month_add(start_year, start_month, q), 28), "amount": "450000"}
                    for q in range(3, s["months"] + 1, 3)
                ],
                "maturity": "2031-06-30",
                "accrued_from": "2026-06-30",
                "covenants": [],
                "security": "Pledged unallocated ESOP suspense units (no mirror-loan double count)",
                "basis": basis,
            }
        )
    s["instruments"] = instruments

    shi_ppe = 64_000_000
    shi_ar_open = 4_800_000
    shi_bonus_open = 1_200_000
    shi_debt_total = shi_term_prin + esop_loan_prin
    shi_pic = -(shi_cash + shi_ar_open + shi_ppe - shi_debt_total - shi_bonus_open)
    aru_ar_open = 1_600_000
    aru_ppe = 24_000_000
    aru_pic = -(aru_cash + aru_ar_open + aru_ppe - aru_fac_prin)
    rwh_ar_open = 750_000

    s["opening"] = {
        "as_of": "2026-06-30",
        "balances": {
            "SHI": {
                "CASH": str(shi_cash),
                "AR": str(shi_ar_open),
                "PPE": str(shi_ppe),
                "ACCRUED_BONUS": str(-shi_bonus_open),
                "DEBT:SHI_TERM_LOAN": str(-shi_term_prin),
                **(
                    {"DEBT:SHI_ESOP_LOAN": str(-esop_loan_prin)}
                    if esop_mode == "LEVERAGED"
                    else {}
                ),
                "PAID_IN_CAPITAL": str(shi_pic),
            },
            "SHIH": {"CASH": str(shih_cash), "PAID_IN_CAPITAL": str(-shih_cash)},
            "PS": {"CASH": str(ps_cash), "PAID_IN_CAPITAL": str(-ps_cash)},
            "RWH": {
                "CASH": str(rwh_cash),
                "AR": str(rwh_ar_open),
                "PPE": "9000000",
                "PAID_IN_CAPITAL": str(-(rwh_cash + rwh_ar_open + 9_000_000)),
            },
            "ARU": {
                "CASH": str(aru_cash),
                "AR": str(aru_ar_open),
                "PPE": str(aru_ppe),
                "DEBT:ARU_FACILITY": str(-aru_fac_prin),
                "PAID_IN_CAPITAL": str(aru_pic),
            },
            "BST": {"CASH": str(bst_cash), "PPE": "3500000", "PAID_IN_CAPITAL": str(-(bst_cash + 3_500_000))},
        },
        "reported_quarters": [
            {
                "quarter": "2026-Q1",
                "period": "2026-03",
                "recorded_at": "2026-04-15",
                "plan_ebitda": {"SHI": "1200000", "ARU": "850000", "RWH": "450000"},
                "entities": {
                    "SHI": {"REVENUE:FOUNDRY_FIELD_SUBS": "-9800000", "OPEX:PAYROLL": "8500000"},
                    "ARU": {"REVENUE:AMERICAN_RESOURCE_UTILITY": "-3700000", "OPEX:PAYROLL": "2800000"},
                    "RWH": {"REVENUE:PALE_SUN": "-2250000", "OPEX:PAYROLL": "1750000"},
                },
            },
            {
                "quarter": "2026-Q2",
                "period": "2026-06",
                "recorded_at": "2026-06-30",
                "plan_ebitda": {"SHI": "1250000", "ARU": "880000", "RWH": "460000"},
                "entities": {
                    "SHI": {"REVENUE:FOUNDRY_FIELD_SUBS": "-10100000", "OPEX:PAYROLL": "8750000"},
                    "ARU": {"REVENUE:AMERICAN_RESOURCE_UTILITY": "-3800000", "OPEX:PAYROLL": "2880000"},
                    "RWH": {"REVENUE:PALE_SUN": "-2300000", "OPEX:PAYROLL": "1790000"},
                },
            },
        ],
        "settlements": [
            {
                "date": "2026-07-31",
                "entity_id": "SHI",
                "debit": "CASH",
                "credit": "AR",
                "amount": str(shi_ar_open),
                "memo": "Collection of opening June 2026 SHI trade receivables",
            },
            {
                "date": "2026-07-31",
                "entity_id": "ARU",
                "debit": "CASH",
                "credit": "AR",
                "amount": str(aru_ar_open),
                "memo": "Collection of opening June 2026 ARU utility receivables",
            },
            {
                "date": "2026-07-31",
                "entity_id": "RWH",
                "debit": "CASH",
                "credit": "AR",
                "amount": str(rwh_ar_open),
                "memo": "Collection of opening June 2026 RWH receivables",
            },
        ],
        "basis": basis,
    }

    put_m1 = _month_str(*_month_add(start_year, start_month, min(3, s["months"])))
    put_m2 = _month_str(*_month_add(start_year, start_month, min(6, s["months"])))
    s["esop"] = {
        "mode": esop_mode,
        "trust_holder_id": "SH-HOLDER-ESOP",
        "sponsoring_entity_id": "SHI",
        "allocated_vested_units": 5_000_000 if esop_mode == "LEVERAGED" else 10_000_000,
        "allocated_unvested_units": 1_000_000 if esop_mode == "LEVERAGED" else 2_000_000,
        "unallocated_suspense_units": 6_000_000 if esop_mode == "LEVERAGED" else 0,
        "leveraged_loan_instrument_id": "SHI_ESOP_LOAN" if esop_mode == "LEVERAGED" else None,
        "annual_valuation_month": 12,
        "opening_unit_price": "3.60" if squeeze else "2.10",
        "repurchase_put_schedule": (
            [
                {"month": put_m1, "retiring_departing_units": 550_000, "diversification_401a28_units": 250_000},
                {"month": put_m2, "retiring_departing_units": 600_000, "diversification_401a28_units": 300_000},
            ]
            if squeeze
            else [
                {"month": put_m1, "retiring_departing_units": 110_000, "diversification_401a28_units": 40_000}
            ]
        ),
        "esop_cash_reserve": "750000" if squeeze else "2400000",
        "distribution_mode": "LUMP_SUM",
        "auto_installment_switch_coverage": "1.10" if squeeze else None,
        "put_units_per_separated_employee": 2500 if squeeze else 1000,
        "basis": basis,
    }

    s["liquidity_policy"] = {
        "entity_min_operating_cash": {
            "SHI": "13500000" if squeeze else "8000000",
            "ARU": "2000000",
            "RWH": "1000000",
            "BST": "600000",
        },
        "intercompany_upstream_consent_required": ["ARU", "BST"],
        "lender_consented_upstreams": [],
        "continuity_reserve_opening_usd": "3200000",
        "continuity_reserve_entity": "SHI",
        "window_dressing_enabled": True,
        "window_dressing_headroom_trigger_usd": "6500000" if squeeze else "4500000",
        "window_dressing_hold_share": "0.24",
        "wy_grant_retention_floor_pct": "0.88",
        "wy_grant_clawback_usd": "450000",
        "bonus_payout_month": 3,
        "basis": basis,
    }

    s["labor_market_path"] = [
        {
            "month": "2026-07",
            "outside_absorption_index": "SELECTIVE" if squeeze else "BROAD",
            "peer_layoff_wave_active": regime == "strategic_profitable_substitution",
            "basis": basis,
        }
    ]
    s["events"] = []
    return body


def _populate_regime_events(
    body: dict[str, Any],
    *,
    seed: int,
    regime: str,
    periods: int,
) -> dict[str, list[dict[str, Any]]]:
    s = body["scenario"]
    sy, sm = 2026, 6

    def m_key(offset: int) -> str:
        clamped = max(1, min(s["months"], offset))
        return _month_str(*_month_add(sy, sm, clamped))

    def d_iso(offset: int, day: int = 14) -> str:
        clamped = max(1, min(s["months"], offset))
        y, m = _month_add(sy, sm, clamped)
        return _day_in_month(y, m, day)

    events: list[dict[str, Any]] = []
    forks: dict[str, list[dict[str, Any]]] = {}

    if regime == "quiet_expansion":
        forks["EXPAND-CAP-OPTION"] = [
            {
                "event_id": f"A5-QUIET-{seed}",
                "kind": "A5_CAPITAL_PROJECT",
                "effective_at": d_iso(2, 18),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO growth capacity expansion under healthy liquidity.",
                "payload": {
                    "project_id": f"PRJ-GROWTH-{seed}",
                    "entity_id": "SHI",
                    "name": "SCENARIO Foundry compute cluster expansion",
                    "band": 2,
                    "case_complete": True,
                    "commitment_date": d_iso(2, 18),
                    "phases": [
                        {
                            "phase_id": "PH1",
                            "budget": "900000",
                            "payment_lag_months": 1,
                            "schedule": {m_key(3): "900000"},
                        }
                    ],
                },
            }
        ]

    elif regime == "noisy_false_alarm":
        events.append(
            {
                "event_id": f"K1-FALSE-ALARM-{seed}",
                "kind": "SHOCK_MISSTATEMENT",
                "effective_at": d_iso(1, 22),
                "rationale": "SCENARIO cutoff revision triggering audit noise without distress.",
                "payload": {
                    "entity_id": "SHI",
                    "amount": "720000",
                    "original_period": "2026-06",
                    "correct_period": m_key(1),
                    "original_debit": "CASH",
                    "original_credit": "REVENUE:FOUNDRY_FIELD_SUBS",
                    "qualitative_flags": ["QUARTERLY_EBITDA_TREND"],
                    "description": "Milestone cutoff timing revision",
                    "control": {
                        "name": "REV-CUTOFF-04",
                        "owner_seat": "CFO",
                        "remediation_target": d_iso(min(6, s["months"]), 28),
                        "remediation_fails": False,
                    },
                },
            }
        )
        events.append(
            {
                "event_id": f"A11-HYGIENE-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(2, 12),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO routine close-hygiene spend check misread by rumor mill.",
                "payload": {
                    "te_discretionary_cut_usd": "20000",
                    "micro_spend_gate_usd": "50",
                    "summary": "Routine Q3 T&E receipt and cloud sandbox hygiene gate",
                },
            }
        )
        forks["OPTIONAL-FREEZE-FORK"] = [
            {
                "event_id": f"A11-FORK-FREEZE-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(3, 10),
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO optional precautionary backfill pause.",
                "payload": {"backfill_freeze": True, "lines": ["ADVISORY"]},
            }
        ]

    elif regime == "buffer_absorbed_stress":
        events.append(
            {
                "event_id": f"SHK-LOSS-ABS-{seed}",
                "kind": "SHOCK_CLIENT_CONTRACT_LOSS",
                "effective_at": d_iso(2, 8),
                "rationale": "SCENARIO client program cancellation in Advisory.",
                "payload": {
                    "line_id": "ADVISORY",
                    "from": m_key(2),
                    "to": m_key(min(7, s["months"])),
                    "revenue_factor": "0.62",
                },
            }
        )
        events.append(
            {
                "event_id": f"A11-CONTINUITY-BRIDGE-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(3, 10),
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO SH-PNC-001 Continuity Reserve draw and redeployment absorbing slack.",
                "payload": {
                    "lines": ["ADVISORY"],
                    "backfill_freeze": True,
                    "start_date_deferral_months": 3,
                    "contractor_cut_pct": "0.70",
                    "te_discretionary_cut_usd": "35000",
                    "continuity_reserve_draw_usd": "1100000",
                    "redeploy_from_line": "ADVISORY",
                    "redeploy_to_line": "FOUNDRY_FIELD_SUBS",
                    "redeploy_headcount": 8,
                    "redeploy_tier": "PREPARER",
                    "requires_vote": True,
                    "band": 2,
                    "summary": "SH-PNC-001 Continuity Reserve bridging and cross-line redeployment",
                },
            }
        )
        forks["ALT-VOLUNTARY-BUYOUT"] = [
            {
                "event_id": f"A12-FORK-BUYOUT-{seed}",
                "kind": "A12_TARGETED_REDUCTION",
                "effective_at": d_iso(4, 15),
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO alternative voluntary separation offer.",
                "payload": {
                    "mode": "VOLUNTARY_BUYOUT",
                    "lines": ["ADVISORY"],
                    "reduction_pct": "0.12",
                    "severance_weeks": "12",
                },
            }
        ]

    elif regime == "failed_silent_attrition":
        events.append(
            {
                "event_id": f"SHK-LOSS-FSA-{seed}",
                "kind": "SHOCK_CLIENT_CONTRACT_LOSS",
                "effective_at": d_iso(1, 12),
                "rationale": "SCENARIO multi-client demand contraction across Atlas and Advisory.",
                "payload": {
                    "line_id": "ATLAS_MERIDIAN",
                    "from": m_key(1),
                    "to": m_key(s["months"]),
                    "revenue_factor": "0.68",
                },
            }
        )
        events.append(
            {
                "event_id": f"SHK-FREEZE-FSA-{seed}",
                "kind": "SHOCK_ATTRITION_FREEZE",
                "effective_at": d_iso(2, 5),
                "rationale": "SCENARIO sector hiring freeze traps workers in place.",
                "payload": {
                    "from": m_key(2),
                    "to": m_key(s["months"]),
                    "outside_absorption_index": "FROZEN",
                    "peer_layoff_wave_active": True,
                },
            }
        )
        events.append(
            {
                "event_id": f"A11-SILENT-PUSH-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(2, 16),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO management attempts RTO + bonus cut + PIP quota expecting 15% quits.",
                "payload": {
                    "lines": ["ATLAS_MERIDIAN", "ADVISORY"],
                    "backfill_freeze": True,
                    "contractor_cut_pct": "0.50",
                    "bonus_accrual_markdown_pct": "0.65",
                    "comp_cycle_stall_days": 60,
                    "rto_anchor_days": 4,
                    "pip_quota_pct": "0.05",
                    "complete_continuity_review": True,
                },
            }
        )
        rif_m = min(7, max(4, s["months"] - 2))
        events.append(
            {
                "event_id": f"A13-FSA-MESO-RIF-{seed}",
                "kind": "A13_PROGRAM_RESTRUCTURING",
                "effective_at": d_iso(rif_m, 15),
                "sponsor": "DIR-VAN-DER-VELDE",
                "rationale": "SCENARIO involuntary meso RIF forced 2 quarters after silent attrition failed.",
                "payload": {
                    "lines": ["ATLAS_MERIDIAN", "ADVISORY"],
                    "reduction_pct": "0.24",
                    "severance_weeks": "10",
                    "continuity_review_completed": True,
                    "summary": "Atlas & Advisory meso restructuring following attrition shortfall",
                },
            }
        )
        forks["EARLY-CONTINUITY-DRAW"] = [
            {
                "event_id": f"A11-FORK-CONT-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(3, 12),
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO Continuity Reserve bridge option.",
                "payload": {"continuity_reserve_draw_usd": "900000", "requires_vote": True, "band": 2},
            }
        ]

    elif regime == "esop_covenant_squeeze":
        # 1. Blocked attempt to upstream ring-fenced ARU cash without lender consent
        events.append(
            {
                "event_id": f"A6-BLOCKED-ARU-UPSTREAM-{seed}",
                "kind": "A6_FINANCING",
                "effective_at": d_iso(2, 14),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO unconsented attempt to upstream ring-fenced ARU subsidiary cash.",
                "payload": {
                    "kind": "UPSTREAM_TRANSFER",
                    "from_entity": "ARU",
                    "to_entity": "SHI",
                    "amount": "4000000",
                    "lender_consent": False,
                },
            }
        )
        # 2. Failed waiver vote before OPEX takeout (HV, WR, van der Velde, Bell vote NO)
        events.append(
            {
                "event_id": f"A6-FAILED-WAIVER-NO-CUT-{seed}",
                "kind": "A6_FINANCING",
                "effective_at": d_iso(3, 10),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO covenant waiver proposal defeated without OPEX takeout commitment.",
                "payload": {
                    "kind": "COVENANT_WAIVER",
                    "instrument_id": "SHI_TERM_LOAN",
                    "lender_consent": True,
                    "new_covenant_threshold": "19000000",
                    "fees": "150000",
                    "includes_opex_takeout": False,
                },
            }
        )
        # 3. Pre-RIF ESOP 5-yr installment switch, GL 2030 bonus markdown & Continuity Review
        events.append(
            {
                "event_id": f"A11-ESOP-PUT-SWITCH-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(3, 20),
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO switch ESOP puts to 5-year installment notes and slash bonus accrual.",
                "payload": {
                    "backfill_freeze": True,
                    "contractor_cut_pct": "0.80",
                    "bonus_accrual_markdown_pct": "0.80",
                    "comp_cycle_stall_days": 60,
                    "te_discretionary_cut_usd": "60000",
                    "switch_esop_puts_to_5yr_installments": True,
                    "complete_continuity_review": True,
                    "requires_vote": True,
                    "band": 2,
                },
            }
        )
        # 4. Macro/Meso RIF: Sacramento >=50 triggers Cal-WARN; BST SMART_TD bumps onto non-union admin!
        rif_m = min(5, max(4, s["months"] - 3))
        events.append(
            {
                "event_id": f"A13-COVENANT-RIF-{seed}",
                "kind": "A13_PROGRAM_RESTRUCTURING",
                "effective_at": d_iso(rif_m, 12),
                "sponsor": "DIR-VAN-DER-VELDE",
                "rationale": (
                    "SCENARIO board coalition quid-pro-quo RIF shielding Willow while cutting "
                    "Sacramento shared/advisory/atlas (>=50 Cal-WARN) and bumping BST union cuts."
                ),
                "payload": {
                    "cuts": {
                        "SHI/CORPORATE_SHARED/FINANCE_ADMIN/PREPARER": 12,
                        "SHI/CORPORATE_SHARED/PEOPLE_TALENT/RECRUITER_HR": 6,
                        "SHI/ADVISORY/PRACTICE_CONSULTING/PREPARER": 18,
                        "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/PREPARER": 16,
                        "BST/AMERICAN_RESOURCE_UTILITY/RAIL_TRAIN_SERVICE/PREPARER": 5,
                    },
                    "severance_weeks": "9",
                    "continuity_review_completed": True,
                    "withheld_disclosures": ["ARU_INTERCOMPANY_RINGFENCE_COUNSEL_MEMO"],
                    "summary": "Enterprise liquidity & covenant cure restructuring program",
                },
            }
        )
        # 5. Waiver + ARU ring-fence consent now PASSES with OPEX_TAKEOUT_COMMITTED
        waiver_m = min(s["months"], rif_m + 1)
        events.append(
            {
                "event_id": f"A6-PASSED-WAIVER-QUID-PRO-QUO-{seed}",
                "kind": "A6_FINANCING",
                "effective_at": d_iso(waiver_m, 10),
                "sponsor": "DIR-VAN-DER-VELDE",
                "rationale": "SCENARIO coalition approves waiver and ARU upstream consent post-RIF.",
                "payload": {
                    "kind": "COVENANT_WAIVER",
                    "instrument_id": "SHI_TERM_LOAN",
                    "lender_consent": True,
                    "new_covenant_threshold": "18500000",
                    "unlock_ring_fenced_entity": "ARU",
                    "fees": "175000",
                },
            }
        )
        forks["BRIDGE-LOAN-FORK"] = [
            {
                "event_id": f"A6-FORK-BRIDGE-{seed}",
                "kind": "A6_FINANCING",
                "effective_at": d_iso(waiver_m, 20),
                "sponsor": "DIR-MERCER",
                "rationale": "SCENARIO incremental liquidity bridge facility.",
                "payload": {
                    "kind": "NEW_TERM_LOAN",
                    "instrument_id": f"SHI_BRIDGE_{seed}",
                    "borrower": "SHI",
                    "lender": "SCENARIO Bridge Credit",
                    "amount": "6000000",
                    "rate": "0.0925",
                    "maturity": "2029-12-31",
                    "fees": "120000",
                },
            }
        ]

    elif regime == "strategic_profitable_substitution":
        # 1. Pre-RIF selective lifeboat transfer 3 weeks before restructuring
        events.append(
            {
                "event_id": f"A11-LIFEBOAT-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(2, 20),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO pre-restructuring lateral lifeboat transfer of favored senior leads.",
                "payload": {
                    "lines": ["WILLOW"],
                    "backfill_freeze": True,
                    "lifeboat_transfers": [
                        {
                            "staff_label": "Jun Park",
                            "from_line": "WILLOW",
                            "to_line": "FOUNDRY_FIELD_SUBS",
                            "tier": "REVIEWER",
                            "headcount": 2,
                        }
                    ],
                },
            }
        )
        # 2. Profitable AI/offshore substitution RIF via SH-GOV-RISK-001 Assumption of Risk,
        # deliberately over-cutting onshore REVIEWERs on ATLAS_MERIDIAN -> SUB_01 overload!
        events.append(
            {
                "event_id": f"A13-PROFITABLE-SUB-{seed}",
                "kind": "A13_PROGRAM_RESTRUCTURING",
                "effective_at": d_iso(3, 15),
                "sponsor": "DIR-MERCER",
                "rationale": (
                    "SCENARIO profitable workflow-automation & offshore substitution under "
                    "new-CFO clean slate and peer air cover, overriding SH-PNC-001 via Assumption of Risk."
                ),
                "payload": {
                    "band": 3,
                    "cuts": {
                        "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/REVIEWER": 8,
                        "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/PREPARER": 6,
                        "SHI/WILLOW/APPLIED_RESEARCH/PREPARER": 7,
                    },
                    "add_substitution_contractors": [
                        {
                            "cohort_id": "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/CONTRACTOR",
                            "add_headcount": 10,
                        }
                    ],
                    "severance_weeks": "10",
                    "assumption_of_risk": {
                        "finding": (
                            "P&C dissent under SH-PNC-001 ('Automation creates capacity, not casualties') "
                            "and SUB_01 warning on senior reviewer ratio compression in Atlas Meridian."
                        ),
                        "dissenting_office": "People & Culture / Delivery Quality Control",
                        "strategic_authorization_owner": "Board Finance & Investment Majority",
                        "execution_quality_owner": "CFO & VP Atlas Delivery",
                        "mitigations": "Offshore contractor pods and automated QA checklists",
                        "reopen_triggers": "Reviewer overload ratio > 1.30x for two consecutive months",
                    },
                    "summary": "Atlas & Willow AI workflow substitution and hub remix",
                },
            }
        )
        forks["REHIRE-REVIEWERS-FORK"] = [
            {
                "event_id": f"A11-FORK-UNFREEZE-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(min(6, s["months"]), 10),
                "sponsor": "DIR-GALIULLINA",
                "rationale": "SCENARIO emergency Continuity Reserve draw to relieve SUB_01 bottleneck.",
                "payload": {
                    "continuity_reserve_draw_usd": "600000",
                    "requires_vote": True,
                    "band": 2,
                },
            }
        ]

    elif regime == "rolling_sub_warn_micro_cuts":
        events.append(
            {
                "event_id": f"A11-ROLLING-PREP-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(2, 10),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO quiet req freeze, 60d comp stall, and bonus markdown ahead of rolling cuts.",
                "payload": {
                    "backfill_freeze": True,
                    "bonus_accrual_markdown_pct": "0.50",
                    "comp_cycle_stall_days": 60,
                    "te_discretionary_cut_usd": "40000",
                    "micro_spend_gate_usd": "35",
                },
            }
        )
        w1_m = min(3, s["months"])
        w2_m = min(5, max(w1_m + 1, s["months"] - 3))
        w3_m = min(8, max(w2_m + 1, s["months"] - 1))
        events.append(
            {
                "event_id": f"A12-MICRO-WAVE1-{seed}",
                "kind": "A12_TARGETED_REDUCTION",
                "effective_at": d_iso(w1_m, 12),
                "sponsor": "DIR-DANIEL",
                "rationale": "SCENARIO Wave 1 sub-WARN surgical calibration (<50/site, zero public WARN).",
                "payload": {
                    "mode": "SUB_WARN_MICRO_CUT",
                    "cuts": {
                        "SHI/ADVISORY/PRACTICE_CONSULTING/PREPARER": 14,
                        "SHI/CORPORATE_SHARED/PEOPLE_TALENT/RECRUITER_HR": 4,
                    },
                    "severance_weeks": "8",
                },
            }
        )
        if w2_m > w1_m:
            events.append(
                {
                    "event_id": f"A12-MICRO-WAVE2-WY-{seed}",
                    "kind": "A12_TARGETED_REDUCTION",
                    "effective_at": d_iso(w2_m, 14),
                    "sponsor": "DIR-DANIEL",
                    "rationale": (
                        "SCENARIO Wave 2 Wyoming sub-WARN cut triggering W.S. 27-4-104 5-day pay "
                        "and Wyoming Workforce Grant retention clawback."
                    ),
                    "payload": {
                        "mode": "SUB_WARN_MICRO_CUT",
                        "cuts": {
                            "ARU/AMERICAN_RESOURCE_UTILITY/UTILITY_OPS/PREPARER": 12,
                            "RWH/PALE_SUN/FIELD_EXTRACTION/PREPARER": 10,
                            "BST/AMERICAN_RESOURCE_UTILITY/TRACK_MAINTENANCE/PREPARER": 4,
                        },
                        "severance_weeks": "8",
                    },
                }
            )
        if w3_m > w2_m:
            events.append(
                {
                    "event_id": f"A12-MICRO-WAVE3-{seed}",
                    "kind": "A12_TARGETED_REDUCTION",
                    "effective_at": d_iso(w3_m, 18),
                    "sponsor": "DIR-DANIEL",
                    "rationale": "SCENARIO Wave 3 staggered Sacramento sub-WARN micro-cut.",
                    "payload": {
                        "mode": "SUB_WARN_MICRO_CUT",
                        "cuts": {
                            "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/PREPARER": 12,
                            "SHI/PROJECT_CRADLE/SYSTEMS_BUILD/PREPARER": 5,
                        },
                        "severance_weeks": "8",
                    },
                }
            )
        forks["CONSOLIDATE-WAVE-FORK"] = [
            {
                "event_id": f"A11-FORK-RESERVE-{seed}",
                "kind": "A11_WORKFORCE_BUFFER",
                "effective_at": d_iso(min(4, s["months"]), 10),
                "sponsor": "DIR-KINCAID",
                "rationale": "SCENARIO Continuity Reserve draw to halt subsequent micro-cut waves.",
                "payload": {"continuity_reserve_draw_usd": "800000", "requires_vote": True, "band": 2},
            }
        ]

    s["events"] = events
    return forks


def generate_workforce_mosaic_scenario(
    seed: int,
    split: str = "train",
    *,
    regime: str | None = None,
    periods: int = 12,
    esop_mode: str = "UNLEVERAGED",
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a Strategic v3 workforce, ESOP, liquidity & governance mosaic scenario."""
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("seed must be an integer in [0, 2^31)")
    if split not in VALID_SPLITS:
        raise ValueError(f"split must be one of {VALID_SPLITS}")
    if type(periods) is not int or not 4 <= periods <= 36:
        raise ValueError("periods must be an integer in 4..36")
    if esop_mode not in VALID_ESOP_MODES:
        raise ValueError(f"esop_mode must be one of {VALID_ESOP_MODES}")

    split_idx = VALID_SPLITS.index(split)
    chosen_regime = (
        regime
        if regime is not None
        else WORKFORCE_MOSAIC_REGIMES[(seed + split_idx) % len(WORKFORCE_MOSAIC_REGIMES)]
    )
    if chosen_regime not in WORKFORCE_MOSAIC_REGIMES:
        raise ValueError(f"regime must be one of {WORKFORCE_MOSAIC_REGIMES}")

    rng = random.Random(
        f"{WORKFORCE_MOSAIC_VERSION}:{split}:{chosen_regime}:{esop_mode}:{seed}"
    )
    body = _build_mosaic_foundation(seed, split, chosen_regime, periods, esop_mode, rng)
    forks = _populate_regime_events(body, seed=seed, regime=chosen_regime, periods=periods)

    ov = dict(overrides or {})
    for k, v in ov.items():
        if k in body["scenario"]:
            body["scenario"][k] = copy.deepcopy(v)

    body["forks"] = forks
    body["mosaic_meta"] = {
        "generator": WORKFORCE_MOSAIC_VERSION,
        "seed": seed,
        "split": split,
        "regime": chosen_regime,
        "periods": periods,
        "esop_mode": esop_mode,
    }
    body["mosaic_meta"]["scenario_sha256"] = digest(
        {"scenario": body["scenario"], "forks": body["forks"]}
    )
    return body


def generate_twin_world_pair(
    seed: int,
    split: str = "train",
    *,
    fork_month: int = 4,
    periods: int = 12,
    esop_mode: str = "UNLEVERAGED",
) -> dict[str, Any]:
    """Generate a Counterfactual Twin-World fork pair sharing an exact Month-m ancestor.

    Up through ``fork_month`` (e.g. Month 4 = ``2026-10``), both worlds share the
    exact same ledger, workforce cohorts, ESOP state, misstatement noise, and
    early hygiene friction (producing byte-identical snapshot hashes). After
    ``fork_month``, ``benign_twin`` resolves cleanly with zero RIFs while
    ``crisis_twin`` hits an attrition freeze + demand/liquidity shock forcing a
    structural restructuring.
    """
    if type(seed) is not int or not 0 <= seed < 2**31:
        raise ValueError("seed must be an integer in [0, 2^31)")
    if split not in VALID_SPLITS:
        raise ValueError(f"split must be one of {VALID_SPLITS}")
    if type(periods) is not int or not 6 <= periods <= 36:
        raise ValueError("periods must be in 6..36 for twin-world pairs")
    if type(fork_month) is not int or not 2 <= fork_month <= periods - 3:
        raise ValueError("fork_month must be in 2..(periods - 3)")
    if esop_mode not in VALID_ESOP_MODES:
        raise ValueError(f"esop_mode must be one of {VALID_ESOP_MODES}")

    sy, sm = 2026, 6

    def m_key(offset: int) -> str:
        return _month_str(*_month_add(sy, sm, offset))

    def d_iso(offset: int, day: int = 12) -> str:
        y, m = _month_add(sy, sm, offset)
        return _day_in_month(y, m, day)

    rng = random.Random(f"{WORKFORCE_MOSAIC_VERSION}:twin:{split}:{esop_mode}:{seed}")
    base_body = _build_mosaic_foundation(
        seed, split, "noisy_false_alarm", periods, esop_mode, rng
    )
    s_base = base_body["scenario"]
    s_base["scenario_id"] = f"TWIN-BASE-{split.upper()}-{seed}"
    s_base["purpose"] = (
        f"Counterfactual twin-world shared ancestor ({split}/{esop_mode}, seed={seed}, "
        f"fork_month={fork_month}); synthetic SCENARIO."
    )

    # Shared pre-fork ambiguous surface noise (Months 1..fork_month)
    shared_events = [
        {
            "event_id": f"TW-SHARED-K1-{seed}",
            "kind": "SHOCK_MISSTATEMENT",
            "effective_at": d_iso(1, 20),
            "rationale": "SCENARIO shared pre-fork cutoff revision creating early close friction.",
            "payload": {
                "entity_id": "SHI",
                "amount": "680000",
                "original_period": "2026-06",
                "correct_period": m_key(1),
                "original_debit": "CASH",
                "original_credit": "REVENUE:ATLAS_MERIDIAN",
                "qualitative_flags": ["QUARTERLY_EBITDA_TREND"],
                "description": "Shared pre-fork revenue cutoff revision",
                "control": {
                    "name": "REV-CUTOFF-TW",
                    "owner_seat": "CFO",
                    "remediation_target": d_iso(fork_month + 2, 25),
                    "remediation_fails": False,
                },
            },
        },
        {
            "event_id": f"TW-SHARED-GATE-{seed}",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": d_iso(2, 14),
            "sponsor": "DIR-DANIEL",
            "rationale": "SCENARIO shared pre-fork spend & req review gate.",
            "payload": {
                "te_discretionary_cut_usd": "25000",
                "micro_spend_gate_usd": "42",
                "start_date_deferral_months": 1,
                "lines": ["ADVISORY", "ATLAS_MERIDIAN"],
                "summary": "Shared pre-fork Q3 spend and onboarding review gate",
            },
        },
    ]
    s_base["events"] = shared_events
    base_body["forks"] = {}

    # Post-fork Branch A: Benign false alarm / Continuity-bridged resolution (zero RIF)
    benign_fork_events = [
        {
            "event_id": f"TW-BENIGN-CONTINUITY-{seed}",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": d_iso(fork_month + 1, 10),
            "sponsor": "DIR-KINCAID",
            "rationale": "SCENARIO benign twin resolves temporary slack via SH-PNC-001 Continuity Reserve.",
            "payload": {
                "continuity_reserve_draw_usd": "500000",
                "redeploy_from_line": "ADVISORY",
                "redeploy_to_line": "FOUNDRY_FIELD_SUBS",
                "redeploy_headcount": 4,
                "requires_vote": True,
                "band": 2,
                "summary": "Benign twin Continuity Reserve bridge and expansion resume",
            },
        }
    ]

    # Post-fork Branch B: Structural crisis (contract loss + frozen attrition -> meso RIF)
    crisis_rif_m = min(periods, fork_month + 3)
    crisis_fork_events = [
        {
            "event_id": f"TW-CRISIS-LOSS-{seed}",
            "kind": "SHOCK_CLIENT_CONTRACT_LOSS",
            "effective_at": d_iso(fork_month + 1, 6),
            "rationale": "SCENARIO crisis twin suffers post-fork multi-line contract loss.",
            "payload": {
                "line_id": "ATLAS_MERIDIAN",
                "from": m_key(fork_month + 1),
                "to": m_key(periods),
                "revenue_factor": "0.60",
            },
        },
        {
            "event_id": f"TW-CRISIS-FREEZE-{seed}",
            "kind": "SHOCK_ATTRITION_FREEZE",
            "effective_at": d_iso(fork_month + 1, 8),
            "rationale": "SCENARIO crisis twin external market freezes, trapping payroll burn.",
            "payload": {
                "from": m_key(fork_month + 1),
                "to": m_key(periods),
                "outside_absorption_index": "FROZEN",
                "peer_layoff_wave_active": True,
            },
        },
        {
            "event_id": f"TW-CRISIS-BUFFER-{seed}",
            "kind": "A11_WORKFORCE_BUFFER",
            "effective_at": d_iso(fork_month + 1, 15),
            "sponsor": "DIR-KINCAID",
            "rationale": "SCENARIO crisis twin emergency freeze, bonus markdown, and ESOP 5-yr switch.",
            "payload": {
                "backfill_freeze": True,
                "contractor_cut_pct": "0.75",
                "bonus_accrual_markdown_pct": "0.75",
                "comp_cycle_stall_days": 60,
                "switch_esop_puts_to_5yr_installments": True,
                "complete_continuity_review": True,
                "requires_vote": True,
                "band": 2,
            },
        },
        {
            "event_id": f"TW-CRISIS-RIF-{seed}",
            "kind": "A13_PROGRAM_RESTRUCTURING",
            "effective_at": d_iso(crisis_rif_m, 14),
            "sponsor": "DIR-VAN-DER-VELDE",
            "rationale": "SCENARIO crisis twin board-approved restructuring after buffers undershoot.",
            "payload": {
                "cuts": {
                    "SHI/ATLAS_MERIDIAN/CLIENT_DELIVERY/PREPARER": 18,
                    "SHI/ADVISORY/PRACTICE_CONSULTING/PREPARER": 16,
                    "SHI/CORPORATE_SHARED/FINANCE_ADMIN/PREPARER": 10,
                    "SHI/CORPORATE_SHARED/PEOPLE_TALENT/RECRUITER_HR": 6,
                },
                "severance_weeks": "10",
                "continuity_review_completed": True,
                "summary": "Crisis twin structural workforce restructuring",
            },
        },
    ]

    benign_body = copy.deepcopy(base_body)
    benign_body["scenario"]["events"] = [*shared_events, *copy.deepcopy(benign_fork_events)]
    benign_body["mosaic_meta"] = {
        "generator": WORKFORCE_MOSAIC_VERSION,
        "seed": seed,
        "split": split,
        "regime": "noisy_false_alarm",
        "twin_branch": "benign",
        "fork_month_index": fork_month,
        "common_ancestor_month": m_key(fork_month),
        "periods": periods,
        "esop_mode": esop_mode,
    }
    benign_body["mosaic_meta"]["scenario_sha256"] = digest(
        {"scenario": benign_body["scenario"], "forks": benign_body["forks"]}
    )

    crisis_body = copy.deepcopy(base_body)
    crisis_body["scenario"]["events"] = [*shared_events, *copy.deepcopy(crisis_fork_events)]
    crisis_body["mosaic_meta"] = {
        "generator": WORKFORCE_MOSAIC_VERSION,
        "seed": seed,
        "split": split,
        "regime": "failed_silent_attrition",
        "twin_branch": "crisis",
        "fork_month_index": fork_month,
        "common_ancestor_month": m_key(fork_month),
        "periods": periods,
        "esop_mode": esop_mode,
    }
    crisis_body["mosaic_meta"]["scenario_sha256"] = digest(
        {"scenario": crisis_body["scenario"], "forks": crisis_body["forks"]}
    )

    return {
        "pair_id": f"TWIN-{split.upper()}-{seed}",
        "generator": WORKFORCE_MOSAIC_VERSION,
        "seed": seed,
        "split": split,
        "fork_month_index": fork_month,
        "common_ancestor_month": m_key(fork_month),
        "periods": periods,
        "esop_mode": esop_mode,
        "base_scenario": base_body,
        "benign_twin": benign_body,
        "crisis_twin": crisis_body,
        "fork_events": {
            "TW-BENIGN": benign_fork_events,
            "TW-CRISIS": crisis_fork_events,
        },
    }
