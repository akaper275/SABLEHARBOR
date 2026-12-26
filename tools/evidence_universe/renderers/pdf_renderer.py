"""Deterministic ReportLab 5.2.0 PDF renderer for SABLEHARBOR's Evidence Universe."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import reportlab.rl_config
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate

from tools.evidence_universe.brands import COUNTERPARTY_LOGOS
from tools.evidence_universe.models import BrandSpec, RenderPlan, SourceRecord
from tools.evidence_universe.renderers.pdf_templates import (
    build_pdf_story,
    build_styles,
    sanitize_text,
)

# Encode compressed PDF streams natively in binary rather than ASCII85 (~20% smaller,
# avoiding ASCII85 token-prefix collisions) while preserving invariant=1 determinism.
reportlab.rl_config.useA85 = 0

PAGE_WIDTH, PAGE_HEIGHT = letter  # 612 x 792 pt
LEFT_MARGIN = 44.0
RIGHT_MARGIN = 44.0
TOP_MARGIN = 74.0
BOTTOM_MARGIN = 58.0
CONTENT_WIDTH = PAGE_WIDTH - LEFT_MARGIN - RIGHT_MARGIN  # 524 pt
CONTENT_HEIGHT = PAGE_HEIGHT - TOP_MARGIN - BOTTOM_MARGIN  # 660 pt

_FONTS_REGISTERED = False
_LOGO_THUMB_CACHE: dict[str, tuple[bytes, int, int]] = {}


def _ensure_fonts_registered() -> None:
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return
    pdfmetrics.registerFont(TTFont("NotoSans", "/usr/share/fonts/noto/NotoSans-Regular.ttf"))
    pdfmetrics.registerFont(TTFont("NotoSans-Bold", "/usr/share/fonts/noto/NotoSans-Bold.ttf"))
    pdfmetrics.registerFont(TTFont("NotoSans-Italic", "/usr/share/fonts/noto/NotoSans-Italic.ttf"))
    pdfmetrics.registerFont(
        TTFont("NotoSans-BoldItalic", "/usr/share/fonts/noto/NotoSans-BoldItalic.ttf")
    )
    pdfmetrics.registerFontFamily(
        "NotoSans",
        normal="NotoSans",
        bold="NotoSans-Bold",
        italic="NotoSans-Italic",
        boldItalic="NotoSans-BoldItalic",
    )
    pdfmetrics.registerFont(
        TTFont("AdwaitaMono", "/usr/share/fonts/Adwaita/AdwaitaMono-Regular.ttf")
    )
    pdfmetrics.registerFont(
        TTFont("AdwaitaMono-Bold", "/usr/share/fonts/Adwaita/AdwaitaMono-Bold.ttf")
    )
    pdfmetrics.registerFontFamily(
        "AdwaitaMono",
        normal="AdwaitaMono",
        bold="AdwaitaMono-Bold",
        italic="AdwaitaMono",
        boldItalic="AdwaitaMono-Bold",
    )
    _FONTS_REGISTERED = True


def _get_cached_logo_png(
    rel_path: str, max_px: tuple[int, int] = (420, 102)
) -> tuple[bytes, int, int]:
    """Load, resize to 300-DPI thumbnail, and cache PNG bytes per process."""
    cache_key = f"{rel_path}:{max_px[0]}x{max_px[1]}"
    cached = _LOGO_THUMB_CACHE.get(cache_key)
    if cached is not None:
        return cached
    path = Path(rel_path)
    with Image.open(path) as img:
        copy = img.copy()
        copy.thumbnail(max_px, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        copy.save(buf, format="PNG", compress_level=6, optimize=False)
        entry = (buf.getvalue(), copy.width, copy.height)
    _LOGO_THUMB_CACHE[cache_key] = entry
    return entry


def _fit_box(src_w: int, src_h: int, max_w: float, max_h: float) -> tuple[float, float]:
    if src_w <= 0 or src_h <= 0:
        return max_w, max_h
    scale = min(max_w / src_w, max_h / src_h)
    return src_w * scale, src_h * scale


def _detect_counterparty_logo(record: SourceRecord) -> str | None:
    if not isinstance(record.payload, (dict, list, str)):
        return None
    blob = (
        record.payload
        if isinstance(record.payload, str)
        else json.dumps(record.payload, ensure_ascii=False)
    ).lower()
    if "northstar" in blob:
        return COUNTERPARTY_LOGOS["northstar-minerals"]
    if "demotte" in blob:
        return COUNTERPARTY_LOGOS["demotte-reclamation-services"]
    if "kelly-gang" in blob or "kelly gang" in blob:
        return COUNTERPARTY_LOGOS["kelly-gang-mining"]
    return None


def _short_utc(ts: str) -> str:
    cleaned = ts.strip()
    if cleaned.endswith("+00:00"):
        cleaned = cleaned[:-6] + "Z"
    if "." in cleaned and cleaned.endswith("Z"):
        head, _frac = cleaned.split(".", 1)
        cleaned = head + "Z"
    return cleaned[:24]


def _truncate_to_width(text: str, font_name: str, font_size: float, max_width: float) -> str:
    if pdfmetrics.stringWidth(text, font_name, font_size) <= max_width:
        return text
    ellipsis = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if pdfmetrics.stringWidth(text[:mid] + ellipsis, font_name, font_size) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo] + ellipsis) if lo > 0 else ellipsis


class NumberedCanvas(canvas.Canvas):
    """Two-pass deterministic Canvas drawing ``Page X of Y`` footer right text."""

    def __init__(self, *args: Any, footer_utc: str = "", **kwargs: Any) -> None:
        kwargs["invariant"] = 1
        super().__init__(*args, **kwargs)
        self._footer_utc = footer_utc
        self._saved_page_states: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_right_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_right_footer(self, total_pages: int) -> None:
        self.saveState()
        self.setFont("NotoSans", 7.5)
        self.setFillColor(colors.HexColor("#475569"))
        right_str = f"Page {self._pageNumber} of {total_pages} | UTC: {self._footer_utc}"
        self.drawRightString(PAGE_WIDTH - RIGHT_MARGIN, 30.0, right_str)
        self.restoreState()


def _canon_badge_style(plan: RenderPlan) -> tuple[str, str, str]:
    state = plan.canon.state
    if state == "OPERATING_RECORDED":
        return "OPERATING RECORDED", "#ECFDF5", "#065F46"
    if state == "PROVISIONAL_LOCAL":
        return "PROVISIONAL — LOCAL EXERCISE", "#FFFBEB", "#92400E"
    if state == "DESIGN_ONLY":
        return "DESIGN ONLY — NOT DEPLOYED", "#FEF2F2", "#991B1B"
    if state == "PROCUREMENT_PENDING":
        return "PROCUREMENT PENDING", "#FEF2F2", "#991B1B"
    return "DEFICIENCY — NOT ESTABLISHED", "#FEF2F2", "#7F1D1D"


def render_pdf(
    record: SourceRecord,
    plan: RenderPlan,
    brand: BrandSpec,
    output_path: Path,
) -> None:
    """Render a SourceRecord + RenderPlan into a deterministic, canon-faithful PDF."""
    _ensure_fonts_registered()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    styles = build_styles(brand)
    story = build_pdf_story(record, plan, brand, styles)

    logo_bytes, logo_px_w, logo_px_h = _get_cached_logo_png(brand.logo_light_path)
    cp_rel = _detect_counterparty_logo(record)
    cp_logo_data = _get_cached_logo_png(cp_rel, max_px=(240, 72)) if cp_rel else None

    short_utc = _short_utc(record.event_at)
    badge_label, badge_bg, badge_fg = _canon_badge_style(plan)
    accent_color = colors.HexColor(brand.accent_hex)
    primary_color = colors.HexColor(brand.primary_hex)

    def _draw_page_chrome(canv: canvas.Canvas, _doc: BaseDocTemplate) -> None:
        canv.saveState()

        # 1. Diagonal background watermark (behind flowables)
        if plan.canon.watermark_text:
            canv.saveState()
            wm_text = sanitize_text(plan.canon.watermark_text)
            wm_color = (
                colors.HexColor("#B45309")
                if plan.canon.state == "PROVISIONAL_LOCAL"
                else colors.HexColor("#991B1B")
            )
            canv.setFillColor(wm_color, alpha=0.09)
            font_size = 34.0
            while (
                font_size > 16.0
                and pdfmetrics.stringWidth(wm_text, "NotoSans-Bold", font_size) > 540.0
            ):
                font_size -= 2.0
            canv.setFont("NotoSans-Bold", font_size)
            canv.translate(PAGE_WIDTH / 2.0, PAGE_HEIGHT / 2.0)
            canv.rotate(35.0)
            canv.drawCentredString(0.0, 0.0, wm_text)
            canv.restoreState()

        # 2. Header band (y = 738..778 pt)
        draw_w, draw_h = _fit_box(logo_px_w, logo_px_h, 140.0, 34.0)
        logo_y = 740.0 + (34.0 - draw_h) / 2.0
        canv.drawImage(
            ImageReader(io.BytesIO(logo_bytes)),
            LEFT_MARGIN,
            logo_y,
            width=draw_w,
            height=draw_h,
            preserveAspectRatio=True,
            mask="auto",
        )

        if cp_logo_data is not None:
            cp_bytes, cp_w, cp_h = cp_logo_data
            sep_x = LEFT_MARGIN + draw_w + 8.0
            canv.setStrokeColor(colors.HexColor("#CBD5E1"))
            canv.setLineWidth(0.75)
            canv.line(sep_x, 743.0, sep_x, 771.0)
            cp_dw, cp_dh = _fit_box(cp_w, cp_h, 80.0, 24.0)
            cp_y = 742.0 + (26.0 - cp_dh) / 2.0
            canv.drawImage(
                ImageReader(io.BytesIO(cp_bytes)),
                sep_x + 7.0,
                cp_y,
                width=cp_dw,
                height=cp_dh,
                preserveAspectRatio=True,
                mask="auto",
            )

        # Top-right badge & record metadata (strictly within x <= 568, max width 260 pt)
        right_x = PAGE_WIDTH - RIGHT_MARGIN
        badge_text_w = pdfmetrics.stringWidth(badge_label, "NotoSans-Bold", 7.2)
        pill_w = min(230.0, badge_text_w + 14.0)
        pill_h = 13.5
        pill_x = right_x - pill_w
        pill_y = 763.5
        canv.setFillColor(colors.HexColor(badge_bg))
        canv.setStrokeColor(colors.HexColor(badge_fg))
        canv.setLineWidth(0.6)
        canv.roundRect(pill_x, pill_y, pill_w, pill_h, 3.0, stroke=1, fill=1)
        canv.setFont("NotoSans-Bold", 7.2)
        canv.setFillColor(colors.HexColor(badge_fg))
        canv.drawCentredString(pill_x + pill_w / 2.0, pill_y + 4.0, badge_label)

        meta_line_1 = _truncate_to_width(
            sanitize_text(f"{brand.display_name} | {record.history_id}"),
            "NotoSans-Bold",
            7.5,
            255.0,
        )
        canv.setFont("NotoSans-Bold", 7.5)
        canv.setFillColor(primary_color)
        canv.drawRightString(right_x, 752.5, meta_line_1)

        meta_line_2 = _truncate_to_width(
            sanitize_text(f"{record.record} • v{record.version}"),
            "AdwaitaMono",
            7.2,
            255.0,
        )
        canv.setFont("AdwaitaMono", 7.2)
        canv.setFillColor(colors.HexColor("#475569"))
        canv.drawRightString(right_x, 742.0, meta_line_2)

        # Header accent rule at y = 734 pt
        canv.setStrokeColor(accent_color)
        canv.setLineWidth(1.1)
        canv.line(LEFT_MARGIN, 734.0, PAGE_WIDTH - RIGHT_MARGIN, 734.0)

        # 3. Footer rule at y = 48 pt & left footer string at y = 30 pt
        canv.setStrokeColor(colors.HexColor("#CBD5E1"))
        canv.setLineWidth(0.6)
        canv.line(LEFT_MARGIN, 48.0, PAGE_WIDTH - RIGHT_MARGIN, 48.0)

        left_footer = (
            f"Sable Harbor Synthetic Archive | {record.history_id} | "
            f"{plan.control.control_code} | {record.source_sha256[:12]}"
        )
        left_footer = _truncate_to_width(sanitize_text(left_footer), "NotoSans", 7.5, 325.0)
        canv.setFont("NotoSans", 7.5)
        canv.setFillColor(colors.HexColor("#475569"))
        canv.drawString(LEFT_MARGIN, 30.0, left_footer)

        canv.restoreState()

    buf = io.BytesIO()
    frame = Frame(
        LEFT_MARGIN,
        BOTTOM_MARGIN,
        CONTENT_WIDTH,
        CONTENT_HEIGHT,
        leftPadding=0.0,
        rightPadding=0.0,
        topPadding=0.0,
        bottomPadding=0.0,
        id="body",
    )
    doc = BaseDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=LEFT_MARGIN,
        rightMargin=RIGHT_MARGIN,
        topMargin=TOP_MARGIN,
        bottomMargin=BOTTOM_MARGIN,
        title=sanitize_text(plan.title)[:120],
        author="Sable Harbor Evidence Universe Compiler",
        subject=sanitize_text(f"{record.system} | {plan.control.control_code}"),
        creator="tools.evidence_universe.renderers.pdf_renderer",
        invariant=1,
    )
    doc.addPageTemplates(
        [PageTemplate(id="main", frames=[frame], onPage=_draw_page_chrome, pagesize=letter)]
    )
    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: NumberedCanvas(
            *args, footer_utc=short_utc, **kwargs
        ),
    )
    output_path.write_bytes(buf.getvalue())
