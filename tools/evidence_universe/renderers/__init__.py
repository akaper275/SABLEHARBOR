"""Renderer dispatch across PDF, XLSX, PNG, EML, and LOG backends."""

from __future__ import annotations

from pathlib import Path

from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord


def render_artifact(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Dispatch artifact rendering by ``plan.fmt``."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if plan.fmt == "pdf":
        from tools.evidence_universe.renderers.pdf_renderer import render_pdf

        render_pdf(record, plan, brand, output_path)
    elif plan.fmt == "xlsx":
        from tools.evidence_universe.renderers.xlsx_renderer import render_xlsx

        render_xlsx(record, plan, brand, output_path)
    elif plan.fmt == "png":
        from tools.evidence_universe.renderers.png_renderer import render_png

        render_png(record, plan, brand, output_path)
    elif plan.fmt == "eml":
        from tools.evidence_universe.renderers.text_renderer import render_eml

        render_eml(record, plan, brand, output_path)
    elif plan.fmt == "log":
        from tools.evidence_universe.renderers.text_renderer import render_log

        render_log(record, plan, brand, output_path)
    else:
        raise ValueError(f"Unsupported artifact format: {plan.fmt!r}")
