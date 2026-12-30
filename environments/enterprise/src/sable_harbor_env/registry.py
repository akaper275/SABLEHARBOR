"""Optional Gymnasium registry for Sable Harbor environments.

Kept separate from ``sable_harbor_env.__init__`` so the core package stays
independent of Gymnasium and NumPy.
"""

from __future__ import annotations

ENV_SPECS: tuple[tuple[str, str, dict], ...] = (
    ("SableHarbor/CompanyWorkflow-v1", "sable_harbor_env.company_gym:CompanyWorkflowEnv", {}),
    ("SableHarbor/WholeCompany-v4", "sable_harbor_env.whole_company_gym:WholeCompanyEnv", {}),
    (
        "SableHarbor/UnifiedCompany-v3",
        "sable_harbor_env.strategic.unified_gym:UnifiedCompanyEnv",
        {"procedural": True},
    ),
    ("SableHarbor/TPAExamination-v1", "sable_harbor_env.tpa.gym_env:TPAExaminationEnv", {}),
    (
        "SableHarbor/TPAExamination-v2",
        "sable_harbor_env.tpa.gym_env:TPAExaminationEnv",
        {"mode": "dual", "operating_policy": "adversarial", "client_mode": "PARTIAL"},
    ),
    (
        "SableHarbor/SocioTechnical-v1",
        "sable_harbor_env.sociotechnical.gym_env:SocioTechnicalGymEnv",
        {"lens": "workforce_stability"},
    ),
)


def register_gym_envs() -> list[str]:
    """Register all Sable Harbor Gymnasium environments idempotently."""
    import gymnasium as gym

    ids: list[str] = []
    for env_id, entry_point, kwargs in ENV_SPECS:
        ids.append(env_id)
        if env_id not in gym.envs.registry:
            gym.register(id=env_id, entry_point=entry_point, kwargs=kwargs)
    return ids
