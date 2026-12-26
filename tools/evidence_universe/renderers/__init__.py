"""Renderer dispatch contract across PDF, XLSX, PNG, EML, and LOG backends.

Template families produced by ``routing.py`` and consumed by M2/M3/M4 renderers:

- PDF (``tools.evidence_universe.renderers.pdf_renderer.render_pdf``):
  ``pdf_policy_standard``, ``pdf_governance_memo``, ``pdf_journal_voucher``,
  ``pdf_invoice_statement``, ``pdf_rail_waybill``, ``pdf_bol_scale_pod``,
  ``pdf_permit_ehs_certificate``, ``pdf_vendor_onboarding_w9``,
  ``pdf_lease_contract_abstract``, ``pdf_email_production_printout``,
  ``pdf_legal_compliance_dossier``, ``pdf_privacy_data_governance``,
  ``pdf_assurance_workpaper``, ``pdf_product_stagegate_memo``,
  ``pdf_change_ticket_report``, ``pdf_design_procurement_spec``,
  ``pdf_pbc_deficiency_letter``, ``pdf_binary_object_sheet``,
  ``pdf_text_fixture_sheet``.
- XLSX (``tools.evidence_universe.renderers.xlsx_renderer.render_xlsx``):
  ``xlsx_bank_reconciliation``, ``xlsx_trial_balance``, ``xlsx_account_reconciliation``,
  ``xlsx_cutoff_population``, ``xlsx_ar_aging``, ``xlsx_ppe_rollforward``,
  ``xlsx_payroll_tieout``, ``xlsx_lease_schedule``, ``xlsx_inventory_count``,
  ``xlsx_card_expense``, ``xlsx_workplace_bridge``, ``xlsx_register_schedule``.
- PNG (``tools.evidence_universe.renderers.png_renderer.render_png``):
  ``png_keystave_identity`` (``ui_vendor="keystave_identity"``),
  ``png_keystave_endpoint`` (``ui_vendor="keystave_endpoint"``),
  ``png_tavistock_hr`` (``ui_vendor="tavistock_hr"``),
  ``png_secops_telemetry`` (``ui_vendor="secops_telemetry"``),
  ``png_ledgerline_erp`` (``ui_vendor="ledgerline_erp"``),
  ``png_brightquill_admin`` (``ui_vendor="brightquill_admin"``),
  ``png_recovery_ops`` (``ui_vendor="recovery_ops"``),
  ``png_facility_acs`` (``ui_vendor="facility_acs"``),
  ``png_vendor_design_mockup`` (``ui_vendor="vendor_design_mockup"``).
- EML (``tools.evidence_universe.renderers.text_renderer.render_eml``):
  ``eml_rfc5322_verbatim``.
- LOG (``tools.evidence_universe.renderers.text_renderer.render_log``):
  ``log_structured_audit``.
"""

from __future__ import annotations

from collections.abc import Callable
from importlib import import_module
from pathlib import Path

from tools.evidence_universe.models import ArtifactFormat, BrandSpec, RenderPlan, SourceRecord

RendererFn = Callable[[SourceRecord, RenderPlan, BrandSpec, Path], None]

_RENDERER_TARGETS: dict[ArtifactFormat, tuple[str, str]] = {
    "pdf": ("tools.evidence_universe.renderers.pdf_renderer", "render_pdf"),
    "xlsx": ("tools.evidence_universe.renderers.xlsx_renderer", "render_xlsx"),
    "png": ("tools.evidence_universe.renderers.png_renderer", "render_png"),
    "eml": ("tools.evidence_universe.renderers.text_renderer", "render_eml"),
    "log": ("tools.evidence_universe.renderers.text_renderer", "render_log"),
}

_CUSTOM_REGISTRY: dict[ArtifactFormat, RendererFn] = {}


def register_renderer(fmt: ArtifactFormat, fn: RendererFn) -> None:
    """Register or override a renderer callable for a given output format."""
    _CUSTOM_REGISTRY[fmt] = fn


def get_renderer(fmt: ArtifactFormat) -> RendererFn:
    """Resolve the renderer callable for ``fmt``, lazily importing M2/M3/M4 modules."""
    if fmt in _CUSTOM_REGISTRY:
        return _CUSTOM_REGISTRY[fmt]
    if fmt not in _RENDERER_TARGETS:
        raise ValueError(f"Unsupported artifact format: {fmt!r}")
    module_name, attr_name = _RENDERER_TARGETS[fmt]
    module = import_module(module_name)
    fn = getattr(module, attr_name)
    return fn


def render_artifact(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Dispatch artifact rendering by ``plan.fmt`` to the registered renderer."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    renderer = get_renderer(plan.fmt)
    renderer(record, plan, brand, output_path)
