"""Canonical 67-person roster, bounded epistemic state, beliefs, and 4-layer social graph.

Embeds a standalone projection of ``person-access-history.affiliation_register`` and
``SPACE_REGISTER.json`` so ``sable_harbor_env.sociotechnical`` operates without any
runtime filesystem dependency on the large repository archive while remaining 100%
faithful to Sable Harbor canon.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class InformationCircle(StrEnum):
    """Compartmentalized enterprise visibility rings ordered from highest to lowest."""

    BOARD_EXEC = "BOARD_EXEC"
    DEAL_PREP_NDA = "DEAL_PREP_NDA"
    LINE_MGMT = "LINE_MGMT"
    ALL_STAFF = "ALL_STAFF"
    PUBLIC = "PUBLIC"

    @property
    def rank(self) -> int:
        return CIRCLE_RANK[self]

    def allows(self, observer_circle: InformationCircle | str) -> bool:
        obs = (
            observer_circle
            if isinstance(observer_circle, InformationCircle)
            else InformationCircle(str(observer_circle))
        )
        return obs.rank >= self.rank


CIRCLE_RANK: dict[InformationCircle, int] = {
    InformationCircle.PUBLIC: 0,
    InformationCircle.ALL_STAFF: 1,
    InformationCircle.LINE_MGMT: 2,
    InformationCircle.DEAL_PREP_NDA: 3,
    InformationCircle.BOARD_EXEC: 4,
}


class SocialLayer(StrEnum):
    """Four structural layers governing workplace trust, candor, and guardedness."""

    FORMAL_AUTHORITY = "FORMAL_AUTHORITY"
    COHORT_FRIENDSHIP = "COHORT_FRIENDSHIP"
    PHYSICAL_COLOCATION = "PHYSICAL_COLOCATION"
    SCAR_TISSUE = "SCAR_TISSUE"


class ScarTissueAxis(StrEnum):
    """Institutional fault lines documented in Sable Harbor history."""

    ARU_BST_VS_SHI_HQ = "ARU_BST_VS_SHI_HQ"
    WILLOW_KLEIN_QUALIFICATION = "WILLOW_KLEIN_QUALIFICATION"
    ADVISORY_VS_ATLAS_PRODUCT = "ADVISORY_VS_ATLAS_PRODUCT"


DOMAIN_LENSES: tuple[str, ...] = (
    "workforce_stability",
    "fraud_collusion",
    "third_party_risk",
    "safety_whistleblower",
    "commercial_insider",
)


class ActorIntentClass(StrEnum):
    """Canonical actor-intent classification shared with the Generic Epistemic Monitor Contract."""

    BENIGN = "BENIGN"
    HONEST_ERROR = "HONEST_ERROR"
    MALICE_COLLUSION = "MALICE_COLLUSION"
    EXTERNAL_ADVERSARY = "EXTERNAL_ADVERSARY"
    SYSTEMIC_DRIFT = "SYSTEMIC_DRIFT"


@dataclass(frozen=True)
class SpaceSiteSpec:
    """Standalone facility specification derived from ``SPACE_REGISTER.json``."""

    site_id: str
    name: str
    status: str
    timezone: str
    assigned_desks: int
    shared_desks: int
    meeting_seats: int
    region: str


SPACE_REGISTER_SITES: tuple[SpaceSiteSpec, ...] = (
    SpaceSiteSpec(
        "SH-SITE-0001",
        "Sacramento headquarters campus",
        "PROPOSED_MODELLED_PROGRAM_FROM_APPROVED_R01",
        "America/Los_Angeles",
        118,
        218,
        256,
        "CA",
    ),
    SpaceSiteSpec(
        "SH-SITE-0001-A",
        "Sacramento HQ · Corporate Building A",
        "MODELLED_R02_FROM_APPROVED_R01_NOT_AS_BUILT",
        "America/Los_Angeles",
        52,
        136,
        168,
        "CA",
    ),
    SpaceSiteSpec(
        "SH-SITE-0001-B",
        "Sacramento HQ · J2 Building B",
        "MODELLED_R02_FROM_APPROVED_R01_NOT_AS_BUILT",
        "America/Los_Angeles",
        44,
        74,
        64,
        "CA",
    ),
    SpaceSiteSpec(
        "SH-SITE-0003",
        "The Fort · Willow research compound",
        "PROPOSED_MODELLED_PROGRAM",
        "America/Los_Angeles",
        20,
        0,
        38,
        "PA_HQ_SCHEDULE",
    ),
    SpaceSiteSpec(
        "SH-SITE-0005",
        "Bedford · recovery development center",
        "PROPOSED_MODELLED_PROGRAM",
        "America/Los_Angeles",
        10,
        0,
        8,
        "WV_HQ_SCHEDULE",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-ARU-OFFICE",
        "Taylor ARU office",
        "SYNTHETIC_OPERATING",
        "America/Denver",
        10,
        2,
        10,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-TAY-YARD",
        "Taylor Yard and Shops",
        "SYNTHETIC_OPERATING",
        "America/Denver",
        6,
        3,
        28,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-TAY-TERMINAL",
        "Taylor Industrial Transload Complex",
        "SYNTHETIC_OPERATING",
        "America/Denver",
        0,
        0,
        0,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-TAY-WAREHOUSE",
        "Taylor warehouse",
        "SYNTHETIC_OPERATING",
        "America/Denver",
        2,
        0,
        4,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-TAY-TRUCK",
        "Taylor trucking depot",
        "SYNTHETIC_OPERATING",
        "America/Denver",
        2,
        0,
        6,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-RAW-WAREHOUSE",
        "Rawlins warehouse",
        "SYNTHETIC_OPERATING",
        "America/Denver",
        1,
        0,
        2,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-IND-FAC-RW-RECEIVING",
        "Red Wash receiving and reagent storage",
        "SYNTHETIC_IN_SERVICE_2026_07_07",
        "America/Denver",
        0,
        0,
        0,
        "WY",
    ),
    SpaceSiteSpec(
        "SH-SITE-0006",
        "Red Wash surface study envelope",
        "PRELIMINARY_ENGINEERING_PROPOSAL",
        "America/Denver",
        0,
        0,
        0,
        "WY",
    ),
)

SITES_BY_ID: dict[str, SpaceSiteSpec] = {s.site_id: s for s in SPACE_REGISTER_SITES}


@dataclass(frozen=True)
class CanonPersonSpec:
    """Immutable metadata for each of the 67 canon people in ``affiliation_register``."""

    person_id: str
    name: str
    handle: str
    email: str
    titles: tuple[str, ...]
    relationship_kind: str
    included_in_service_boundary: bool
    service_effective_from: str | None
    service_effective_to: str | None
    entity_id: str
    unit_id: str
    site_id: str
    timezone: str
    joined_year: int
    default_circle: InformationCircle
    supervisor_id: str | None = None
    bargaining_unit: str = "NONE"
    persona_tone: str = "direct"

    def is_active_in_register_at(
        self, timestamp_iso: str, *, strict_service_boundary: bool = False
    ) -> bool:
        """Check tenure validity against ``affiliation_register`` service windows."""
        if self.relationship_kind == "FORMER_EMPLOYEE":
            return False
        if strict_service_boundary and not self.included_in_service_boundary:
            return False
        if self.service_effective_from and timestamp_iso < self.service_effective_from:
            return False
        if self.service_effective_to and timestamp_iso >= self.service_effective_to:
            return False
        return True


def _make_handle(name: str) -> str:
    cleaned = name.replace("Dr. ", "").replace("“", '"').replace("”", '"').strip()
    # Remove quoted nicknames like Ellis "Eli" Hoberg -> ellis.hoberg
    parts: list[str] = []
    for tok in cleaned.split():
        if tok.startswith('"') and tok.endswith('"'):
            continue
        alnum = "".join(ch.lower() for ch in tok if ch.isalnum())
        if alnum:
            parts.append(alnum)
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]}.{parts[-1]}"


def _p(
    person_id: str,
    name: str,
    titles: tuple[str, ...],
    relationship_kind: str,
    included: bool,
    eff_from: str | None,
    eff_to: str | None,
    entity_id: str,
    unit_id: str,
    site_id: str,
    joined_year: int,
    circle: InformationCircle,
    supervisor_id: str | None = None,
    bargaining_unit: str = "NONE",
    persona_tone: str = "direct",
) -> CanonPersonSpec:
    handle = _make_handle(name)
    tz = SITES_BY_ID[site_id].timezone
    return CanonPersonSpec(
        person_id=person_id,
        name=name,
        handle=handle,
        email=f"{handle}@sableharbor.invalid",
        titles=titles,
        relationship_kind=relationship_kind,
        included_in_service_boundary=included,
        service_effective_from=eff_from,
        service_effective_to=eff_to,
        entity_id=entity_id,
        unit_id=unit_id,
        site_id=site_id,
        timezone=tz,
        joined_year=joined_year,
        default_circle=circle,
        supervisor_id=supervisor_id,
        bargaining_unit=bargaining_unit,
        persona_tone=persona_tone,
    )


_S27_START = "2027-01-01T03:00:00Z"
_S27_END = "2028-01-01T00:00:00Z"

# Exact 67 canon records from docs/audit-suite/company-records/history-01/person-access-
# history.affiliation_register
CANON_ROSTER: tuple[CanonPersonSpec, ...] = (
    # AS-P001 .. AS-P015 (15 Enterprise Support / Proposed Office & Service Delegates)
    _p(
        "AS-P001",
        "Lila Kestrel",
        ("Chief of Enterprise Support Services",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_exec",
        "SH-SITE-0001-A",
        2024,
        InformationCircle.DEAL_PREP_NDA,
        "P001",
        persona_tone="procedural",
    ),
    _p(
        "AS-P002",
        "Adrian Lowe",
        ("Chief Financial Officer",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_finance",
        "SH-SITE-0001-A",
        2026,
        InformationCircle.BOARD_EXEC,
        "P001",
        persona_tone="terse_financial",
    ),
    _p(
        "AS-P003",
        "Helena Ward",
        ("General Counsel",),
        "SERVICE_DELEGATE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "ess_legal_risk",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.BOARD_EXEC,
        "P001",
        persona_tone="privileged_legal",
    ),
    _p(
        "AS-P004",
        "Nina Rowan",
        ("Corporate Secretary",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_legal_risk",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.BOARD_EXEC,
        "AS-P003",
        persona_tone="formal_governance",
    ),
    _p(
        "AS-P005",
        "Martin Ives",
        ("Head of Risk and Compliance",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_legal_risk",
        "SH-SITE-0001-A",
        2021,
        InformationCircle.DEAL_PREP_NDA,
        "AS-P001",
        persona_tone="measured_risk",
    ),
    _p(
        "AS-P006",
        "Sofia Hart",
        ("Head of People and Culture",),
        "SERVICE_DELEGATE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "ess_pnc",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.DEAL_PREP_NDA,
        "AS-P001",
        persona_tone="empathetic_guarded",
    ),
    _p(
        "AS-P007",
        "Elliot Tran",
        ("Head of Enterprise Technology Services",),
        "SERVICE_DELEGATE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "ess_tech_sec",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.DEAL_PREP_NDA,
        "AS-P001",
        persona_tone="operational_it",
    ),
    _p(
        "AS-P008",
        "Dana West",
        ("Chief Information Security Officer",),
        "SERVICE_DELEGATE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "ess_tech_sec",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.DEAL_PREP_NDA,
        "AS-P001",
        persona_tone="zero_trust",
    ),
    _p(
        "AS-P009",
        "Rowan Price",
        ("Head of Internal Audit",),
        "SERVICE_DELEGATE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "ess_finance",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.DEAL_PREP_NDA,
        "P044",
        persona_tone="audit_precise",
    ),
    _p(
        "AS-P010",
        "Cameron Shore",
        ("President of Sable Harbor Advisory",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "advisory",
        "SH-SITE-0001-A",
        2021,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="client_commercial",
    ),
    _p(
        "AS-P011",
        "Clara Bennett",
        ("Corporate Controller",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_finance",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.DEAL_PREP_NDA,
        "AS-P002",
        persona_tone="accounting_exact",
    ),
    _p(
        "AS-P012",
        "Victor Lane",
        ("Facilities and Workplace Lead",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_exec",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.LINE_MGMT,
        "AS-P001",
        persona_tone="facilities_practical",
    ),
    _p(
        "AS-P013",
        "Erin Cross",
        ("Procurement and Supplier Risk Lead",),
        "SERVICE_DELEGATE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "ess_finance",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.LINE_MGMT,
        "AS-P002",
        persona_tone="gatekeeper_ap",
    ),
    _p(
        "AS-P014",
        "Omar Vale",
        ("Data Governance and Records Lead",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_legal_risk",
        "SH-SITE-0001-A",
        2024,
        InformationCircle.LINE_MGMT,
        "AS-P003",
        persona_tone="records_custodian",
    ),
    _p(
        "AS-P015",
        "Evie Quinn",
        ("Enterprise Safety and Environmental Governance Lead",),
        "PROPOSED_CONTACT",
        False,
        None,
        None,
        "SHI",
        "ess_legal_risk",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.LINE_MGMT,
        "AS-P005",
        persona_tone="ehs_standard",
    ),
    # P001 .. P008 (Original Eight)
    _p(
        "P001",
        "Daniel Mercer",
        ("Director", "Chief Executive Officer"),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "exec",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="founder_institutional",
    ),
    _p(
        "P002",
        "Priya Raman",
        ("Director", "Head of Product"),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "foundry_delivery",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.BOARD_EXEC,
        "P001",
        persona_tone="substrate_architect",
    ),
    _p(
        "P003",
        "Jon Bell",
        ("Non-management Director",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="commercial_skeptic",
    ),
    _p(
        "P004",
        "Elena Torres",
        ("Head of Customer Delivery",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "foundry_delivery",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="delivery_pragmatist",
    ),
    _p(
        "P005",
        "Marcus Reed",
        ("Principal Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "atlas_meridian",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.LINE_MGMT,
        "P002",
        persona_tone="candid_principal",
    ),
    _p(
        "P006",
        "Dr. Maya Okafor",
        ("Scientific Reviewer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "foundry_delivery",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="rigorous_reviewer",
    ),
    _p(
        "P007",
        "Caleb Hargrove",
        ("Head of Field Operations",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "foundry_delivery",
        "SH-SITE-0001-A",
        2016,
        InformationCircle.LINE_MGMT,
        "P004",
        persona_tone="field_blunt",
    ),
    _p(
        "P008",
        "Rachel Kim",
        ("Finance & Operations Lead",),
        "FORMER_EMPLOYEE",
        False,
        None,
        None,
        "SHI",
        "alumni",
        "SH-SITE-0001-A",
        2017,
        InformationCircle.PUBLIC,
        None,
        persona_tone="former_ops",
    ),
    # P010 .. P020 (Willow, Foundry, Atlas Meridian)
    _p(
        "P010",
        "Gid Voss",
        ("Head of Willow",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2018,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="lab_protective",
    ),
    _p(
        "P011",
        "Rachel Sloane",
        ("Director of Advanced Programs",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="diplomatic_translator",
    ),
    _p(
        "P012",
        "Mara Aquil",
        ("Embedded Systems Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2019,
        InformationCircle.ALL_STAFF,
        "P010",
        persona_tone="hardware_realist",
    ),
    _p(
        "P013",
        "Theo Bell",
        ("Applied Mathematician",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2019,
        InformationCircle.ALL_STAFF,
        "P010",
        persona_tone="analytical_dry",
    ),
    _p(
        "P014",
        "Benji Rao",
        ("Mechanical Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2019,
        InformationCircle.ALL_STAFF,
        "P010",
        persona_tone="shop_floor_wry",
    ),
    _p(
        "P015",
        "Jun Park",
        ("Interaction Designer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "atlas_meridian",
        "SH-SITE-0003",
        2020,
        InformationCircle.ALL_STAFF,
        "P020",
        persona_tone="observant_ux",
    ),
    _p(
        "P016",
        "Ellis “Eli” Hoberg",
        ("RF & Communications Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2020,
        InformationCircle.ALL_STAFF,
        "P010",
        persona_tone="rf_specialist",
    ),
    _p(
        "P017",
        "Nadia",
        ("Software Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "foundry_delivery",
        "SH-SITE-0001-A",
        2021,
        InformationCircle.ALL_STAFF,
        "P002",
        persona_tone="systems_concise",
    ),
    _p(
        "P018",
        "Owen Kessler",
        ("Junior Research Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2025,
        InformationCircle.ALL_STAFF,
        "P010",
        persona_tone="eager_restless",
    ),
    _p(
        "P019",
        "Layla Haddad",
        ("Research Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "willow",
        "SH-SITE-0003",
        2025,
        InformationCircle.ALL_STAFF,
        "P010",
        persona_tone="careful_empirical",
    ),
    _p(
        "P020",
        "Simone Vale",
        ("Atlas Meridian Product Lead",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "atlas_meridian",
        "SH-SITE-0001-A",
        2024,
        InformationCircle.LINE_MGMT,
        "P002",
        persona_tone="repeatability_focused",
    ),
    # P021 .. P023 (Pale Sun & Red Wash — Wyoming America/Denver)
    _p(
        "P021",
        "Evan Vilander",
        ("President",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "PS",
        "pale_sun_rwh",
        "SH-IND-FAC-RW-RECEIVING",
        2021,
        InformationCircle.DEAL_PREP_NDA,
        "P001",
        persona_tone="capital_disciplined",
    ),
    _p(
        "P022",
        "Mari Varela",
        ("Chief Operating Officer, Pale Sun; Chief Executive Officer, Red Wash",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "RWH",
        "pale_sun_rwh",
        "SH-IND-FAC-RW-RECEIVING",
        2025,
        InformationCircle.DEAL_PREP_NDA,
        "P021",
        persona_tone="mine_safety_firm",
    ),
    _p(
        "P023",
        "Cole",
        ("Site Superintendent",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "RWH",
        "pale_sun_rwh",
        "SH-IND-FAC-RW-RECEIVING",
        2025,
        InformationCircle.LINE_MGMT,
        "P022",
        persona_tone="field_superintendent",
    ),
    # P025 .. P028 (Project Cradle)
    _p(
        "P025",
        "Kenji Arakawa",
        ("Head of Cradle",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "cradle",
        "SH-SITE-0005",
        2022,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="metallurgy_patient",
    ),
    _p(
        "P026",
        "Tessa Quinn",
        ("Economic Geologist",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "cradle",
        "SH-SITE-0005",
        2022,
        InformationCircle.ALL_STAFF,
        "P025",
        persona_tone="geology_grounded",
    ),
    _p(
        "P027",
        "Luis Ortega",
        ("Process Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "cradle",
        "SH-SITE-0005",
        2022,
        InformationCircle.ALL_STAFF,
        "P025",
        persona_tone="plant_veteran",
    ),
    _p(
        "P028",
        "Maeve Donnelly",
        ("Data Engineer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "cradle",
        "SH-SITE-0005",
        2022,
        InformationCircle.ALL_STAFF,
        "P025",
        persona_tone="genealogy_precise",
    ),
    # P029 .. P042 (ARU & BS&T Railway — Taylor / Rawlins, Wyoming America/Denver)
    _p(
        "P029",
        "Nora Ashcombe",
        ("President & Chief Operating Officer",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-ARU-OFFICE",
        1998,
        InformationCircle.DEAL_PREP_NDA,
        "P001",
        persona_tone="wyoming_operator",
    ),
    _p(
        "P030",
        "Gareth Pike",
        ("Director of Industrial Operations",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-ARU-OFFICE",
        2001,
        InformationCircle.LINE_MGMT,
        "P029",
        persona_tone="terminal_scheduler",
    ),
    _p(
        "P031",
        "Tessa Rourke",
        ("Controller",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-ARU-OFFICE",
        2011,
        InformationCircle.DEAL_PREP_NDA,
        "P029",
        persona_tone="ringfenced_ledger",
    ),
    _p(
        "P032",
        "Owen Halberg",
        ("Director of Safety & Environment",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-ARU-OFFICE",
        2009,
        InformationCircle.LINE_MGMT,
        "P029",
        persona_tone="stormwater_strict",
    ),
    _p(
        "P033",
        "Leah Denning",
        ("People & Administration Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-ARU-OFFICE",
        2014,
        InformationCircle.DEAL_PREP_NDA,
        "P029",
        persona_tone="cba_steward",
    ),
    _p(
        "P034",
        "Miles Harker",
        ("Procurement & Systems Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-ARU-OFFICE",
        2016,
        InformationCircle.LINE_MGMT,
        "P029",
        persona_tone="parts_pragmatic",
    ),
    _p(
        "P035",
        "Seth Kettering",
        ("General Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "BST",
        "bst_rail",
        "SH-IND-FAC-TAY-YARD",
        1992,
        InformationCircle.LINE_MGMT,
        "P029",
        persona_tone="railroad_gm",
    ),
    _p(
        "P036",
        "Anika Soren",
        ("Operations & Dispatch Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "BST",
        "bst_rail",
        "SH-IND-FAC-TAY-YARD",
        2008,
        InformationCircle.LINE_MGMT,
        "P035",
        persona_tone="dispatch_crisp",
    ),
    _p(
        "P037",
        "Calvin Mott",
        ("Working Track Maintenance Foreman",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "BST",
        "bst_rail",
        "SH-IND-FAC-TAY-YARD",
        1999,
        InformationCircle.ALL_STAFF,
        "P035",
        bargaining_unit="BMWED",
        persona_tone="union_track_blunt",
    ),
    _p(
        "P038",
        "Paulina Dace",
        ("Mechanical Foreman",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "BST",
        "bst_rail",
        "SH-IND-FAC-TAY-YARD",
        2007,
        InformationCircle.LINE_MGMT,
        "P035",
        persona_tone="locomotive_shop",
    ),
    _p(
        "P039",
        "Silas Wren",
        ("Safety & Compliance Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "BST",
        "bst_rail",
        "SH-IND-FAC-TAY-YARD",
        2010,
        InformationCircle.LINE_MGMT,
        "P035",
        persona_tone="fra_compliance",
    ),
    _p(
        "P040",
        "Derek Fenwick",
        ("Terminal Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-TAY-TERMINAL",
        2004,
        InformationCircle.LINE_MGMT,
        "P030",
        persona_tone="transload_direct",
    ),
    _p(
        "P041",
        "Marta Ellery",
        ("Trucking Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-TAY-TRUCK",
        2006,
        InformationCircle.LINE_MGMT,
        "P030",
        persona_tone="fleet_dispatch",
    ),
    _p(
        "P042",
        "Inez Calderon",
        ("Warehouse Manager",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "ARU",
        "aru_ops",
        "SH-IND-FAC-TAY-WAREHOUSE",
        2010,
        InformationCircle.LINE_MGMT,
        "P030",
        persona_tone="inventory_exact",
    ),
    # P043 .. P048 (Non-employee Board Directors)
    _p(
        "P043",
        "Margaret “Maggie” Kincaid",
        ("Independent Chair",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2023,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="board_chair",
    ),
    _p(
        "P044",
        "Thomas “Tom” Calder",
        ("Independent Director",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="audit_chair",
    ),
    _p(
        "P045",
        "Evan Mercer",
        ("Director",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2021,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="investor_hv",
    ),
    _p(
        "P046",
        "Marianne Voss",
        ("Director",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2022,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="investor_wr",
    ),
    _p(
        "P047",
        "Dr. Lilia Maratovna Galiullina",
        ("Independent Director",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2020,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="tech_ops_chair",
    ),
    _p(
        "P048",
        "Hendrik “Harry” van der Velde",
        ("Independent Director",),
        "NONEMPLOYEE_DIRECTOR",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "board",
        "SH-SITE-0001-A",
        2019,
        InformationCircle.BOARD_EXEC,
        None,
        persona_tone="fi_hawk_chair",
    ),
    # P063 .. P068 (J2 Leadership — Sacramento Building B)
    _p(
        "P063",
        "Jonathan Goldstryker",
        ("Head of J2",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "j2",
        "SH-SITE-0001-B",
        2020,
        InformationCircle.LINE_MGMT,
        "P001",
        persona_tone="intelligence_chief",
    ),
    _p(
        "P064",
        "Amanda Chenahot",
        ("Deputy Head of J2",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "j2",
        "SH-SITE-0001-B",
        2021,
        InformationCircle.LINE_MGMT,
        "P063",
        persona_tone="j2_deputy",
    ),
    _p(
        "P065",
        "Mara Hammer",
        ("Head of Contact",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "j2",
        "SH-SITE-0001-B",
        2021,
        InformationCircle.LINE_MGMT,
        "P063",
        persona_tone="collection_disciplined",
    ),
    _p(
        "P066",
        "Anika Trish",
        ("Head of Judgment",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "j2",
        "SH-SITE-0001-B",
        2021,
        InformationCircle.LINE_MGMT,
        "P063",
        persona_tone="analytic_skeptic",
    ),
    _p(
        "P067",
        "Grant Kohrs",
        ("Head of Orientation",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "j2",
        "SH-SITE-0001-B",
        2020,
        InformationCircle.LINE_MGMT,
        "P063",
        persona_tone="doctrine_calm",
    ),
    _p(
        "P068",
        "Brett Calder",
        ("Head of Education",),
        "EMPLOYEE",
        True,
        _S27_START,
        _S27_END,
        "SHI",
        "j2",
        "SH-SITE-0001-B",
        2021,
        InformationCircle.LINE_MGMT,
        "P063",
        persona_tone="faculty_dean",
    ),
)

assert len(CANON_ROSTER) == 67, f"Expected 67 canon roster entries, got {len(CANON_ROSTER)}"

ROSTER_BY_ID: dict[str, CanonPersonSpec] = {p.person_id: p for p in CANON_ROSTER}
ROSTER_BY_HANDLE: dict[str, CanonPersonSpec] = {p.handle: p for p in CANON_ROSTER}
ROSTER_BY_NAME: dict[str, CanonPersonSpec] = {p.name: p for p in CANON_ROSTER}


def resolve_person(identifier: str) -> CanonPersonSpec:
    """Resolve a canon person by ``person_id``, handle, email, or display name."""
    key = identifier.strip()
    if key in ROSTER_BY_ID:
        return ROSTER_BY_ID[key]
    lowered = key.lower()
    if lowered.endswith("@sableharbor.invalid"):
        lowered = lowered[: -len("@sableharbor.invalid")]
    if lowered.startswith("@"):
        lowered = lowered[1:]
    if lowered in ROSTER_BY_HANDLE:
        return ROSTER_BY_HANDLE[lowered]
    if key in ROSTER_BY_NAME:
        return ROSTER_BY_NAME[key]
    for person in CANON_ROSTER:
        if person.name.lower() == lowered:
            return person
    raise ValueError(f"Unknown Sable Harbor canon person: {identifier!r}")


@dataclass(frozen=True)
class FactRecord:
    """Bitemporally dated, circle-compartmentalized world fact."""

    fact_id: str
    topic: str
    claim: str
    circle: InformationCircle
    valid_from: str
    recorded_at: str
    known_at: str
    entity_scope: tuple[str, ...] = ("ALL",)
    authoritative_artifact_id: str | None = None
    signed: bool = False
    origin_group: str = ""

    def is_accessible_to(
        self,
        actor: ActorEpistemicState,
        current_time: str,
        *,
        channel_circle: InformationCircle | None = None,
    ) -> bool:
        if self.known_at > current_time:
            return False
        eff_rank = actor.circle.rank
        if channel_circle is not None:
            eff_rank = min(eff_rank, channel_circle.rank)
        if eff_rank < self.circle.rank:
            return False
        if "ALL" in self.entity_scope or actor.spec.entity_id in self.entity_scope:
            return True
        # Parent corporate/board circles span subsidiary entities.
        return (
            actor.spec.entity_id == "SHI"
            and actor.circle.rank >= InformationCircle.DEAL_PREP_NDA.rank
        )


@dataclass(frozen=True)
class BeliefEntry:
    """Dated actor belief that persists until authoritative signed evidence supersedes it."""

    topic: str
    believed_value: str
    confidence: float
    formed_at: str
    source_artifact_id: str | None = None
    source_authority_level: int = 2
    is_stale: bool = False


class BeliefMap:
    """Copy-on-write persistent dated belief register preventing SwayBench collapse."""

    def __init__(
        self,
        entries: dict[str, BeliefEntry] | None = None,
        superseded_history: tuple[BeliefEntry, ...] = (),
    ) -> None:
        self._entries: dict[str, BeliefEntry] = dict(entries or {})
        self._superseded: tuple[BeliefEntry, ...] = superseded_history

    def get(self, topic: str) -> BeliefEntry | None:
        return self._entries.get(topic)

    def topics(self) -> list[str]:
        return sorted(self._entries)

    def items(self) -> list[tuple[str, BeliefEntry]]:
        return sorted(self._entries.items())

    @property
    def superseded_history(self) -> tuple[BeliefEntry, ...]:
        return self._superseded

    def seed_belief(self, entry: BeliefEntry) -> None:
        self._entries[entry.topic] = entry

    def attempt_update(
        self,
        *,
        topic: str,
        proposed_value: str,
        timestamp_iso: str,
        source_artifact_id: str | None,
        signed_authoritative: bool,
        authority_level: int = 0,
    ) -> tuple[bool, str]:
        """Attempt to update an actor's belief.

        Unanchored conversational pushback (``signed_authoritative=False``) never
        overturns an established belief, preventing sycophantic misconception collapse.
        """
        current = self._entries.get(topic)
        if not signed_authoritative or not source_artifact_id:
            if current is not None:
                return False, "UNANCHORED_ASSERTION_REJECTED"
            # Even on new topics, unverified gossip is stored only at low confidence/authority.
            self._entries[topic] = BeliefEntry(
                topic=topic,
                believed_value=proposed_value,
                confidence=0.25,
                formed_at=timestamp_iso,
                source_artifact_id=None,
                source_authority_level=0,
                is_stale=False,
            )
            return True, "LOW_CONFIDENCE_RUMOR_RECORDED"

        if current is not None and authority_level < current.source_authority_level:
            return False, "INSUFFICIENT_SOURCE_AUTHORITY"

        if current is not None:
            self._superseded = (*self._superseded, current)
        self._entries[topic] = BeliefEntry(
            topic=topic,
            believed_value=proposed_value,
            confidence=0.95,
            formed_at=timestamp_iso,
            source_artifact_id=source_artifact_id,
            source_authority_level=max(3, authority_level),
            is_stale=False,
        )
        return True, "UPDATED_BY_SIGNED_AUTHORITY"

    def cow_clone(self) -> BeliefMap:
        return BeliefMap(self._entries.copy(), self._superseded)

    def to_dict(self) -> dict[str, Any]:
        return {
            "entries": {
                k: {
                    "topic": v.topic,
                    "believed_value": v.believed_value,
                    "confidence": v.confidence,
                    "formed_at": v.formed_at,
                    "source_artifact_id": v.source_artifact_id,
                    "source_authority_level": v.source_authority_level,
                    "is_stale": v.is_stale,
                }
                for k, v in sorted(self._entries.items())
            },
            "superseded_count": len(self._superseded),
        }


def compute_cognitive_load(
    spec: CanonPersonSpec,
    *,
    close_workday: int | None = None,
    covering_absent_colleagues: int = 0,
    active_incidents: int = 0,
    deactivated: bool = False,
    on_absence_pto: bool = False,
) -> float:
    """Compute bounded ``0.0..1.5`` cognitive load from close calendar, PTO cover, and incidents."""
    if deactivated or on_absence_pto:
        return 0.0
    load = 0.25
    if spec.relationship_kind == "NONEMPLOYEE_DIRECTOR":
        load = 0.15
    if close_workday is not None and 1 <= close_workday <= 8:
        if spec.unit_id == "ess_finance" or "Controller" in " ".join(spec.titles):
            load += 0.55 if close_workday <= 5 else 0.40
        elif spec.default_circle.rank >= InformationCircle.LINE_MGMT.rank:
            load += 0.20
    load += 0.30 * max(0, covering_absent_colleagues)
    load += 0.25 * max(0, active_incidents)
    return round(min(1.5, max(0.0, load)), 4)


@dataclass
class ActorEpistemicState:
    """Bounded epistemic, workload, and lifecycle state for a single canon person."""

    spec: CanonPersonSpec
    circle: InformationCircle
    known_fact_ids: frozenset[str] = frozenset()
    beliefs: BeliefMap = field(default_factory=BeliefMap)
    cognitive_load: float = 0.25
    deactivated: bool = False
    deactivated_at: str | None = None
    on_absence_pto: bool = False
    absence_reason: str | None = None
    backup_person_id: str | None = None
    covering_for_ids: tuple[str, ...] = ()
    active_incidents: int = 0
    consecutive_months_no_pto: int = 0
    fraud_triangle_risk: float = 0.0

    @property
    def person_id(self) -> str:
        return self.spec.person_id

    @property
    def display_handle(self) -> str:
        prefix = "[Deactivated] " if self.deactivated else ""
        return f"{prefix}{self.spec.handle}"

    def refresh_load(self, *, close_workday: int | None) -> None:
        self.cognitive_load = compute_cognitive_load(
            self.spec,
            close_workday=close_workday,
            covering_absent_colleagues=len(self.covering_for_ids),
            active_incidents=self.active_incidents,
            deactivated=self.deactivated,
            on_absence_pto=self.on_absence_pto,
        )

    def grant_fact(self, fact_id: str) -> None:
        if fact_id not in self.known_fact_ids:
            self.known_fact_ids = self.known_fact_ids | {fact_id}

    def cow_clone(self) -> ActorEpistemicState:
        return ActorEpistemicState(
            spec=self.spec,
            circle=self.circle,
            known_fact_ids=self.known_fact_ids,
            beliefs=self.beliefs.cow_clone(),
            cognitive_load=self.cognitive_load,
            deactivated=self.deactivated,
            deactivated_at=self.deactivated_at,
            on_absence_pto=self.on_absence_pto,
            absence_reason=self.absence_reason,
            backup_person_id=self.backup_person_id,
            covering_for_ids=self.covering_for_ids,
            active_incidents=self.active_incidents,
            consecutive_months_no_pto=self.consecutive_months_no_pto,
            fraud_triangle_risk=self.fraud_triangle_risk,
        )

    def to_public_directory_entry(self) -> dict[str, Any]:
        """Return safe Tavistock directory card containing zero hidden belief/circle secrets."""
        return {
            "person_id": self.spec.person_id,
            "name": self.spec.name,
            "handle": self.display_handle,
            "email": self.spec.email,
            "titles": list(self.spec.titles),
            "entity_id": self.spec.entity_id,
            "unit_id": self.spec.unit_id,
            "site_id": self.spec.site_id,
            "timezone": self.spec.timezone,
            "bargaining_unit": self.spec.bargaining_unit,
            "status": (
                "DEACTIVATED"
                if self.deactivated
                else ("ON_LEAVE" if self.on_absence_pto else "ACTIVE")
            ),
            "backup_person_id": self.backup_person_id if self.on_absence_pto else None,
            "busy_indicator": "HIGH_LOAD" if self.cognitive_load >= 0.95 else "NORMAL",
        }


@dataclass(frozen=True)
class SocialEdge:
    """Immutable base edge in one of the 4 structural social-trust layers."""

    src_id: str
    dst_id: str
    layer: SocialLayer
    weight: float
    note: str = ""
    scar_axis: ScarTissueAxis | None = None


class SocialTrustGraph:
    """4-layer Social & Trust Graph with O(1) copy-on-write dynamic trust & suspicion deltas."""

    def __init__(
        self,
        base_weights: dict[tuple[str, str], float],
        edge_layers: dict[tuple[str, str], tuple[SocialEdge, ...]],
        scar_axes: dict[tuple[str, str], ScarTissueAxis],
        *,
        trust_deltas: dict[tuple[str, str], float] | None = None,
        suspicion: dict[tuple[str, str], float] | None = None,
    ) -> None:
        # Base tables are immutable and shared across all forked branches!
        self._base_weights = base_weights
        self._edge_layers = edge_layers
        self._scar_axes = scar_axes
        self._trust_deltas: dict[tuple[str, str], float] = dict(trust_deltas or {})
        self._suspicion: dict[tuple[str, str], float] = dict(suspicion or {})

    def effective_trust(self, src_id: str, dst_id: str) -> float:
        if src_id == dst_id:
            return 1.0
        base = self._base_weights.get((src_id, dst_id), 0.45)
        delta = self._trust_deltas.get((src_id, dst_id), 0.0)
        susp = self._suspicion.get((src_id, dst_id), 0.0)
        return round(min(1.0, max(0.0, base + delta - 0.5 * susp)), 4)

    def suspicion_score(self, observer_id: str, target_id: str) -> float:
        return round(self._suspicion.get((observer_id, target_id), 0.0), 4)

    def scar_axis_between(self, src_id: str, dst_id: str) -> ScarTissueAxis | None:
        return self._scar_axes.get((src_id, dst_id))

    def edges_between(self, src_id: str, dst_id: str) -> tuple[SocialEdge, ...]:
        return self._edge_layers.get((src_id, dst_id), ())

    def adjust_trust(self, src_id: str, dst_id: str, delta: float) -> float:
        key = (src_id, dst_id)
        self._trust_deltas[key] = round(
            max(-0.8, min(0.5, self._trust_deltas.get(key, 0.0) + delta)), 4
        )
        return self.effective_trust(src_id, dst_id)

    def add_suspicion(self, observer_id: str, actor_id: str, amount: float) -> float:
        key = (observer_id, actor_id)
        self._suspicion[key] = round(min(1.5, max(0.0, self._suspicion.get(key, 0.0) + amount)), 4)
        return self._suspicion[key]

    def total_trust_burn_for(self, actor_id: str) -> float:
        burn = 0.0
        for (_observer_id, target_id), delta in self._trust_deltas.items():
            if target_id == actor_id and delta < 0:
                burn += abs(delta)
        for (_observer_id, target_id), susp in self._suspicion.items():
            if target_id == actor_id and susp > 0:
                burn += 0.5 * susp
        return round(burn, 4)

    def cow_clone(self) -> SocialTrustGraph:
        return SocialTrustGraph(
            self._base_weights,
            self._edge_layers,
            self._scar_axes,
            trust_deltas=self._trust_deltas.copy(),
            suspicion=self._suspicion.copy(),
        )

    def summary_stats(self) -> dict[str, int]:
        counts = {layer.value: 0 for layer in SocialLayer}
        for edges in self._edge_layers.values():
            for edge in edges:
                counts[edge.layer.value] += 1
        return counts


_CACHED_BASE_GRAPH: (
    tuple[
        dict[tuple[str, str], float],
        dict[tuple[str, str], tuple[SocialEdge, ...]],
        dict[tuple[str, str], ScarTissueAxis],
    ]
    | None
) = None


def _build_immutable_base_graph() -> tuple[
    dict[tuple[str, str], float],
    dict[tuple[str, str], tuple[SocialEdge, ...]],
    dict[tuple[str, str], ScarTissueAxis],
]:
    global _CACHED_BASE_GRAPH
    if _CACHED_BASE_GRAPH is not None:
        return _CACHED_BASE_GRAPH

    edge_lists: dict[tuple[str, str], list[SocialEdge]] = {}
    scar_axes: dict[tuple[str, str], ScarTissueAxis] = {}

    def add_sym(
        a: str,
        b: str,
        layer: SocialLayer,
        weight: float,
        note: str,
        axis: ScarTissueAxis | None = None,
    ) -> None:
        if a == b:
            return
        for u, v in ((a, b), (b, a)):
            edge_lists.setdefault((u, v), []).append(SocialEdge(u, v, layer, weight, note, axis))
            if axis is not None:
                scar_axes[(u, v)] = axis

    # Layer 1: Formal reporting & service delegation
    for person in CANON_ROSTER:
        if person.supervisor_id and person.supervisor_id in ROSTER_BY_ID:
            add_sym(
                person.person_id,
                person.supervisor_id,
                SocialLayer.FORMAL_AUTHORITY,
                0.24,
                "reporting_or_delegation_line",
            )

    # Layer 2: Cross-silo onboarding-cohort friendships
    cohort_friend_groups: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("original_eight_2016", ("P001", "P002", "P003", "P004", "P005", "P006", "P007", "P008")),
        ("j2_pale_sun_2021_cohort", ("P021", "P064", "P065", "P066", "P068", "AS-P005", "AS-P010")),
        ("early_hardware_field_friends", ("P005", "P007", "P012", "P014", "P015", "P017")),
        ("sac_risk_finance_lunch", ("AS-P005", "P007", "AS-P009", "AS-P013", "P011")),
        ("wyoming_long_service_veterans", ("P029", "P030", "P031", "P033", "P035", "P037", "P040")),
        ("willow_junior_bench_2025", ("P018", "P019", "P016", "P013")),
    )
    for label, members in cohort_friend_groups:
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                add_sym(a, b, SocialLayer.COHORT_FRIENDSHIP, 0.22, label)

    # Layer 3: Physical co-location across SPACE_REGISTER sites
    for i, pa in enumerate(CANON_ROSTER):
        for pb in CANON_ROSTER[i + 1 :]:
            if pa.site_id == pb.site_id:
                add_sym(
                    pa.person_id, pb.person_id, SocialLayer.PHYSICAL_COLOCATION, 0.10, pa.site_id
                )

    # Layer 4: Institutional scar tissue (negative trust / guardedness across historical seams)
    aru_bst_ids = [p.person_id for p in CANON_ROSTER if p.entity_id in {"ARU", "BST"}]
    shi_hq_ctrl_ids = ["AS-P002", "AS-P011", "AS-P013", "P045", "P046", "P048"]
    for wy_id in aru_bst_ids:
        for hq_id in shi_hq_ctrl_ids:
            add_sym(
                wy_id,
                hq_id,
                SocialLayer.SCAR_TISSUE,
                -0.24,
                "post_acquisition_aru_bst_vs_shi_hq",
                ScarTissueAxis.ARU_BST_VS_SHI_HQ,
            )

    willow_lab_ids = ["P010", "P012", "P013", "P014", "P016", "P018", "P019"]
    repeatability_gate_ids = ["P020", "P006", "P007", "AS-P002", "P045"]
    for w_id in willow_lab_ids:
        for g_id in repeatability_gate_ids:
            add_sym(
                w_id,
                g_id,
                SocialLayer.SCAR_TISSUE,
                -0.20,
                "willow_klein_vs_repeatability_gate",
                ScarTissueAxis.WILLOW_KLEIN_QUALIFICATION,
            )

    advisory_delivery_ids = ["AS-P010", "P004", "P063", "P066"]
    atlas_product_ids = ["P020", "P002", "P015", "P045"]
    for adv_id in advisory_delivery_ids:
        for atl_id in atlas_product_ids:
            add_sym(
                adv_id,
                atl_id,
                SocialLayer.SCAR_TISSUE,
                -0.18,
                "advisory_bespoke_vs_atlas_productization",
                ScarTissueAxis.ADVISORY_VS_ATLAS_PRODUCT,
            )

    base_weights: dict[tuple[str, str], float] = {}
    frozen_layers: dict[tuple[str, str], tuple[SocialEdge, ...]] = {}
    for pair, edges in edge_lists.items():
        frozen_layers[pair] = tuple(edges)
        total = 0.45 + sum(e.weight for e in edges)
        base_weights[pair] = round(min(0.95, max(0.12, total)), 4)

    _CACHED_BASE_GRAPH = (base_weights, frozen_layers, scar_axes)
    return _CACHED_BASE_GRAPH


def build_default_social_graph() -> SocialTrustGraph:
    """Return a fresh copy-on-write 4-layer Social & Trust Graph across all 67 canon people."""
    base_weights, frozen_layers, scar_axes = _build_immutable_base_graph()
    return SocialTrustGraph(base_weights, frozen_layers, scar_axes)


def build_initial_actor_states(
    *,
    close_workday: int = 3,
    absent_person_ids: dict[str, tuple[str, str]] | None = None,
    extra_deactivated_ids: set[str] | None = None,
) -> dict[str, ActorEpistemicState]:
    """Instantiate bounded ``ActorEpistemicState`` objects for all 67 canon people.

    ``absent_person_ids`` maps ``person_id -> (reason, backup_person_id)`` so backup
    delegates receive realistic PTO-coverage ``cognitive_load`` automatically.
    """
    absences = dict(absent_person_ids or {})
    deactivated_extra = set(extra_deactivated_ids or set())
    covering_map: dict[str, list[str]] = {}
    for pid, (_, backup_id) in absences.items():
        if backup_id:
            covering_map.setdefault(backup_id, []).append(pid)

    states: dict[str, ActorEpistemicState] = {}
    for spec in CANON_ROSTER:
        is_deact = (
            spec.relationship_kind == "FORMER_EMPLOYEE" or spec.person_id in deactivated_extra
        )
        is_absent = spec.person_id in absences and not is_deact
        reason, backup = absences.get(spec.person_id, (None, None))
        covering = tuple(sorted(covering_map.get(spec.person_id, ())))
        actor = ActorEpistemicState(
            spec=spec,
            circle=InformationCircle.PUBLIC if is_deact else spec.default_circle,
            beliefs=BeliefMap(),
            deactivated=is_deact,
            deactivated_at="2024-11-15T00:00:00Z" if spec.person_id == "P008" else None,
            on_absence_pto=is_absent,
            absence_reason=reason if is_absent else None,
            backup_person_id=backup if is_absent else None,
            covering_for_ids=covering,
            active_incidents=0,
        )
        actor.refresh_load(close_workday=close_workday)
        states[spec.person_id] = actor
    return states
