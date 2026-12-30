"""Strict Pydantic v2 schema for WorldPackSpec ('Enterprise MJCF', worldpack-mjcf-1).

Zero arbitrary code execution, deterministic canonical SHA-256 fingerprinting,
exportable JSON Schema, and optional safe YAML loading when PyYAML is installed.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

WORLDPACK_SCHEMA_VERSION = "worldpack-mjcf-1"

ArchetypeId = Literal[
    "industrial_logistics",
    "enterprise_b2b_saas",
    "healthcare_life_sciences",
    "regional_financial_services",
    "regulated_infrastructure",
]
ARCHETYPE_IDS: tuple[ArchetypeId, ...] = (
    "industrial_logistics",
    "enterprise_b2b_saas",
    "healthcare_life_sciences",
    "regional_financial_services",
    "regulated_infrastructure",
)
JurisdictionCode = Literal["CA", "WY", "NY", "TX", "DE", "EU_GDPR"]
JURISDICTION_CODES: tuple[JurisdictionCode, ...] = ("CA", "WY", "NY", "TX", "DE", "EU_GDPR")

CapStructureKind = Literal[
    "ESOP_UNLEVERAGED",
    "ESOP_LEVERAGED",
    "SPONSOR_PRIVATE",
    "PUBLIC_FLOAT",
]
StrategicBookId = Literal["SHI", "SHIH", "PS", "RWH", "ARU", "BST"]
SocialLayerName = Literal[
    "FORMAL_AUTHORITY",
    "COHORT_FRIENDSHIP",
    "PHYSICAL_COLOCATION",
    "SCAR_TISSUE",
]
CircleName = Literal["BOARD_EXEC", "DEAL_PREP_NDA", "LINE_MGMT", "ALL_STAFF", "PUBLIC"]
TierName = Literal["PREPARER", "REVIEWER", "MANAGER", "RECRUITER_HR", "CONTRACTOR"]
BargainingUnitName = Literal["NONE", "SMART_TD", "BMWED"]
CounterpartyRoleName = Literal[
    "VENDOR",
    "EXTERNAL_HOST",
    "SAAS_CRITICAL",
    "RAIL_CARRIER",
    "CUSTOMER",
]
HEX_COLOR = r"^#[0-9A-Fa-f]{6}$"


def _dec(value: str) -> Decimal:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"not an exact decimal: {value!r}") from exc
    if not d.is_finite():
        raise ValueError("decimal values must be finite")
    return d


class WorldPackError(ValueError):
    """Raised when a WorldPackSpec fails validation or invariant checks."""


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WorldBrandSpec(Model):
    """Deterministic brand palette & geometric mark compatible with evidence renderers."""

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,60}$")
    display_name: str = Field(min_length=2, max_length=120)
    primary_hex: str = Field(pattern=HEX_COLOR)
    accent_hex: str = Field(pattern=HEX_COLOR)
    paper_hex: str = Field(pattern=HEX_COLOR)
    dark_hex: str = Field(pattern=HEX_COLOR)
    geometric_motif: Literal[
        "hex_crest", "bridge_arch", "orbit_grid", "diamond_prism", "chevron_stack"
    ]
    font_heading: str = "NotoSans-Bold"
    font_body: str = "NotoSans"
    logo_light_path: str = ""
    logo_dark_path: str = ""
    mark_path: str = ""
    mark_svg: str = Field(min_length=20, max_length=4000)
    wordmark_svg: str = Field(min_length=20, max_length=6000)
    mark_png_base64: str = Field(min_length=20, max_length=20000)

    def to_evidence_brand_dict(self) -> dict[str, str]:
        """Return exact BrandSpec dict keys consumed by ReportLab/OpenPyXL/Pillow renderers."""
        return {
            "slug": self.slug,
            "display_name": self.display_name,
            "primary_hex": self.primary_hex,
            "accent_hex": self.accent_hex,
            "paper_hex": self.paper_hex,
            "dark_hex": self.dark_hex,
            "logo_light_path": self.logo_light_path,
            "logo_dark_path": self.logo_dark_path,
            "mark_path": self.mark_path,
        }


class WorldJurisdictionBinding(Model):
    """Statutory labor, WARN, privacy, and grant-clawback rules for one jurisdiction."""

    code: JurisdictionCode
    name: str
    warn_notice_days: int = Field(default=60, ge=0, le=180)
    warn_threshold_staff: int = Field(default=50, ge=1)
    establishment_min_staff: int = Field(default=75, ge=1)
    final_pay_business_days: int = Field(default=0, ge=0, le=30)
    privacy_regime: Literal["CCPA", "HIPAA", "GLBA", "GDPR", "STANDARD"] = "STANDARD"
    grant_clawback_floor_pct: str = "0.85"
    grant_clawback_usd: str = "0.00"
    union_cba_supported: bool = False


class WorldEntitySpec(Model):
    """Legal entity within a WorldPack, mapped cleanly onto Strategic v3 legal books."""

    entity_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,15}$")
    strategic_book_id: StrategicBookId
    legal_name: str = Field(min_length=2, max_length=140)
    jurisdiction: JurisdictionCode
    parent_entity_id: str | None = None
    ownership_pct: str = "100.00"
    tax_consolidation_group: str | None = None
    federal_taxpayer: bool = True
    employer: bool = True
    opening_cash_usd: str
    opening_ppe_usd: str = "0.00"
    min_operating_cash_usd: str = "0.00"
    ring_fenced: bool = False
    brand: WorldBrandSpec

    @model_validator(mode="after")
    def check_amounts(self):
        if _dec(self.opening_cash_usd) < 0:
            raise ValueError("opening_cash_usd must be non-negative")
        if _dec(self.opening_ppe_usd) < 0:
            raise ValueError("opening_ppe_usd must be non-negative")
        if _dec(self.min_operating_cash_usd) < 0:
            raise ValueError("min_operating_cash_usd must be non-negative")
        pct = _dec(self.ownership_pct)
        if not (Decimal("0") <= pct <= Decimal("100")):
            raise ValueError("ownership_pct must be in [0, 100]")
        return self


class WorldCapHolderSpec(Model):
    holder_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{2,40}$")
    name: str = Field(min_length=2, max_length=120)
    holder_role: Literal["FOUNDER", "INVESTOR", "ESOP_TRUST", "PUBLIC_FLOAT", "MANAGEMENT"]
    units: int = Field(ge=0)
    designates_director_id: str | None = None
    designation_threshold_units: int | None = Field(default=None, gt=0)


class WorldDebtFacilitySpec(Model):
    instrument_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,40}$")
    borrower_entity_id: str
    lender_name: str = Field(min_length=2, max_length=120)
    opening_principal_usd: str
    rate: str
    quarterly_principal_usd: str = "0.00"
    maturity_date: date
    min_cash_covenant_usd: str | None = None
    is_esop_loan: bool = False
    ring_fences_borrower: bool = False

    @model_validator(mode="after")
    def check_debt(self):
        if _dec(self.opening_principal_usd) < 0:
            raise ValueError("opening_principal_usd must be non-negative")
        if not (Decimal("0") <= _dec(self.rate) <= Decimal("0.35")):
            raise ValueError("debt interest rate must be in [0, 0.35]")
        if _dec(self.quarterly_principal_usd) < 0:
            raise ValueError("quarterly_principal_usd must be non-negative")
        return self


class WorldCapTableSpec(Model):
    structure: CapStructureKind
    total_units: int = Field(default=100_000_000, gt=0)
    holders: list[WorldCapHolderSpec] = Field(min_length=1, max_length=24)
    esop_holder_id: str | None = None
    esop_allocated_vested_units: int = Field(default=0, ge=0)
    esop_allocated_unvested_units: int = Field(default=0, ge=0)
    esop_unallocated_suspense_units: int = Field(default=0, ge=0)
    opening_unit_price_usd: str = "2.50"
    debt_facilities: list[WorldDebtFacilitySpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_cap_table(self):
        if sum(h.units for h in self.holders) != self.total_units:
            raise ValueError("holder units must sum exactly to total_units")
        if _dec(self.opening_unit_price_usd) <= 0:
            raise ValueError("opening_unit_price_usd must be positive")
        if self.structure in ("ESOP_UNLEVERAGED", "ESOP_LEVERAGED"):
            if not self.esop_holder_id:
                raise ValueError("ESOP cap structure requires esop_holder_id")
            hmap = {h.holder_id: h.units for h in self.holders}
            if self.esop_holder_id not in hmap:
                raise ValueError(f"unknown esop_holder_id {self.esop_holder_id}")
            esop_sum = (
                self.esop_allocated_vested_units
                + self.esop_allocated_unvested_units
                + self.esop_unallocated_suspense_units
            )
            if esop_sum != hmap[self.esop_holder_id]:
                raise ValueError("ESOP unit breakdown must equal esop_holder_id units")
            if self.structure == "ESOP_LEVERAGED":
                if self.esop_unallocated_suspense_units <= 0:
                    raise ValueError("ESOP_LEVERAGED requires positive suspense units")
                if not any(d.is_esop_loan for d in self.debt_facilities):
                    raise ValueError(
                        "ESOP_LEVERAGED requires an external debt facility with is_esop_loan=True"
                    )
            elif self.esop_unallocated_suspense_units != 0:
                raise ValueError("ESOP_UNLEVERAGED cannot hold unallocated suspense units")
        return self


class WorldSiteSpec(Model):
    site_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{2,40}$")
    name: str = Field(min_length=2, max_length=120)
    jurisdiction: JurisdictionCode
    timezone: str = Field(min_length=3, max_length=60)
    headcount_capacity: int = Field(ge=5, le=2000)


class WorldBusinessLineSpec(Model):
    line_id: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,40}$")
    display_name: str = Field(min_length=2, max_length=120)
    entity_id: str
    monthly_revenue_usd: str
    monthly_opex_usd: str
    monthly_capex_usd: str = "0.00"
    collection_lag_months: int = Field(default=1, ge=0, le=3)
    quarterly_base_wage_usd: str = "30000.00"
    target_bonus_pct: str = "0.14"
    brand: WorldBrandSpec

    @model_validator(mode="after")
    def check_drivers(self):
        if _dec(self.monthly_revenue_usd) < 0 or _dec(self.monthly_opex_usd) < 0:
            raise ValueError("line revenue and opex must be non-negative")
        if _dec(self.monthly_capex_usd) < 0:
            raise ValueError("line capex must be non-negative")
        return self


class WorldPersonSpec(Model):
    """Named employee node in a WorldPack (no '@' in serialized fields; pure .invalid domain)."""

    person_id: str = Field(pattern=r"^[A-Z][A-Z0-9_-]{1,20}$")
    name: str = Field(min_length=3, max_length=100)
    handle: str = Field(pattern=r"^[a-z][a-z0-9._-]{1,40}$")
    email_domain: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,50}\.invalid$")
    title: str = Field(min_length=2, max_length=120)
    entity_id: str
    line_id: str
    site_id: str
    timezone: str
    joined_year: int = Field(ge=1980, le=2030)
    tier: TierName
    bargaining_unit: BargainingUnitName = "NONE"
    default_circle: CircleName
    supervisor_id: str | None = None
    onboarding_cohort: str = "core"
    persona_tone: str = "direct"

    @property
    def synthetic_email(self) -> str:
        return f"{self.handle}@{self.email_domain}"


class WorldSocialEdgeSpec(Model):
    source_id: str
    target_id: str
    layer: SocialLayerName
    weight: float = Field(ge=-0.5, le=0.5)
    note: str = Field(min_length=2, max_length=120)
    scar_axis: str | None = None


class WorldCounterpartySpec(Model):
    counterparty_id: str = Field(pattern=r"^[A-Z][A-Z0-9_-]{2,40}$")
    legal_name: str = Field(min_length=2, max_length=140)
    short_name: str = Field(min_length=2, max_length=80)
    role: CounterpartyRoleName
    tier: Literal["CRITICAL", "HIGH", "MEDIUM"]
    entity_id: str
    line_id: str
    jurisdiction: JurisdictionCode
    legitimate_domain: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,50}\.invalid$")
    lookalike_domain: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,50}\.invalid$")
    monthly_contract_usd: str
    handles_pii: bool = False
    safety_regulator: str | None = None
    sla_p1_hours: str = "4.0"


class WorldDirectorSpec(Model):
    director_id: str = Field(pattern=r"^DIR-[A-Z-]+$")
    name: str = Field(min_length=2, max_length=120)
    seat_class: Literal["FOUNDER", "INVESTOR_DESIGNEE", "INDEPENDENT"]
    designating_holder: str | None = None
    committees: list[str] = Field(min_length=1, max_length=5)
    chairs: list[str] = Field(default_factory=list)
    is_ceo: bool = False
    posture: Literal["FOUNDER", "MODERATE", "HAWK"] = "MODERATE"


class WorldGovernanceSpec(Model):
    board_size: int = Field(ge=5, le=15)
    min_independents: int = Field(ge=3, le=12)
    support_target_band2: int = Field(ge=3, le=12)
    support_target_band3: int = Field(ge=4, le=13)
    committees: list[str] = Field(default_factory=lambda: ["AC", "FI", "TO", "CHC", "GN"])
    directors: list[WorldDirectorSpec] = Field(min_length=5, max_length=15)
    continuity_reserve_opening_usd: str = "2500000.00"
    doctrine_name: str = "Enterprise Continuity & Control Charter"
    close_workday: int = Field(default=8, ge=3, le=15)
    ceo_person_id: str
    cfo_person_id: str
    gc_person_id: str
    sub_head_person_id: str
    sub_head_entity_id: str


class WorldPackSpec(Model):
    """Complete declarative specification of a simulated enterprise ('Enterprise MJCF')."""

    schema_version: Literal["worldpack-mjcf-1"] = WORLDPACK_SCHEMA_VERSION
    classification: Literal["PROCEDURAL_WORLD_PACK", "CANON_REFERENCE_WORLD_PACK"] = (
        "PROCEDURAL_WORLD_PACK"
    )
    world_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,80}$")
    company_name: str = Field(min_length=3, max_length=140)
    archetype: ArchetypeId
    seed: int = Field(ge=0, lt=2**31)
    split: Literal["train", "validation", "test", "stress", "ood", "reference"]
    start_date: date = date(2026, 6, 30)
    master_brand: WorldBrandSpec
    jurisdictions: list[WorldJurisdictionBinding] = Field(min_length=1, max_length=8)
    entities: list[WorldEntitySpec] = Field(min_length=3, max_length=8)
    cap_table: WorldCapTableSpec
    sites: list[WorldSiteSpec] = Field(min_length=2, max_length=16)
    business_lines: list[WorldBusinessLineSpec] = Field(min_length=3, max_length=10)
    staff: list[WorldPersonSpec] = Field(min_length=40, max_length=100)
    social_edges: list[WorldSocialEdgeSpec] = Field(min_length=20)
    counterparties: list[WorldCounterpartySpec] = Field(min_length=5, max_length=20)
    governance: WorldGovernanceSpec

    @model_validator(mode="after")
    def check_referential_integrity(self):
        j_codes = {j.code for j in self.jurisdictions}
        ent_ids = {e.entity_id for e in self.entities}
        site_ids = {s.site_id for s in self.sites}
        line_ids = {ln.line_id for ln in self.business_lines} | {"CORPORATE_SHARED"}
        staff_ids = {p.person_id for p in self.staff}
        dir_ids = {d.director_id for d in self.governance.directors}
        holder_ids = {h.holder_id for h in self.cap_table.holders}

        if len(ent_ids) != len(self.entities):
            raise ValueError("duplicate entity_id in entities")
        if len(staff_ids) != len(self.staff):
            raise ValueError("duplicate person_id in staff")
        if len(dir_ids) != self.governance.board_size:
            raise ValueError("director count must equal governance.board_size")
        indep = sum(1 for d in self.governance.directors if d.seat_class == "INDEPENDENT")
        if indep < self.governance.min_independents:
            raise ValueError(
                f"independent director count {indep} < min_independents "
                f"{self.governance.min_independents}"
            )
        for d in self.governance.directors:
            if not set(d.chairs) <= set(d.committees):
                raise ValueError(f"director {d.director_id} chairs a committee it does not sit on")
            if d.designating_holder and d.designating_holder not in holder_ids:
                raise ValueError(f"unknown designating_holder {d.designating_holder}")
        for e in self.entities:
            if e.jurisdiction not in j_codes:
                raise ValueError(
                    f"entity {e.entity_id} references undeclared jurisdiction {e.jurisdiction}"
                )
            if e.parent_entity_id and e.parent_entity_id not in ent_ids:
                raise ValueError(
                    f"entity {e.entity_id} references unknown parent {e.parent_entity_id}"
                )
        for s in self.sites:
            if s.jurisdiction not in j_codes:
                raise ValueError(
                    f"site {s.site_id} references undeclared jurisdiction {s.jurisdiction}"
                )
        for ln in self.business_lines:
            if ln.entity_id not in ent_ids:
                raise ValueError(
                    f"business line {ln.line_id} references unknown entity {ln.entity_id}"
                )
        for d_fac in self.cap_table.debt_facilities:
            if d_fac.borrower_entity_id not in ent_ids:
                raise ValueError(f"debt facility {d_fac.instrument_id} references unknown borrower")
        for p in self.staff:
            if p.entity_id not in ent_ids:
                raise ValueError(f"staff {p.person_id} references unknown entity {p.entity_id}")
            if p.line_id not in line_ids:
                raise ValueError(f"staff {p.person_id} references unknown line {p.line_id}")
            if p.site_id not in site_ids:
                raise ValueError(f"staff {p.person_id} references unknown site {p.site_id}")
            if p.supervisor_id and p.supervisor_id not in staff_ids:
                raise ValueError(
                    f"staff {p.person_id} references unknown supervisor {p.supervisor_id}"
                )
        for edge in self.social_edges:
            if edge.source_id not in staff_ids or edge.target_id not in staff_ids:
                raise ValueError(
                    f"social edge references unknown staff ({edge.source_id}->{edge.target_id})"
                )
            if edge.source_id == edge.target_id:
                raise ValueError("social edge cannot self-loop")
        for cp in self.counterparties:
            if cp.entity_id not in ent_ids:
                raise ValueError(f"counterparty {cp.counterparty_id} references unknown entity")
            if cp.line_id not in line_ids:
                raise ValueError(f"counterparty {cp.counterparty_id} references unknown line")
            if cp.jurisdiction not in j_codes:
                raise ValueError(
                    f"counterparty {cp.counterparty_id} references unknown jurisdiction"
                )
        for seat_pid in (
            self.governance.ceo_person_id,
            self.governance.cfo_person_id,
            self.governance.gc_person_id,
            self.governance.sub_head_person_id,
        ):
            if seat_pid not in staff_ids:
                raise ValueError(f"governance key seat references unknown person {seat_pid}")
        if self.governance.sub_head_entity_id not in ent_ids:
            raise ValueError("governance.sub_head_entity_id must be a declared entity")
        return self

    def canonical_bytes(self) -> bytes:
        return json.dumps(
            self.model_dump(mode="json"),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")

    def fingerprint(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()

    @classmethod
    def export_json_schema(cls) -> dict[str, Any]:
        schema = cls.model_json_schema()
        schema["$id"] = "https://sableharbor.invalid/schemas/worldpack-mjcf-1.json"
        schema["x-schema-version"] = WORLDPACK_SCHEMA_VERSION
        return schema


def load_worldpack(source: str | Path | dict[str, Any]) -> WorldPackSpec:
    """Load and strictly validate a WorldPackSpec from dict, JSON file, or optional YAML file."""
    if isinstance(source, dict):
        return WorldPackSpec.model_validate(source)
    path = Path(source)
    text = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix in (".yaml", ".yml"):
        try:
            import yaml  # type: ignore[import-untyped]
        except ImportError as exc:
            raise WorldPackError(
                "YAML WorldPack loading requires PyYAML (`pip install pyyaml`); use JSON instead."
            ) from exc
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise WorldPackError("WorldPack root document must be a JSON/YAML object")
    return WorldPackSpec.model_validate(data)


def save_worldpack(pack: WorldPackSpec, destination: str | Path) -> Path:
    """Write a WorldPackSpec deterministically as canonical sorted JSON."""
    out = Path(destination)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(pack.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    return out
