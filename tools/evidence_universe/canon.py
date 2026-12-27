"""Canon-state classifier ensuring zero fabrication of unestablished or non-deployed controls."""

from __future__ import annotations

from typing import Any

from tools.evidence_universe.models import CanonClassification, SourceRecord

# Benign descriptive/date-metadata keys whose value "NOT_ESTABLISHED" reflects an
# unrecorded historical creation date or scope disclaimer rather than a control deficiency.
_BENIGN_UNESTABLISHED_KEYS = frozenset(
    {
        "approval_document_at_fact_time",
        "created",
        "earlier_operating_history",
        "earlier_reception_continuity",
        "employment_status",
        "evidence",
        "nonoccurrence_status",
        "performance_fact_status",
        "prior_policy",
        "tenant_established",
        "trigger_status",
        "unregistered_channel_completeness",
        "unregistered_channels",
    }
)

_DEFICIENCY_MARKERS = (
    "LIVE_ASSET_SCAN_AND_PATCH_EXECUTION_NOT_ESTABLISHED",
    "UNESTABLISHED_NOT_INFERRED_FROM_EMPTY_EXPORT",
    "UNESTABLISHED_",
    "NOT_ESTABLISHED",
    "NOT_ASSERTED",
)

_DESIGN_MARKERS = (
    "DESIGN_ONLY",
    "DESIGN_REFERENCE_NOT_DEPLOYMENT",
)

_PROCUREMENT_MARKERS = (
    "PROVIDER_SELECTED_PROCUREMENT_PENDING",
    "PROCUREMENT_PENDING",
    "CONTRACT_EXECUTION_NOT_ASSERTED",
    "SUBMITTED_AWAITING_EXECUTED_CONTRACT",
)

_PROVISIONAL_MARKERS = (
    "LOCAL_DATA_ONLY_NOT_VENDOR_EXPORT_OR_DEPLOYMENT",
    "EXPLICIT_LOCAL_RULE_NOT_ACCEPTED_CORPORATE_POLICY",
    "LOCAL_EXERCISE_RULE_NOT_ACCEPTED_ENTERPRISE_POLICY",
    "LOCAL_SECURITY_LOG_COLLECTION_EXERCISE_NOT_DEPLOYED_SIEM_OR_CORPORATE_COVERAGE",
)

_COLO_PROVIDER_TOKENS = (
    "RUNTIME-RENO-COLO",
    "RUNTIME-BOISE-DR",
    "CP-SWITCH",
    "CP-IDACORE",
)


def _has_bool(flags: dict[str, list[Any]], key: str, expected: bool) -> bool:
    return any(type(val) is bool and val is expected for val in flags.get(key, ()))


def _has_int(flags: dict[str, list[Any]], key: str, expected: int) -> bool:
    return any(type(val) is int and val == expected for val in flags.get(key, ()))


def _walk_payload(
    obj: Any,
    strings: list[tuple[str, str]],
    flags: dict[str, list[Any]],
    key_prefix: str = "",
) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_str = str(k)
            if isinstance(v, str):
                strings.append((key_str, v))
            elif type(v) is bool or type(v) is int:
                flags.setdefault(key_str, []).append(v)
            else:
                _walk_payload(v, strings, flags, key_str)
    elif isinstance(obj, list):
        for item in obj:
            _walk_payload(item, strings, flags, key_prefix)
    elif isinstance(obj, str):
        strings.append((key_prefix, obj))


def _detect_vendor_design_target(strings: list[tuple[str, str]]) -> str | None:
    joined = " ".join(v for _, v in strings)
    targets: list[str] = []
    if "Okta" in joined:
        targets.append("Okta")
    if "IBM Security Verify" in joined:
        targets.append("IBM Security Verify")
    if "SAP SuccessFactors" in joined or "SuccessFactors" in joined:
        targets.append("SAP SuccessFactors")
    if "IBM MaaS360" in joined or "MaaS360" in joined:
        targets.append("IBM MaaS360")
    if any(tok in joined for tok in ("Palo Alto", "Cortex XDR", "Prisma Access", "Prisma Cloud")):
        targets.append("Palo Alto Cortex/Prisma")
    if any(tok in joined for tok in _COLO_PROVIDER_TOKENS):
        targets.append("Switch Reno / IDACORE Boise")
    if not targets:
        return None
    return " / ".join(sorted(set(targets)))


