"""Shared immutable dataclasses and type aliases for the Evidence Universe Compiler."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

ArtifactFormat = Literal["pdf", "xlsx", "png", "eml", "log"]

CanonState = Literal[
    "OPERATING_RECORDED",
    "PROVISIONAL_LOCAL",
    "DESIGN_ONLY",
    "PROCUREMENT_PENDING",
    "DEFICIENCY_UNESTABLISHED",
]

FORMAT_MEDIA_TYPES: dict[ArtifactFormat, str] = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "png": "image/png",
    "eml": "message/rfc822",
    "log": "text/plain; charset=utf-8",
}


@dataclass(frozen=True)
class CanonClassification:
    state: CanonState
    reasons: tuple[str, ...]
    watermark_text: str | None
    vendor_design_target: str | None


@dataclass(frozen=True)
class SourceRecord:
    history_id: str
    branch: str
    company: str
    system: str
    record: str
    version: int
    extension_id: str
    event_at: str
    available_at: str
    imported_at: str
    origin: str
    media_type: str
    source_path: str
    source_sha256: str
    delivered_sha256: str
    relationship: str
    system_owner: str
    provenance: dict[str, Any]
    payload: dict[str, Any] | list[Any] | str | bytes


@dataclass(frozen=True)
class BrandSpec:
    slug: str
    display_name: str
    primary_hex: str
    accent_hex: str
    paper_hex: str
    dark_hex: str
    logo_light_path: str
    logo_dark_path: str
    mark_path: str


@dataclass(frozen=True)
class ControlMapping:
    control_code: str
    ccf_controls: tuple[str, ...]
    soc1_criteria: tuple[str, ...]
    soc2_criteria: tuple[str, ...]
    domain: str


@dataclass(frozen=True)
class CatalogControl:
    control_id: str
    domain: str
    statement: str
    objective: str
    owner_role: str
    frequency: str
    natural_evidence: str
    primary_person_id: str
    custodian_person_id: str
    reviewer_person_id: str
    operating_reviewer_person_id: str
    soc1_criteria: tuple[str, ...]
    soc2_criteria: tuple[str, ...]


@dataclass(frozen=True)
class RenderPlan:
    artifact_id: str
    rel_path: str
    fmt: ArtifactFormat
    template_family: str
    ui_vendor: str | None
    brand_slug: str
    slot_key: str
    title: str
    control: ControlMapping
    canon: CanonClassification
    supersedes: str | None


@dataclass(frozen=True)
class CompiledArtifact:
    artifact_id: str
    history_id: str
    path: str
    control_code: str
    slot_key: str
    title: str
    media_type: str
    sha256: str
    source_sha256: str
    event_at: str
    supersedes: str | None
    extension_id: str
    system: str
    record: str
    version: int
    template_family: str
    brand_slug: str
    canon_state: CanonState
    ccf_controls: tuple[str, ...]
    soc1_criteria: tuple[str, ...]
    soc2_criteria: tuple[str, ...]
    has_exceptions: bool
    bytes: int = 0