def classify_canon_state(record: SourceRecord) -> CanonClassification:
    """Classify canon deployment/assurance status in strict precedence order."""
    strings: list[tuple[str, str]] = []
    flags: dict[str, list[Any]] = {}

    if isinstance(record.payload, (dict, list)):
        _walk_payload(record.payload, strings, flags)
    elif isinstance(record.payload, str):
        strings.append(("text", record.payload))
    elif isinstance(record.payload, bytes):
        strings.append(("bytes", record.payload.decode("utf-8", errors="ignore")))

    vendor_target = _detect_vendor_design_target(strings)

    # 1. DEFICIENCY_UNESTABLISHED (highest precedence)
    deficiency_reasons: list[str] = []
    for k, v in strings:
        if k in _BENIGN_UNESTABLISHED_KEYS:
            continue
        upper = v.upper()
        for marker in _DEFICIENCY_MARKERS:
            if marker in upper:
                deficiency_reasons.append(f"marker:{k}={marker}")
                break
        if "UNESTABLISHED;" in upper:
            deficiency_reasons.append(f"marker:{k}=UNESTABLISHED")
        if k == "external_performance_state" and upper == "NOT_VERIFIED":
            deficiency_reasons.append(f"marker:{k}=NOT_VERIFIED")

    if _has_bool(flags, "business_unit_and_customer_objectives_accepted", False):
        deficiency_reasons.append("flag:business_unit_and_customer_objectives_accepted=false")

    has_colo_provider = any(
        tok in v.upper() for _, v in strings for tok in ("CP-IDACORE", "CP-SWITCH")
    )
    if _has_int(flags, "diligence_support_obtained", 0) and (
        _has_bool(flags, "historical_gap_retained", True) or has_colo_provider
    ):
        deficiency_reasons.append("flag:diligence_support_obtained=0_with_gap_or_provider")

    if deficiency_reasons:
        return CanonClassification(
            state="DEFICIENCY_UNESTABLISHED",
            reasons=tuple(sorted(set(deficiency_reasons))),
            watermark_text="DEFICIENCY — NOT ESTABLISHED",
            vendor_design_target=vendor_target,
        )

    # 2. DESIGN_ONLY
    design_reasons: list[str] = []
    for k, v in strings:
        upper = v.upper()
        for marker in _DESIGN_MARKERS:
            if marker in upper:
                design_reasons.append(f"marker:{k}={marker}")
                break

    if _has_bool(flags, "mapping_is_design_only", True):
        design_reasons.append("flag:mapping_is_design_only=true")
    if _has_bool(flags, "actual_deployed_component", False):
        design_reasons.append("flag:actual_deployed_component=false")
    if _has_bool(flags, "actual_supplier_selected_or_contracted", False):
        design_reasons.append("flag:actual_supplier_selected_or_contracted=false")

    # Sept 2026 / local exercise vendor-direction lifecycle fixtures (non-deployed target)
    if record.system.startswith(("baseline-lifecycle.", "lifecycle-history.")) and any(
        "LOCAL_DATA_ONLY_NOT_VENDOR_EXPORT_OR_DEPLOYMENT" in v.upper() for _, v in strings
    ):
        design_reasons.append("lifecycle_fixture:local_exercise_vendor_direction_not_deployed")

    if design_reasons:
        return CanonClassification(
            state="DESIGN_ONLY",
            reasons=tuple(sorted(set(design_reasons))),
            watermark_text="DESIGN_ONLY / PROCUREMENT_PENDING — NOT DEPLOYED",
            vendor_design_target=vendor_target,
        )

    # 3. PROCUREMENT_PENDING
    proc_reasons: list[str] = []
    for k, v in strings:
        upper = v.upper()
        for marker in _PROCUREMENT_MARKERS:
            if marker in upper:
                proc_reasons.append(f"marker:{k}={marker}")
                break
        if k == "external_assurance_status" and upper == "NOT_REQUESTED_NOT_RECEIVED":
            proc_reasons.append(f"marker:{k}=NOT_REQUESTED_NOT_RECEIVED")
    if _has_bool(flags, "contract_executed", False):
        proc_reasons.append("flag:contract_executed=false")
    if _has_bool(flags, "real_deployment", False) or _has_bool(flags, "real_device_write", False):
        proc_reasons.append("flag:real_deployment_or_device_write=false")
    if _has_bool(flags, "real_world_provider_operation", False):
        proc_reasons.append("flag:real_world_provider_operation=false")
    is_colo_onboarding = any(
        k == "category" and v.upper() == "COLOCATION_PROVIDER" for k, v in strings
    )
    if is_colo_onboarding and (
        _has_bool(flags, "vendor_record_created", False)
        or any(
            tok in v.upper()
            for _, v in strings
            for tok in (
                "SUBMITTED_AWAITING_EXECUTED_CONTRACT",
                "CONTRACT_EXECUTION_NOT_ASSERTED",
            )
        )
    ):
        proc_reasons.append("colo_onboarding:uncontracted_vendor_record_not_created")
    has_colo_or_provider_ref = any(
        tok in v.upper() for _, v in strings for tok in _COLO_PROVIDER_TOKENS
    )
    if _has_bool(flags, "operating", False) and has_colo_or_provider_ref:
        proc_reasons.append("flag:operating=false_for_colo_provider")

    if proc_reasons:
        return CanonClassification(
            state="PROCUREMENT_PENDING",
            reasons=tuple(sorted(set(proc_reasons))),
            watermark_text="DESIGN_ONLY / PROCUREMENT_PENDING — NOT DEPLOYED",
            vendor_design_target=vendor_target,
        )

    # 4. PROVISIONAL_LOCAL
    prov_reasons: list[str] = []
    if isinstance(record.payload, dict) and record.payload.get("epistemic_state") == "PROVISIONAL":
        prov_reasons.append("epistemic_state=PROVISIONAL")
    for k, v in strings:
        upper = v.upper()
        if upper == "PROVISIONAL":
            prov_reasons.append(f"field:{k}=PROVISIONAL")
        for marker in _PROVISIONAL_MARKERS:
            if marker in upper:
                prov_reasons.append(f"marker:{k}={marker}")
                break
    schema_val = str(record.payload.get("schema", "")) if isinstance(record.payload, dict) else ""
    if _has_bool(flags, "real_world_operation", False) and schema_val.startswith(
        "SH_FICTIONAL_2027_SELECTED_"
    ):
        prov_reasons.append("flag:real_world_operation=false_selected_exercise")

    if prov_reasons:
        return CanonClassification(
            state="PROVISIONAL_LOCAL",
            reasons=tuple(sorted(set(prov_reasons))),
            watermark_text="PROVISIONAL — LOCAL EXERCISE ONLY",
            vendor_design_target=vendor_target,
        )

    # 5. OPERATING_RECORDED
    return CanonClassification(
        state="OPERATING_RECORDED",
        reasons=(),
        watermark_text=None,
        vendor_design_target=None,
    )
