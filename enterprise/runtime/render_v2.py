"""Render editable SVG/PDF/PNG concept plates from runtime inputs, never as-built plans."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date
from html import escape
from pathlib import Path

import pymupdf

from .design import floor_rooms
from .model import export, load

# Archival Sable Harbor engineering palette
PAPER = "#faf9f5"
WHITE = "#ffffff"
NAVY = "#172e40"
NAVY_SOFT = "#2b465c"
TEAL = "#1b716d"
TEAL_FILL = "#e7f1f0"
SLATE_FILL = "#edf2f5"
GOLD = "#b68436"
GOLD_FILL = "#f6efe1"
CRIMSON = "#a8323e"
CRIMSON_FILL = "#f7e8ea"
MUTED = "#55636e"
RULE = "#ccd5dc"
GRID = "#e4e8eb"
FONT = "DejaVu Sans, Liberation Sans, Arial, sans-serif"
MONO = "DejaVu Sans Mono, Liberation Mono, monospace"

WIDTH = 1400
HEIGHT = 900


class PlateSVG:
    """Lightweight deterministic SVG builder for 1400x900 engineering concept plates."""

    def __init__(self, plate_no: int, title: str, limit: str):
        self.plate_no = plate_no
        self.title = title
        self.limit = limit
        self.defs: list[str] = []
        self.body: list[str] = []

    def add(self, raw: str) -> None:
        self.body.append(raw)

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str = WHITE,
        stroke: str = TEAL,
        sw: float = 1.4,
        rx: float = 4,
        dash: str | None = None,
        fill_opacity: float | None = None,
    ) -> None:
        attrs = [
            f'x="{x:.1f}"',
            f'y="{y:.1f}"',
            f'width="{w:.1f}"',
            f'height="{h:.1f}"',
            f'fill="{fill}"',
            f'stroke="{stroke}"',
            f'stroke-width="{sw:.2f}"',
        ]
        if rx:
            attrs.append(f'rx="{rx:.1f}"')
        if dash:
            attrs.append(f'stroke-dasharray="{dash}"')
        if fill_opacity is not None:
            attrs.append(f'fill-opacity="{fill_opacity:.2f}"')
        self.add(f"<rect {' '.join(attrs)}/>")

    def _arrowhead(
        self, x1: float, y1: float, x2: float, y2: float, color: str, size: float = 8.5
    ) -> None:
        ang = math.atan2(y2 - y1, x2 - x1)
        left = (x2 - size * math.cos(ang - 0.42), y2 - size * math.sin(ang - 0.42))
        right = (x2 - size * math.cos(ang + 0.42), y2 - size * math.sin(ang + 0.42))
        self.add(
            f'<polygon points="{x2:.1f},{y2:.1f} {left[0]:.1f},{left[1]:.1f} '
            f'{right[0]:.1f},{right[1]:.1f}" fill="{color}"/>'
        )

    def _dashed_segments(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        stroke: str,
        sw: float,
        dash_len: float = 7.0,
        gap_len: float = 5.0,
    ) -> None:
        dist = math.hypot(x2 - x1, y2 - y1)
        if dist < 1e-3:
            return
        ux, uy = (x2 - x1) / dist, (y2 - y1) / dist
        pos = 0.0
        while pos < dist:
            end = min(dist, pos + dash_len)
            sx, sy = x1 + ux * pos, y1 + uy * pos
            ex, ey = x1 + ux * end, y1 + uy * end
            self.add(
                f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                f'stroke="{stroke}" stroke-width="{sw:.2f}" stroke-linecap="butt"/>'
            )
            pos += dash_len + gap_len

    def line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        stroke: str = RULE,
        sw: float = 1.2,
        dash: str | None = None,
        marker_end: str | None = None,
        marker_start: str | None = None,
    ) -> None:
        color_map = {"arr-gold": GOLD, "arr-teal": TEAL, "arr-navy": NAVY}
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy) or 1.0
        sx, sy, ex, ey = x1, y1, x2, y2
        if marker_start:
            sx += (dx / dist) * 6.0
            sy += (dy / dist) * 6.0
        if marker_end:
            ex -= (dx / dist) * 6.0
            ey -= (dy / dist) * 6.0
        if dash:
            parts = [float(p) for p in dash.split(",")]
            self._dashed_segments(
                sx, sy, ex, ey, stroke, sw, parts[0], parts[1] if len(parts) > 1 else parts[0]
            )
        else:
            self.add(
                f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
                f'stroke="{stroke}" stroke-width="{sw:.2f}"/>'
            )
        if marker_end:
            self._arrowhead(x1, y1, x2, y2, color_map.get(marker_end, stroke))
        if marker_start:
            self._arrowhead(x2, y2, x1, y1, color_map.get(marker_start, stroke))

    def polyline(
        self,
        pts: list[tuple[float, float]],
        *,
        stroke: str = TEAL,
        sw: float = 2.0,
        dash: str | None = None,
        marker_end: str | None = None,
        marker_start: str | None = None,
    ) -> None:
        if len(pts) < 2:
            return
        for i in range(len(pts) - 1):
            p1, p2 = pts[i], pts[i + 1]
            m_start = marker_start if i == 0 else None
            m_end = marker_end if i == len(pts) - 2 else None
            self.line(
                p1[0],
                p1[1],
                p2[0],
                p2[1],
                stroke=stroke,
                sw=sw,
                dash=dash,
                marker_start=m_start,
                marker_end=m_end,
            )

    def text(
        self,
        x: float,
        y: float,
        content: str,
        *,
        size: float = 13,
        fill: str = NAVY,
        weight: str = "normal",
        anchor: str = "start",
        family: str = FONT,
        rotate: float | None = None,
        letter_spacing: float | None = None,
    ) -> None:
        attrs = [
            f'x="{x:.1f}"',
            f'y="{y:.1f}"',
            f'font-family="{family}"',
            f'font-size="{size:.1f}"',
            f'fill="{fill}"',
            f'text-anchor="{anchor}"',
        ]
        if weight != "normal":
            attrs.append(f'font-weight="{weight}"')
        if letter_spacing is not None:
            attrs.append(f'letter-spacing="{letter_spacing:.1f}"')
        if rotate is not None:
            attrs.append(f'transform="rotate({rotate:.1f} {x:.1f} {y:.1f})"')
        self.add(f"<text {' '.join(attrs)}>{escape(content)}</text>")

    def lines(
        self,
        x: float,
        y_center: float,
        items: list[tuple[str, float, str, str]],
        *,
        anchor: str = "middle",
        gap: float = 5.5,
        family: str = FONT,
    ) -> None:
        total_h = sum(sz for _, sz, _, _ in items) + gap * max(0, len(items) - 1)
        cur = y_center - total_h / 2
        for text, sz, fill, weight in items:
            self.text(
                x,
                cur + sz * 0.82,
                text,
                size=sz,
                fill=fill,
                weight=weight,
                anchor=anchor,
                family=family,
            )
            cur += sz + gap

    def card(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        heading: str,
        rows: list[str],
        *,
        badge: str | None = None,
        fill: str = WHITE,
        accent: str = TEAL,
        badge_bg: str = TEAL_FILL,
        badge_fg: str = TEAL,
        heading_size: float = 15,
        body_size: float = 12.5,
    ) -> None:
        self.rect(x, y, w, h, fill=fill, stroke=RULE, sw=1.3, rx=4)
        self.rect(x, y, w, 4.5, fill=accent, stroke="none", sw=0, rx=2)
        cy = y + 24
        if badge:
            bw = min(w - 32, max(88, len(badge) * 6.8 + 18))
            self.rect(x + 16, y + 14, bw, 20, fill=badge_bg, stroke="none", sw=0, rx=3)
            self.text(
                x + 25,
                y + 27.8,
                badge,
                size=9.5,
                fill=badge_fg,
                weight="bold",
                family=MONO,
                letter_spacing=0.6,
            )
            cy = y + 54
        self.text(x + 16, cy, heading, size=heading_size, fill=NAVY, weight="bold")
        cy += 22
        for idx, line in enumerate(rows):
            self.text(
                x + 16,
                cy + idx * (body_size + 7.5),
                line,
                size=body_size,
                fill=MUTED if idx < len(rows) - 1 or len(rows) > 1 else NAVY,
                weight="normal",
            )

    def pill(
        self,
        cx: float,
        cy: float,
        label: str,
        *,
        fill: str = PAPER,
        stroke: str = GOLD,
        fg: str = NAVY,
        size: float = 10.5,
    ) -> None:
        w = max(84, len(label) * (size * 0.60) + 20)
        h = 22
        self.rect(cx - w / 2, cy - h / 2, w, h, fill=fill, stroke=stroke, sw=1.1, rx=11)
        self.text(cx, cy + size * 0.34, label, size=size, fill=fg, weight="bold", anchor="middle")

    def north_arrow(self, cx: float, cy: float) -> None:
        self.add(
            f'<polygon points="{cx:.1f},{cy - 18:.1f} {cx - 6:.1f},{cy + 4:.1f} '
            f'{cx:.1f},{cy - 1:.1f}" fill="{NAVY}"/>'
        )
        self.add(
            f'<polygon points="{cx:.1f},{cy - 18:.1f} {cx + 6:.1f},{cy + 4:.1f} '
            f'{cx:.1f},{cy - 1:.1f}" fill="{WHITE}" stroke="{NAVY}" stroke-width="1"/>'
        )
        self.text(cx, cy + 17, "N", size=11, fill=NAVY, weight="bold", anchor="middle")

    def render(self) -> str:
        header = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
            f'viewBox="0 0 {WIDTH} {HEIGHT}">',
            "<defs>",
            *self.defs,
            "</defs>",
            f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{PAPER}"/>',
            f'<rect x="24" y="24" width="{WIDTH - 48}" height="{HEIGHT - 48}" '
            f'fill="none" stroke="{NAVY}" stroke-width="1.3"/>',
            f'<rect x="28" y="28" width="{WIDTH - 56}" height="{HEIGHT - 56}" '
            f'fill="none" stroke="{RULE}" stroke-width="0.8"/>',
            # Header strip
            f'<text x="48" y="54" font-family="{MONO}" font-size="10.5" font-weight="bold" '
            f'fill="{TEAL}" letter-spacing="1.2">SABLE HARBOR  ·  RUNTIME ESTATE CONCEPT</text>',
            f'<text x="{WIDTH - 48}" y="54" font-family="{MONO}" font-size="10.5" '
            f'fill="{MUTED}" text-anchor="end">'
            f"PLATE {self.plate_no:02d} / 12  ·  2026-09-11</text>",
            f'<text x="48" y="88" font-family="{FONT}" font-size="25" font-weight="bold" '
            f'fill="{NAVY}">{escape(self.title)}</text>',
            f'<text x="48" y="109" font-family="{FONT}" font-size="11.5" fill="{MUTED}">'
            "SYNTHETIC DESIGN / PROCUREMENT PENDING  ·  NOT AS-BUILT OR COMMISSIONED</text>",
            f'<line x1="48" y1="122" x2="{WIDTH - 48}" y2="122" '
            f'stroke="{NAVY}" stroke-width="1.4"/>',
            f'<line x1="48" y1="125" x2="220" y2="125" stroke="{GOLD}" stroke-width="2.5"/>',
        ]
        footer = [
            f'<line x1="48" y1="816" x2="{WIDTH - 48}" y2="816" '
            f'stroke="{RULE}" stroke-width="1.0"/>',
            f'<text x="48" y="837" font-family="{FONT}" font-size="10.5" fill="{NAVY}">'
            f"{escape(self.limit)}</text>",
            f'<text x="48" y="857" font-family="{MONO}" font-size="9.5" fill="{MUTED}">'
            "Source: runtime_sites / runtime_capital_plan 2026-09-11  ·  "
            "Generated by enterprise/runtime/render_v2.py</text>",
            f'<text x="{WIDTH - 48}" y="857" font-family="{MONO}" font-size="9.5" fill="{MUTED}" '
            'text-anchor="end">CLASSIFICATION: SYNTHETIC_CONCEPT_NOT_AS_BUILT</text>',
            "</svg>",
        ]
        return "\n".join(header + self.body + footer) + "\n"


def _write_plate_exports(svg_text: str, output: Path, name: str) -> list[Path]:
    svg_path = output / f"{name}.svg"
    pdf_path = output / f"{name}.pdf"
    png_path = output / f"{name}.png"
    svg_bytes = svg_text.encode("utf-8")
    svg_path.write_bytes(svg_bytes)

    svg_doc = pymupdf.open(stream=svg_bytes, filetype="svg")
    pdf_raw = svg_doc.convert_to_pdf()
    svg_doc.close()

    pdf_doc = pymupdf.open(stream=pdf_raw, filetype="pdf")
    pdf_doc.set_metadata(
        {
            "title": name,
            "author": "Sable Harbor Runtime Engineering",
            "subject": "SYNTHETIC_CONCEPT_NOT_AS_BUILT",
            "creator": "enterprise/runtime/render_v2.py",
            "producer": "PyMuPDF",
            "creationDate": "D:20260911000000Z",
            "modDate": "D:20260911000000Z",
        }
    )
    pdf_doc.del_xml_metadata()
    pdf_bytes = pdf_doc.tobytes(garbage=4, deflate=True)
    pdf_path.write_bytes(pdf_bytes)

    pix = pdf_doc[0].get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4), alpha=False)
    png_path.write_bytes(pix.tobytes("png"))
    pdf_doc.close()
    return [svg_path, pdf_path, png_path]


def _draw_topology(svg: PlateSVG, result: dict) -> None:
    sizes = {
        r["site"]: r for r in result["capacity"] if r["scenario"] == "base" and r["year"] == 2027
    }
    svg.card(
        76,
        175,
        460,
        215,
        "Switch Tahoe Reno",
        [
            "Role: Selected transitional primary colocation",
            "Procurement: Brand selected; no executed contract or reservation",
            f"2027 base design peak: {sizes['RENO']['peak_kw']} kW "
            f"({sizes['RENO']['racks']} cabinets)",
            "Installed / operating capacity: 0 kW (pending contract)",
        ],
        badge="TRANSITIONAL PRIMARY",
        accent=TEAL,
        badge_bg=TEAL_FILL,
        badge_fg=TEAL,
    )
    svg.card(
        864,
        175,
        460,
        215,
        "IDACORE Boise",
        [
            "Role: Selected independent recovery colocation",
            "Requirement: Independent bootstrap and verified isolation",
            f"2027 base design peak: {sizes['BOISE']['peak_kw']} kW "
            f"({sizes['BOISE']['racks']} cabinets)",
            "Independence status: Required; unverified prior to contract",
        ],
        badge="INDEPENDENT RECOVERY",
        accent=NAVY_SOFT,
        badge_bg=SLATE_FILL,
        badge_fg=NAVY_SOFT,
    )
    svg.card(
        76,
        525,
        460,
        215,
        "Northern Nevada Owned Parcel",
        [
            "Status: 7.5-acre planning parcel acquired 2026-09-04 ($3.0M)",
            "Construction truth: 0% vertical build; preconstruction only",
            "Planned shell: 12,000 sf / 250 kW initial critical plant",
            "Commissioned IT capacity: 0 kW",
        ],
        badge="PRECONSTRUCTION LAND",
        accent=GOLD,
        badge_bg=GOLD_FILL,
        badge_fg="#8a6121",
    )
    svg.card(
        864,
        525,
        460,
        215,
        "Immutable & Offline Copies",
        [
            "Custody: Separate administration, keys, and identity plane",
            "Media boundary: Offline recovery runbooks and tombstones",
            "Provider state: No accepted external copy provider or vault",
            "Verification: Restore drills remain unexecuted",
        ],
        badge="SEPARATED CUSTODY",
        accent=CRIMSON,
        badge_bg=CRIMSON_FILL,
        badge_fg=CRIMSON,
    )

    # Orthogonal connectors with clean centered pill labels
    svg.line(
        538,
        282,
        862,
        282,
        stroke=GOLD,
        sw=2.4,
        dash="8,5",
        marker_start="arr-gold",
        marker_end="arr-gold",
    )
    svg.pill(700, 282, "Planned replication")

    svg.line(
        306,
        392,
        306,
        523,
        stroke=TEAL,
        sw=2.4,
        dash="8,5",
        marker_start="arr-teal",
        marker_end="arr-teal",
    )
    svg.pill(306, 458, "Conditional future migration", stroke=TEAL)

    svg.polyline(
        [(536, 345), (700, 345), (700, 632), (862, 632)],
        stroke=GOLD,
        sw=2.2,
        dash="6,5",
        marker_end="arr-gold",
    )
    svg.pill(700, 488, "Protected copy export")

    svg.line(
        1094,
        392,
        1094,
        523,
        stroke=CRIMSON,
        sw=2.0,
        dash="5,5",
        marker_start="arr-navy",
        marker_end="arr-navy",
    )
    svg.pill(1094, 458, "Independent restore media", stroke=CRIMSON)


def _draw_site_plate(svg: PlateSVG, data: dict, current: bool) -> None:
    parcel_acres = next(s for s in data["sites"]["sites"] if s["id"] == "RUNTIME-NN-OWNED-DC")[
        "parcel_acres_planning"
    ]
    side_m = (parcel_acres * 4046.8564224) ** 0.5  # ~174.22 m

    # Left calibrated map frame: 0..200 m -> 560x560 px
    ox, oy, span = 122.0, 178.0, 560.0
    scale = span / 200.0

    def mx(val_m: float) -> float:
        return ox + val_m * scale

    def my(val_m: float) -> float:
        return oy + span - val_m * scale

    svg.rect(ox, oy, span, span, fill=WHITE, stroke=NAVY, sw=1.4, rx=0)
    for m in range(0, 201, 25):
        px = mx(m)
        py = my(m)
        if 0 < m < 200:
            svg.line(px, oy, px, oy + span, stroke=GRID, sw=0.9)
            svg.line(ox, py, ox + span, py, stroke=GRID, sw=0.9)
        if m % 50 == 0:
            svg.line(px, oy + span, px, oy + span + 6, stroke=NAVY, sw=1.1)
            svg.text(
                px, oy + span + 21, f"{m}", size=10.5, fill=MUTED, anchor="middle", family=MONO
            )
            svg.line(ox - 6, py, ox, py, stroke=NAVY, sw=1.1)
            svg.text(ox - 11, py + 4, f"{m}", size=10.5, fill=MUTED, anchor="end", family=MONO)

    svg.text(
        ox + span / 2,
        oy + span + 42,
        "Concept metres (East-West)",
        size=11.5,
        fill=NAVY,
        anchor="middle",
    )
    svg.text(
        ox - 54,
        oy + span / 2,
        "Concept metres (North-South)",
        size=11.5,
        fill=NAVY,
        anchor="middle",
        rotate=-90,
    )

    # 7.5-acre parcel envelope inset at (12, 12) -> side_m
    px0, py0 = mx(12), my(12 + side_m)
    pw = side_m * scale
    if current:
        svg.rect(px0, py0, pw, pw, fill="#eef5f4", stroke="none", sw=0, rx=0)
        step = 24.0
        for d in range(int(step), int(pw * 2), int(step)):
            x1 = px0 + max(0.0, d - pw)
            y1 = py0 + min(pw, float(d))
            x2 = px0 + min(pw, float(d))
            y2 = py0 + max(0.0, d - pw)
            svg.line(x1, y1, x2, y2, stroke="#c7dfdd", sw=1.0)
        for p1, p2 in [
            ((px0, py0), (px0 + pw, py0)),
            ((px0 + pw, py0), (px0 + pw, py0 + pw)),
            ((px0 + pw, py0 + pw), (px0, py0 + pw)),
            ((px0, py0 + pw), (px0, py0)),
        ]:
            svg.line(p1[0], p1[1], p2[0], p2[1], stroke=TEAL, sw=2.2, dash="9,5")
        svg.rect(px0 + 52, py0 + 145, pw - 104, 195, fill=WHITE, stroke=RULE, sw=1.3, rx=4)
        svg.lines(
            px0 + pw / 2,
            py0 + 242,
            [
                ("ACQUIRED / PRECONSTRUCTION", 16, NAVY, "bold"),
                ("7.5-acre synthetic planning envelope (174.2 m × 174.2 m)", 12, MUTED, "normal"),
                ("Planning anchor: 39.5450° N, 119.4550° W", 12, TEAL, "bold"),
                (
                    "0% vertical construction  ·  No shell or commissioned plant",
                    12,
                    CRIMSON,
                    "bold",
                ),
            ],
            gap=11,
        )
    else:
        svg.rect(px0, py0, pw, pw, fill=PAPER, stroke="none", sw=0, rx=0)
        for p1, p2 in [
            ((px0, py0), (px0 + pw, py0)),
            ((px0 + pw, py0), (px0 + pw, py0 + pw)),
            ((px0 + pw, py0 + pw), (px0, py0 + pw)),
            ((px0, py0 + pw), (px0, py0)),
        ]:
            svg.line(p1[0], p1[1], p2[0], p2[1], stroke=TEAL, sw=2.2, dash="9,5")

        def zone(
            x_m: float,
            y_m: float,
            w_m: float,
            h_m: float,
            title: str,
            sub: str,
            fill: str,
            stroke: str,
        ) -> None:
            zx, zy = mx(x_m), my(y_m + h_m)
            zw, zh = w_m * scale, h_m * scale
            svg.rect(zx, zy, zw, zh, fill=fill, stroke=stroke, sw=1.5, rx=3)
            svg.lines(
                zx + zw / 2,
                zy + zh / 2,
                [(title, 11.5, NAVY, "bold"), (sub, 10, MUTED, "normal")],
                gap=4,
            )

        zone(
            64,
            138,
            92,
            34,
            "Drainage & Setback Reserve",
            "Stormwater / perimeter buffer",
            "#eef4f0",
            TEAL,
        )
        zone(22, 124, 36, 46, "Power /", "Generator yard", GOLD_FILL, GOLD)
        zone(
            64,
            68,
            66,
            62,
            "12,000 sf Proposed Building",
            "One-level concept shell",
            SLATE_FILL,
            NAVY,
        )
        zone(136, 86, 40, 44, "Cooling /", "Heat rejection", TEAL_FILL, TEAL)
        zone(22, 54, 36, 62, "Future", "Expansion pad", WHITE, MUTED)
        zone(
            64,
            22,
            112,
            34,
            "Receiving / Fire Access / Service Apron",
            "Controlled gate & vehicle circulation",
            GOLD_FILL,
            GOLD,
        )

        # Clean orthogonal fiber routes along setback corridors (zero box/axis crossing)
        svg.polyline(
            [(ox + 4, my(178)), (mx(61), my(178)), (mx(61), my(114)), (mx(64), my(114))],
            stroke=TEAL,
            sw=2.2,
            dash="6,4",
            marker_end="arr-teal",
        )
        svg.rect(ox + 10, oy + 8, 174, 24, fill=TEAL_FILL, stroke=TEAL, sw=1.1, rx=3)
        svg.text(
            ox + 97,
            oy + 23.5,
            "FIBER ENTRY A (NW)",
            size=10,
            fill=TEAL,
            weight="bold",
            anchor="middle",
            family=MONO,
        )

        svg.polyline(
            [(mx(182), oy + span - 34), (mx(182), my(74)), (mx(130), my(74))],
            stroke=TEAL,
            sw=2.2,
            dash="6,4",
            marker_end="arr-teal",
        )
        svg.rect(
            ox + span - 186, oy + span - 32, 176, 24, fill=TEAL_FILL, stroke=TEAL, sw=1.1, rx=3
        )
        svg.text(
            ox + span - 98,
            oy + span - 16.5,
            "FIBER ENTRY B (SE)",
            size=10,
            fill=TEAL,
            weight="bold",
            anchor="middle",
            family=MONO,
        )

    svg.north_arrow(ox + span - 26, oy + 32)

    # Right-hand structured basis sidebar
    sx, sy, sw_panel = 730.0, 178.0, 606.0
    if current:
        svg.card(
            sx,
            sy,
            sw_panel,
            255,
            "September 2026 Parcel Truth",
            [
                "Parcel size: 7.5-acre synthetic envelope (~174.2 m square)",
                "Acquisition date: 2026-09-04 ($3.0M land consideration)",
                "Real APN / parcel claim: None (planning anchor only)",
                "Vertical build: 0% started; no civil or utility work executed",
                "Commissioned critical power: 0 kW",
            ],
            badge="CURRENT CONDITION",
            accent=TEAL,
        )
        svg.card(
            sx,
            sy + 280,
            sw_panel,
            220,
            "Evidence & Boundary Rules",
            [
                "Do not promote forecasted construction dates to actual completion.",
                "Exact 7.5-acre polygon lives in geospatial/runtime_parcel.geojson.",
                "Phase I authorization ($15.5M) excludes production IT hardware.",
                "Utility will-serve and fiber path independence remain unverified.",
            ],
            badge="GOVERNANCE BOUNDARY",
            accent=GOLD,
            badge_bg=GOLD_FILL,
            badge_fg="#8a6121",
        )
    else:
        svg.card(
            sx,
            sy,
            sw_panel,
            290,
            "Site Land-Use Relationships",
            [
                "1. 12,000 sf single-level proposed building centered on parcel.",
                "2. Power / generator yard isolated northwest of shell.",
                "3. Cooling / heat-rejection yard adjacent to AI & CDU wing.",
                "4. Receiving, fire lane & controlled gate along south apron.",
                "5. Physically separated Fiber Entry A (NW) and B (SE).",
                "6. Dedicated west pad reserved for future 500 kW expansion.",
            ],
            badge="CONCEPT LAND USE",
            accent=TEAL,
        )
        svg.card(
            sx,
            sy + 312,
            sw_panel,
            248,
            "Engineering & Companion Views",
            [
                "Parcel envelope: 7.5 acres (~174.2 m × 174.2 m concept square).",
                "Utility target: 1 MW practical / 2 MW optional (will-serve open).",
                "Initial critical plant: 250 kW usable IT; 0 kW commissioned.",
                "Architectural companion: 03-site-concept-illustrated.png",
                "Status: Relationship diagram, not civil or cadastral design.",
            ],
            badge="DESIGN BASIS",
            accent=NAVY_SOFT,
            badge_bg=SLATE_FILL,
            badge_fg=NAVY_SOFT,
        )


def _draw_floor_plan(svg: PlateSVG, a: dict) -> None:
    rooms = a["rooms"]
    if sum(r["area_sf"] for r in rooms) != 12000:
        raise ValueError("Floor program must reconcile to 12,000 sf")

    # Scale: 120 x 100 ft -> 696 x 580 px (5.8 px/ft)
    ox, oy, sc = 104.0, 174.0, 5.8
    bw, bh = 120 * sc, 100 * sc

    def fx(ft: float) -> float:
        return ox + ft * sc

    def fy(ft: float) -> float:
        return oy + bh - ft * sc

    # Outer shell filled with warm circulation tint
    svg.rect(ox, oy, bw, bh, fill=GOLD_FILL, stroke=NAVY, sw=2.2, rx=0)

    # Axis ticks
    for ft in range(0, 121, 20):
        px = fx(ft)
        svg.line(px, oy + bh, px, oy + bh + 6, stroke=NAVY, sw=1.1)
        svg.text(px, oy + bh + 20, f"{ft} ft", size=10, fill=MUTED, anchor="middle", family=MONO)
    for ft in range(0, 101, 20):
        py = fy(ft)
        svg.line(ox - 6, py, ox, py, stroke=NAVY, sw=1.1)
        svg.text(ox - 10, py + 3.5, f"{ft}", size=10, fill=MUTED, anchor="end", family=MONO)
    svg.text(ox - 42, oy + bh / 2, "Concept feet", size=11, fill=NAVY, anchor="middle", rotate=-90)

    zone_style = {
        "Conventional hall": (SLATE_FILL, NAVY),
        "AI hall": (SLATE_FILL, NAVY),
        "Electrical / UPS": (TEAL_FILL, TEAL),
        "Mechanical / CDU": (TEAL_FILL, TEAL),
        "Key room": (CRIMSON_FILL, CRIMSON),
        "Network A": ("#edf5f0", TEAL),
        "Network B": ("#edf5f0", TEAL),
    }

    placed = floor_rooms(a)
    for room in placed:
        rx, ry, rw, rh = room["x"], room["y"], room["width"], room["height"]
        name = room["name"]
        fill, stroke = zone_style.get(name, (WHITE, TEAL))
        x_px, y_px = fx(rx), fy(ry + rh)
        w_px, h_px = rw * sc, rh * sc
        svg.rect(x_px, y_px, w_px, h_px, fill=fill, stroke=stroke, sw=1.4, rx=0)

        # Label fitting cleanly inside even narrow rooms (Key room / Network A/B)
        label_lines = name.split(" / ")
        fsize = 9.5 if rw < 20 else 11.5
        items = [(part, fsize, NAVY, "bold") for part in label_lines]
        items.append((f"{room['area_sf']:,} sf", fsize - 1.0, MUTED, "normal"))
        svg.lines(x_px + w_px / 2, y_px + h_px / 2, items, gap=2.5)

        # Door markers
        def door_h(cx_ft: float, y_ft: float, col: str = GOLD) -> None:
            svg.line(fx(cx_ft - 2.0), fy(y_ft), fx(cx_ft + 2.0), fy(y_ft), stroke=col, sw=4.5)

        def door_v(x_ft: float, cy_ft: float, col: str = GOLD) -> None:
            svg.line(fx(x_ft), fy(cy_ft - 2.0), fx(x_ft), fy(cy_ft + 2.0), stroke=col, sw=4.5)

        if name in {"Lobby / mantrap", "Receiving / quarantine"}:
            door_h(rx + rw / 2, ry)
            door_v(rx + rw if rx < 60 else rx, ry + rh / 2)
        elif name in {"Network A", "Network B", "Spares / media"}:
            door_v(rx if name == "Network A" else rx + rw, ry + rh / 2)
        else:
            door_v(rx + rw if rx < 60 else rx, ry + rh / 2, CRIMSON if name == "Key room" else GOLD)
        if name in {"Conventional hall", "AI hall", "Electrical / UPS", "Mechanical / CDU"}:
            door_v(rx if rx < 60 else rx + rw, ry + rh / 2)

    # Vertical circulation labels
    svg.text(
        fx(2.5),
        oy + bh / 2,
        "Service / emergency egress (5 ft)",
        size=9.2,
        fill="#7b5a1e",
        weight="bold",
        anchor="middle",
        rotate=-90,
    )
    svg.text(
        fx(117.5),
        oy + bh / 2,
        "Service / emergency egress (5 ft)",
        size=9.2,
        fill="#7b5a1e",
        weight="bold",
        anchor="middle",
        rotate=-90,
    )
    svg.text(
        fx(60.25),
        oy + bh / 2,
        "Controlled central access spine (6.5 ft)",
        size=9.5,
        fill="#7b5a1e",
        weight="bold",
        anchor="middle",
        rotate=-90,
    )

    # Right-side Room Schedule & Legend
    sx, sy, sw_panel = 832.0, 174.0, 514.0
    svg.rect(sx, sy, sw_panel, 444, fill=WHITE, stroke=RULE, sw=1.3, rx=4)
    svg.rect(sx, sy, sw_panel, 34, fill=NAVY, stroke="none", sw=0, rx=3)
    svg.text(
        sx + 16,
        sy + 21.5,
        "PROGRAM SCHEDULE (120 × 100 FT)",
        size=11,
        fill=WHITE,
        weight="bold",
        family=MONO,
    )
    svg.text(
        sx + sw_panel - 16,
        sy + 21.5,
        "AREA",
        size=11,
        fill="#c4d3de",
        weight="bold",
        anchor="end",
        family=MONO,
    )

    row_y = sy + 56
    for idx, r in enumerate(rooms):
        if idx % 2 == 1:
            svg.rect(sx + 4, row_y - 16, sw_panel - 8, 28, fill=PAPER, stroke="none", sw=0, rx=0)
        svg.text(sx + 16, row_y, r["name"], size=11.5, fill=NAVY)
        svg.text(
            sx + sw_panel - 16,
            row_y,
            f"{r['area_sf']:,} sf",
            size=11.5,
            fill=MUTED,
            anchor="end",
            family=MONO,
        )
        row_y += 29
    svg.line(sx + 12, row_y - 14, sx + sw_panel - 12, row_y - 14, stroke=NAVY, sw=1.2)
    svg.text(sx + 16, row_y + 4, "Total Single-Level Program", size=12, fill=NAVY, weight="bold")
    svg.text(
        sx + sw_panel - 16,
        row_y + 4,
        "12,000 sf",
        size=12,
        fill=TEAL,
        weight="bold",
        anchor="end",
        family=MONO,
    )

    # Legend box below schedule
    ly = sy + 462
    svg.rect(sx, ly, sw_panel, 118, fill=WHITE, stroke=RULE, sw=1.3, rx=4)
    svg.text(
        sx + 16, ly + 24, "ZONE & ACCESS LEGEND", size=10.5, fill=TEAL, weight="bold", family=MONO
    )
    items = [
        (SLATE_FILL, NAVY, "Compute halls (A / AI)"),
        (TEAL_FILL, TEAL, "Critical power / CDU"),
        (CRIMSON_FILL, CRIMSON, "HSM / key room"),
        (GOLD_FILL, GOLD, "Egress & spine (1,650 sf)"),
    ]
    for i, (f, st, lbl) in enumerate(items):
        cx = sx + 16 + (i % 2) * 252
        cy = ly + 42 + (i // 2) * 26
        svg.rect(cx, cy - 10, 14, 14, fill=f, stroke=st, sw=1.3, rx=2)
        svg.text(cx + 22, cy + 1, lbl, size=11, fill=NAVY)
    svg.line(sx + 16, ly + 98, sx + 42, ly + 98, stroke=GOLD, sw=4.5)
    svg.text(sx + 50, ly + 102, "Proposed door", size=11, fill=MUTED)
    svg.line(sx + 268, ly + 98, sx + 294, ly + 98, stroke=CRIMSON, sw=4.5)
    svg.text(sx + 302, ly + 102, "Separate key-room access", size=11, fill=MUTED)


def _draw_two_row_cards(
    svg: PlateSVG,
    top_band: str,
    bottom_band: str,
    cards: list[tuple[str, str, list[str], str]],
    *,
    connect_top: bool = True,
    connect_bottom: bool = False,
) -> None:
    svg.text(64, 166, top_band, size=11, fill=TEAL, weight="bold", family=MONO, letter_spacing=0.9)
    svg.line(64, 174, WIDTH - 64, 174, stroke=RULE, sw=1.0)

    svg.text(
        64,
        488,
        bottom_band,
        size=11,
        fill=NAVY_SOFT,
        weight="bold",
        family=MONO,
        letter_spacing=0.9,
    )
    svg.line(64, 496, WIDTH - 64, 496, stroke=RULE, sw=1.0)

    cw, ch, gap = 392.0, 232.0, 48.0
    for idx, (badge, heading, rows, accent) in enumerate(cards):
        col = idx % 3
        row = idx // 3
        x = 64.0 + col * (cw + gap)
        y = 194.0 if row == 0 else 516.0
        bg = (
            TEAL_FILL
            if accent == TEAL
            else GOLD_FILL
            if accent == GOLD
            else CRIMSON_FILL
            if accent == CRIMSON
            else SLATE_FILL
        )
        svg.card(
            x, y, cw, ch, heading, rows, badge=badge, accent=accent, badge_bg=bg, badge_fg=accent
        )
        if col < 2 and ((row == 0 and connect_top) or (row == 1 and connect_bottom)):
            svg.line(
                x + cw + 4,
                y + ch / 2,
                x + cw + gap - 6,
                y + ch / 2,
                stroke=GOLD,
                sw=2.4,
                marker_end="arr-gold",
            )


def _draw_electrical(svg: PlateSVG, a: dict, result: dict) -> None:
    e = a["technical_design"]["electrical"]
    stage = e["initial"]
    calc = result["technical_design"]["engineering"][0]

    # Top row: Gensets (left), Shared Utility (center), Peak Input (right)
    svg.card(
        64,
        156,
        356,
        132,
        f"{stage['generator_count']} × {e['generator_unit_kw']} kW Generators",
        [
            f"N+1 surviving generation: {calc['generation_n1_kw']} kW",
            f"Breaker rating: {e['generator_breaker_a']} A ({calc['generator_current_a']} A calc)",
            "Emergency backup distribution only",
        ],
        badge="EMERGENCY GEN",
        accent=GOLD,
        badge_bg=GOLD_FILL,
        badge_fg="#8a6121",
        heading_size=14,
        body_size=11.5,
    )
    svg.card(
        472,
        156,
        396,
        132,
        f"Shared Utility Service: {e['service_kw']} kW",
        [
            f"{e['voltage_ll']} V 3-phase / {e['service_breaker_a']} A concept switchgear",
            f"Design service current: {calc['service_current_a']} A",
            "Single upstream utility boundary (no dual-utility claim)",
        ],
        badge="UTILITY NORMAL",
        accent=NAVY,
        badge_bg=SLATE_FILL,
        badge_fg=NAVY,
        heading_size=14,
        body_size=11.5,
    )
    svg.card(
        920,
        156,
        416,
        132,
        f"Peak Facility Input: {calc['peak_facility_input_kw']} kW",
        [
            f"IT + UPS heat: {calc['heat_rejection_kw']} kW  ·  "
            f"Cooling: {calc['cooling_input_kw']} kW",
            f"Battery recharge: {stage['recharge_kw']} kW  ·  "
            f"Other peak: {stage['other_peak_kw']} kW",
            f"Headroom vs {e['service_kw']} kW service: "
            f"{e['service_kw'] - calc['peak_facility_input_kw']:.1f} kW",
        ],
        badge="FACILITY DEMAND",
        accent=TEAL,
        badge_bg=TEAL_FILL,
        badge_fg=TEAL,
        heading_size=14,
        body_size=11.5,
    )

    # Clean Manhattan horizontal buses between Row 1 and Row 2 (zero crossing diagonals!)
    # Utility solid gold bus at y=318
    svg.polyline(
        [(670, 288), (670, 318), (340, 318), (340, 356)], stroke=GOLD, sw=2.4, marker_end="arr-gold"
    )
    svg.polyline([(670, 318), (850, 318), (850, 356)], stroke=GOLD, sw=2.4, marker_end="arr-gold")

    # Emergency genset dashed gold bus at y=336
    svg.polyline(
        [(242, 288), (242, 336), (290, 336), (290, 356)],
        stroke=GOLD,
        sw=2.0,
        dash="6,4",
        marker_end="arr-gold",
    )
    svg.polyline(
        [(290, 336), (800, 336), (800, 356)], stroke=GOLD, sw=2.0, dash="6,4", marker_end="arr-gold"
    )

    # Row 2 & Row 3: Path A & Path B
    for bx, label in [(140.0, "A"), (650.0, "B")]:
        svg.card(
            bx,
            358,
            360,
            122,
            f"ATS / UPS Path {label}",
            [
                f"{stage['ups_modules_per_path']} × {e['ups_module_kw']} kW modules "
                f"({calc['ups_surviving_path_kw']} kW surviving)",
                f"Feeder: {stage['ups_feeder_a']} A ({calc['ups_path_current_a']} A calc)",
            ],
            badge=f"PATH {label} CRITICAL",
            accent=TEAL,
            badge_bg=TEAL_FILL,
            badge_fg=TEAL,
            heading_size=14,
            body_size=11.5,
        )
        svg.line(bx + 180, 480, bx + 180, 520, stroke=TEAL, sw=2.4, marker_end="arr-teal")
        svg.card(
            bx,
            522,
            360,
            118,
            f"Customer Rack PDU {label}",
            [
                f"{e['rack_voltage_ll']} V / {e['rack_feed_a']} A "
                f"({calc['rack_single_feed_kw']} kW single feed)",
                "Each feed carries full rack load under A/B failover",
            ],
            badge=f"FEED {label}",
            accent=NAVY_SOFT,
            badge_bg=SLATE_FILL,
            badge_fg=NAVY_SOFT,
            heading_size=14,
            body_size=11.5,
        )

    # Orthogonal feeders into bottom IT load block
    svg.polyline(
        [(320, 640), (320, 666), (480, 666), (480, 686)], stroke=TEAL, sw=2.4, marker_end="arr-teal"
    )
    svg.polyline(
        [(830, 640), (830, 666), (670, 666), (670, 686)], stroke=TEAL, sw=2.4, marker_end="arr-teal"
    )

    svg.card(
        335,
        688,
        480,
        106,
        f"{stage['usable_it_kw']} kW Usable IT Module (Initial Stage)",
        [
            "A/B redundancy protects continuity; it does not double usable IT load.",
            "Commissioned critical capacity: 0 kW (concept ratings only).",
        ],
        accent=NAVY,
        heading_size=14,
        body_size=11.5,
    )

    # Clean right-hand legend box
    lx, ly, lw = 1054.0, 358.0, 282.0
    svg.rect(lx, ly, lw, 282, fill=WHITE, stroke=RULE, sw=1.3, rx=4)
    svg.text(
        lx + 16, ly + 26, "SINGLE-LINE LEGEND", size=10.5, fill=NAVY, weight="bold", family=MONO
    )
    svg.line(lx + 16, ly + 52, lx + 64, ly + 52, stroke=GOLD, sw=2.6, marker_end="arr-gold")
    svg.text(lx + 74, ly + 56, "Utility normal bus", size=11.5, fill=NAVY)
    svg.line(
        lx + 16, ly + 84, lx + 64, ly + 84, stroke=GOLD, sw=2.2, dash="6,4", marker_end="arr-gold"
    )
    svg.text(lx + 74, ly + 88, "Emergency genset bus", size=11.5, fill=NAVY)
    svg.line(lx + 16, ly + 116, lx + 64, ly + 116, stroke=TEAL, sw=2.6, marker_end="arr-teal")
    svg.text(lx + 74, ly + 120, "Protected A/B load", size=11.5, fill=NAVY)
    svg.line(lx + 16, ly + 144, lx + lw - 16, ly + 144, stroke=RULE, sw=1.0)
    svg.text(lx + 16, ly + 168, "KEY CHECKS", size=10.5, fill=TEAL, weight="bold", family=MONO)
    for i, note in enumerate(
        [
            "• 2N UPS paths (350 kW each)",
            "• N+1 gensets (600 kW > 397 kW)",
            "• 80% continuous breaker rule",
            "• Shared upstream utility risk",
        ]
    ):
        svg.text(lx + 16, ly + 194 + i * 21, note, size=11, fill=MUTED)


def _draw_cooling(svg: PlateSVG, a: dict, result: dict) -> None:
    e = a["technical_design"]["electrical"]
    stage = e["initial"]
    exp = e["expanded"]
    calc = result["technical_design"]["engineering"][0]
    calc_exp = result["technical_design"]["engineering"][1]

    svg.text(
        64,
        166,
        "ACTIVE AIR-COOLED BASELINE LOOP (INITIAL 250 kW IT STAGE)",
        size=11,
        fill=TEAL,
        weight="bold",
        family=MONO,
    )
    svg.line(64, 174, WIDTH - 64, 174, stroke=RULE, sw=1.0)

    cw, ch = 372.0, 212.0
    xs = [64.0, 514.0, 964.0]
    svg.card(
        xs[0],
        196,
        cw,
        ch,
        "Heat Rejection Yard",
        [
            f"{stage['cooling_modules']} × {e['cooling_module_thermal_kw']} kW "
            "thermal rejection modules",
            f"N+1 surviving thermal capacity: {calc['cooling_n1_thermal_kw']} kW",
            "Redundant heat rejection outside building envelope",
        ],
        badge="OUTDOOR REJECTION",
        accent=TEAL,
    )
    svg.card(
        xs[1],
        196,
        cw,
        ch,
        "Dual Pumping & Isolation",
        [
            "Dedicated supply and return distribution headers",
            "Automatic isolation valves and bypass loop",
            "Leak, flow-rate, and temperature alarm telemetry",
        ],
        badge="HYDRONIC LOOP",
        accent=NAVY_SOFT,
        badge_bg=SLATE_FILL,
        badge_fg=NAVY_SOFT,
    )
    svg.card(
        xs[2],
        196,
        cw,
        ch,
        "Contained Air Rows",
        [
            f"IT + UPS heat load: {calc['heat_rejection_kw']} kW thermal",
            "18–24 °C server inlet design target band",
            "Hot/cold aisle containment separates supply & return",
        ],
        badge="DATA HALL",
        accent=GOLD,
        badge_bg=GOLD_FILL,
        badge_fg="#8a6121",
    )

    for left_x in (xs[0] + cw, xs[1] + cw):
        svg.line(left_x + 6, 272, left_x + 70, 272, stroke=TEAL, sw=2.5, marker_end="arr-teal")
        svg.text(left_x + 39, 263, "Supply", size=9.5, fill=TEAL, weight="bold", anchor="middle")
        svg.line(left_x + 70, 326, left_x + 6, 326, stroke=GOLD, sw=2.5, marker_end="arr-gold")
        svg.text(
            left_x + 39, 344, "Return", size=9.5, fill="#8a6121", weight="bold", anchor="middle"
        )

    svg.text(
        64,
        466,
        "ELECTRICAL DEMAND, LIQUID PATH & EXPANSION CAPACITY",
        size=11,
        fill=NAVY_SOFT,
        weight="bold",
        family=MONO,
    )
    svg.line(64, 474, WIDTH - 64, 474, stroke=RULE, sw=1.0)

    svg.card(
        xs[0],
        496,
        cw,
        228,
        "Peak Cooling Electrical Input",
        [
            f"Initial peak cooling draw: {calc['cooling_input_kw']} kW",
            f"Assumed design COP: {e['cooling_design_cop']}",
            "Peak design COP is distinct from annualized PUE.",
            "Included inside 396.67 kW peak facility input.",
        ],
        badge="ELECTRICAL BOUNDARY",
        accent=NAVY,
        badge_bg=SLATE_FILL,
        badge_fg=NAVY,
    )
    svg.card(
        xs[1],
        496,
        cw,
        228,
        "Future Liquid Row (CDU Only)",
        [
            "Isolated CDU secondary loop for AI high-density row",
            "No direct connection to primary facility chilled loop",
            "Requires vendor coolant chemistry & leak qualification",
            "Not required for initial 250 kW air baseline.",
        ],
        badge="LIQUID READY",
        accent=TEAL,
    )
    svg.card(
        xs[2],
        496,
        cw,
        228,
        f"Expanded {exp['usable_it_kw']} kW Stage",
        [
            f"{exp['cooling_modules']} × {e['cooling_module_thermal_kw']} kW thermal modules",
            f"N+1 thermal capacity: {calc_exp['cooling_n1_thermal_kw']} kW",
            f"Expanded heat load: {calc_exp['heat_rejection_kw']} kW thermal",
            "Gated on demand, funding, and utility approval.",
        ],
        badge="PHASE II EXPANSION",
        accent=GOLD,
        badge_bg=GOLD_FILL,
        badge_fg="#8a6121",
    )


def _draw_enclosure(svg: PlateSVG, a: dict, size: dict, site_label: str) -> None:
    e = a["technical_design"]["enclosure"]
    per_row = min(size["racks"], e["maximum_racks_per_row"])
    rows = math.ceil(size["racks"] / per_row)
    aisle = e["aisle_m"]
    depth = e["cabinet_depth_m"]
    pitch = e["cabinet_pitch_m"]
    width_m = per_row * pitch + 2 * aisle
    height_m = rows * depth + (rows + 1) * aisle

    # Fit inside left frame (760 x 560 px)
    frame_x, frame_y, frame_w, frame_h = 96.0, 178.0, 740.0, 548.0
    sc = min((frame_w - 60) / width_m, (frame_h - 60) / height_m)
    ew, eh = width_m * sc, height_m * sc
    ox = frame_x + (frame_w - ew) / 2
    oy = frame_y + (frame_h - eh) / 2

    svg.rect(ox, oy, ew, eh, fill=GOLD_FILL, stroke=TEAL, sw=2.2, rx=3)
    svg.rect(ox - 8, oy - 8, ew + 16, eh + 16, fill="none", stroke=NAVY, sw=1.0, rx=4, dash="6,4")

    for n, rack in enumerate(size["rack_placements"]):
        rx_m = aisle + (n % per_row) * pitch
        ry_m = aisle + (n // per_row) * (depth + aisle)
        px = ox + rx_m * sc
        py = oy + eh - (ry_m + depth) * sc
        rw = e["cabinet_width_m"] * sc
        rh = depth * sc
        svg.rect(px, py, rw, rh, fill=SLATE_FILL, stroke=NAVY, sw=1.4, rx=2)
        svg.rect(px, py, rw, 5, fill=TEAL, stroke="none", sw=0, rx=0)
        fsize = 10.5 if rw >= 66 else 9.0
        svg.lines(
            px + rw / 2,
            py + rh / 2 + 2,
            [
                (f"R{n + 1}", fsize + 0.8, NAVY, "bold"),
                (f"{rack['u']}U", fsize - 0.5, MUTED, "normal"),
                (f"{rack['peak_kw']:.1f}kW", fsize - 0.5, TEAL, "bold"),
            ],
            gap=3,
        )

    # Dimension callouts
    svg.line(
        ox,
        oy + eh + 24,
        ox + ew,
        oy + eh + 24,
        stroke=NAVY,
        sw=1.2,
        marker_start="arr-navy",
        marker_end="arr-navy",
    )
    svg.text(
        ox + ew / 2,
        oy + eh + 42,
        f"Cage width: {width_m:.1f} m  ({per_row} cabinets/row)",
        size=11,
        fill=NAVY,
        anchor="middle",
        family=MONO,
    )
    svg.line(
        ox - 24,
        oy,
        ox - 24,
        oy + eh,
        stroke=NAVY,
        sw=1.2,
        marker_start="arr-navy",
        marker_end="arr-navy",
    )
    svg.text(
        ox - 38,
        oy + eh / 2,
        f"{height_m:.1f} m ({rows} rows)",
        size=11,
        fill=NAVY,
        anchor="middle",
        rotate=-90,
        family=MONO,
    )

    # Clear aisle badge inside top aisle
    svg.pill(
        ox + ew / 2,
        oy + (aisle * sc) / 2,
        f"{aisle:.1f} m clear aisle · locked perimeter",
        fill=WHITE,
        stroke=TEAL,
        size=9.8,
    )

    # Right summary cards
    sx, sw_panel = 884.0, 462.0
    svg.card(
        sx,
        178,
        sw_panel,
        260,
        f"{site_label} Cage Requirements",
        [
            f"Cabinets required (2027 base): {size['racks']} locked racks",
            f"Aggregate peak IT load: {size['peak_kw']} kW",
            f"Layout geometry: {rows} row(s), up to {per_row} cabinets/row",
            f"Footprint envelope: {width_m:.1f} m × {height_m:.1f} m ({width_m * height_m:.1f} m²)",
            f"Cabinet pitch: {pitch} m  ·  Depth: {depth} m  ·  Aisle: {aisle} m",
        ],
        badge="2027 BASE SIZING",
        accent=TEAL,
    )
    svg.card(
        sx,
        462,
        sw_panel,
        244,
        "Isolation & Power Controls",
        [
            "Dedicated controlled-access customer cage (no shared racks).",
            "A/B power feeds sized so either path carries full rack peak.",
            "Separated out-of-band (OOB) management and HSM custody.",
            "Status: Requirement only; no assigned provider floor space.",
        ],
        badge="CONTROLS & STATUS",
        accent=GOLD,
        badge_bg=GOLD_FILL,
        badge_fg="#8a6121",
    )


def _draw_rack_elevations(svg: PlateSVG, result: dict) -> None:
    size = next(
        x
        for x in result["capacity"]
        if x["year"] == 2027 and x["scenario"] == "base" and x["site"] == "RENO"
    )
    racks = size["rack_placements"]
    palette = {
        "GPU": ("#244d61", WHITE, "GPU compute"),
        "STORAGE": ("#2b7a78", WHITE, "Storage"),
        "CPU": ("#5c7c99", WHITE, "CPU / general"),
        "SWITCH": ("#426078", WHITE, "TOR switch"),
        "EDGE": ("#c49546", NAVY, "Edge / network"),
        "OOB": ("#7d8a96", WHITE, "OOB mgmt"),
        "HSM": ("#a8323e", WHITE, "HSM / key"),
    }

    # Top equipment legend strip
    lx = 92.0
    for fill, _, label in palette.values():
        svg.rect(lx, 146, 16, 14, fill=fill, stroke=NAVY, sw=0.8, rx=2)
        svg.text(lx + 22, 157, label, size=10.8, fill=NAVY)
        lx += 168.0

    # Grid geometry: 42U tall -> 546 px (13 px per U)
    ox, top_y, u_h = 92.0, 218.0, 13.0
    total_h = 42 * u_h
    slot_w = 113.0
    rack_w = 96.0

    # Horizontal U guide lines
    for u in range(0, 43, 6):
        y = top_y + total_h - u * u_h
        svg.line(
            ox - 6,
            y,
            ox + len(racks) * slot_w - (slot_w - rack_w),
            y,
            stroke=GRID if u else NAVY,
            sw=0.9,
        )
        svg.text(ox - 12, y + 4, f"{u}U", size=9.5, fill=MUTED, anchor="end", family=MONO)
    svg.text(
        44,
        top_y + total_h / 2,
        "Rack elevation (U)",
        size=11,
        fill=NAVY,
        anchor="middle",
        rotate=-90,
    )

    for idx, rack in enumerate(racks):
        rx = ox + idx * slot_w
        # Header label above cabinet
        svg.text(
            rx + rack_w / 2,
            top_y - 24,
            rack["id"],
            size=10.5,
            fill=NAVY,
            weight="bold",
            anchor="middle",
            family=MONO,
        )
        svg.text(
            rx + rack_w / 2,
            top_y - 9,
            f"{rack['peak_kw']:.1f} kW · {rack['u']}U",
            size=9.5,
            fill=TEAL,
            anchor="middle",
            family=MONO,
        )

        # Cabinet outer 42U chassis (36U usable highlight)
        svg.rect(rx, top_y, rack_w, total_h, fill=WHITE, stroke=RULE, sw=1.1, rx=2)
        svg.rect(rx, top_y + 6 * u_h, rack_w, 36 * u_h, fill=PAPER, stroke=NAVY, sw=1.3, rx=1)

        for item in rack["equipment"]:
            kind = item["kind"]
            fill, fg, _ = palette.get(kind, (TEAL_FILL, NAVY, kind))
            ey = top_y + total_h - (item["first_u"] - 1 + item["u"]) * u_h
            eh = item["u"] * u_h
            svg.rect(
                rx + 2,
                ey + 1,
                rack_w - 4,
                max(4.0, eh - 2),
                fill=fill,
                stroke=WHITE,
                sw=0.8,
                rx=1.5,
            )
            short_id = item["id"].replace("NETWORK_HSM", "NET").replace("STORAGE-", "STR-")
            fsize = 7.8 if item["u"] == 1 else 9.0 if item["u"] == 2 else 9.8
            svg.text(
                rx + rack_w / 2,
                ey + eh / 2 + fsize * 0.34,
                short_id,
                size=fsize,
                fill=fg,
                weight="bold",
                anchor="middle",
                family=MONO,
            )


def _draw_schedule(svg: PlateSVG, a: dict) -> None:
    phases = [p for p in a["phases"] if p["id"] != "RT-CONTINGENCY"]
    phase_labels = {
        "RT-LAND": "Land acquisition",
        "RT-STUDIES": "Site & utility studies",
        "RT-CONCEPT": "Concept engineering",
        "RT-DESIGN": "Detailed design & permits",
        "RT-CIVIL": "Site civil & security",
        "RT-SHELL": "Shell & support building",
        "RT-UTILITY": "Utility & fiber backbone",
        "RT-PLANT": "Critical plant install",
        "RT-COMMISSION": "Commissioning & handover",
    }

    min_d = date(2026, 8, 1)
    max_d = date(2029, 2, 1)
    total_days = (max_d - min_d).days

    chart_x, chart_y, chart_w, chart_h = 310.0, 178.0, 1020.0, 520.0

    def dx(iso: str) -> float:
        d = date.fromisoformat(iso)
        return chart_x + ((d - min_d).days / total_days) * chart_w

    svg.rect(chart_x, chart_y, chart_w, chart_h, fill=WHITE, stroke=RULE, sw=1.2, rx=3)

    # Quarterly gridlines from 2026-10 to 2029-01
    quarters = [
        ("2026-10-01", "2026 Q4"),
        ("2027-01-01", "2027 Q1"),
        ("2027-04-01", "2027 Q2"),
        ("2027-07-01", "2027 Q3"),
        ("2027-10-01", "2027 Q4"),
        ("2028-01-01", "2028 Q1"),
        ("2028-04-01", "2028 Q2"),
        ("2028-07-01", "2028 Q3"),
        ("2028-10-01", "2028 Q4"),
        ("2029-01-01", "2029 Q1"),
    ]
    for iso, lbl in quarters:
        x = dx(iso)
        svg.line(x, chart_y, x, chart_y + chart_h, stroke=GRID, sw=1.0)
        svg.text(x, chart_y + chart_h + 22, lbl, size=10, fill=MUTED, anchor="middle", family=MONO)

    row_h = chart_h / len(phases)
    for idx in range(len(phases)):
        ry = chart_y + idx * row_h
        if idx % 2 == 1:
            svg.rect(chart_x + 1, ry, chart_w - 2, row_h, fill=PAPER, stroke="none", sw=0, rx=0)

    # Re-draw quarterly gridlines & as-of cutoff cleanly on top of zebra stripes
    for iso, _ in quarters:
        x = dx(iso)
        svg.line(x, chart_y, x, chart_y + chart_h, stroke=GRID, sw=0.9)
    asof_x = dx("2026-09-11")
    svg.line(asof_x, chart_y - 6, asof_x, chart_y + chart_h, stroke=CRIMSON, sw=1.4, dash="5,4")
    svg.text(
        asof_x + 6,
        chart_y - 10,
        "Case cutoff 2026-09-11",
        size=9.8,
        fill=CRIMSON,
        weight="bold",
        family=MONO,
    )

    for idx, p in enumerate(phases):
        ry = chart_y + idx * row_h
        svg.text(
            64,
            ry + row_h / 2 - 2,
            p["id"],
            size=10.5,
            fill=TEAL if p["actual_completion"] else NAVY,
            weight="bold",
            family=MONO,
        )
        svg.text(64, ry + row_h / 2 + 13, phase_labels.get(p["id"], p["id"]), size=10.5, fill=MUTED)

        x1 = dx(p["start"])
        x2 = dx(p["end"])
        bar_y = ry + (row_h - 24) / 2
        if p["actual_completion"]:
            # Milestone diamond + chip for completed land acquisition
            cx, cy = x1, ry + row_h / 2
            svg.add(
                f'<polygon points="{cx:.1f},{cy - 9:.1f} {cx + 9:.1f},{cy:.1f} '
                f'{cx:.1f},{cy + 9:.1f} {cx - 9:.1f},{cy:.1f}" '
                f'fill="{TEAL}" stroke="{NAVY}" stroke-width="1.2"/>'
            )
            svg.text(
                cx + 16,
                cy + 4,
                f"{p['start']} (acquired)",
                size=10.5,
                fill=TEAL,
                weight="bold",
                family=MONO,
            )
        else:
            bw = max(12.0, x2 - x1)
            svg.rect(x1, bar_y, bw, 24, fill=GOLD, stroke="#8a6121", sw=1.1, rx=3)
            date_lbl = f"{p['start'][:7]} → {p['end'][:7]}"
            if x2 + 135 < chart_x + chart_w:
                svg.text(x2 + 10, bar_y + 16, date_lbl, size=10, fill=MUTED, family=MONO)
            else:
                svg.text(
                    x1 - 10, bar_y + 16, date_lbl, size=10, fill=MUTED, anchor="end", family=MONO
                )

    # Legend strip at bottom
    ly = 750.0
    svg.add(
        f'<polygon points="320,{ly - 7} 327,{ly} 320,{ly + 7} 313,{ly}" '
        f'fill="{TEAL}" stroke="{NAVY}" stroke-width="1"/>'
    )
    svg.text(
        336,
        ly + 4,
        "Synthetic acquired land event (only completed milestone)",
        size=11.5,
        fill=NAVY,
    )
    svg.rect(760, ly - 8, 22, 16, fill=GOLD, stroke="#8a6121", sw=1.0, rx=2)
    svg.text(
        792,
        ly + 4,
        "Conditional forecast / authorized scope (not started or completed)",
        size=11.5,
        fill=NAVY,
    )


def build(output: Path | str) -> list[Path]:
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    data = load()
    result = export(data)
    a = data["capital"]["implementation_assumptions"]
    paths: list[Path] = []

    def emit(
        plate_no: int,
        name: str,
        title: str,
        draw,
        limit: str = (
            "Concept only; no engineering approval, assigned provider space "
            "or constructed facility."
        ),
    ) -> None:
        svg = PlateSVG(plate_no, title, limit)
        draw(svg)
        paths.extend(_write_plate_exports(svg.render(), output, name))

    emit(
        1,
        "01-topology",
        "Three-site estate and protected copies",
        lambda s: _draw_topology(s, result),
    )
    emit(
        2,
        "02-current-condition",
        "Owned site: September 2026 current condition",
        lambda s: _draw_site_plate(s, data, current=True),
        "Synthetic planning envelope, not a survey or real parcel claim. "
        "No building or vertical construction exists in this case view.",
    )
    emit(
        3,
        "03-site-concept",
        "Proposed owned campus: land-use relationships",
        lambda s: _draw_site_plate(s, data, current=False),
        "Relationship diagram, not scaled cadastral/civil design. "
        "Exact 7.5-acre geometry is independently generated in runtime_parcel.geojson.",
    )
    emit(
        4,
        "04-space-block-plan",
        "Proposed 12,000 sf floor plan: one level",
        lambda s: _draw_floor_plan(s, a),
        "Gold: proposed doors; crimson: separate key access. Circulation 1,650 sf. "
        "Egress overrides access locks; licensed fire/code/structural review required.",
    )
    emit(
        5,
        "05-utility-zones",
        "Utility and expansion design requirements",
        lambda s: _draw_two_row_cards(
            s,
            "POWER & CRITICAL PLANT PROGRESSION",
            "NETWORK DIVERSITY & EXPANSION GOVERNANCE",
            [
                (
                    "01 · UTILITY",
                    "Utility Pathway",
                    [
                        "1 MW practical target / 2 MW optional",
                        "Single upstream service boundary",
                        "Will-serve letter not yet obtained",
                    ],
                    NAVY,
                ),
                (
                    "02 · PLANT",
                    "Modular Critical Plant",
                    [
                        "250 kW initial IT / 500 kW expanded",
                        "2N UPS paths + N+1 generators",
                        "0 kW ordered or commissioned",
                    ],
                    TEAL,
                ),
                (
                    "03 · DISTRIBUTION",
                    "A/B Power Distribution",
                    [
                        "Each path carries full accepted load",
                        "Does not double usable IT capacity",
                        "Upstream single-utility risk review open",
                    ],
                    GOLD,
                ),
                (
                    "04 · FIBER A",
                    "Fiber Route A (NW)",
                    [
                        "Physically separate north-west conduit",
                        "Terminates directly in Network Room A",
                        "Carrier procurement not executed",
                    ],
                    TEAL,
                ),
                (
                    "05 · FIBER B",
                    "Fiber Route B (SE)",
                    [
                        "Physically separate south-east conduit",
                        "Terminates directly in Network Room B",
                        "Last-mile independence unverified",
                    ],
                    TEAL,
                ),
                (
                    "06 · GATE",
                    "Expansion Decision Gate",
                    [
                        "Requires verified demand & funding",
                        "Requires permits and utility approval",
                        "No calendar auto-acceptance",
                    ],
                    CRIMSON,
                ),
            ],
            connect_top=True,
            connect_bottom=False,
        ),
    )
    emit(
        6,
        "06-electrical-concept",
        "Owned plant: rated electrical concept",
        lambda s: _draw_electrical(s, a, result),
        "Concept sizing, not a protection/arc-flash study or installation instruction. "
        "Shared utility dependency remains. Qualified design and commissioning required.",
    )
    emit(
        7,
        "07-cooling-concept",
        "Owned plant: air baseline and future liquid path",
        lambda s: _draw_cooling(s, a, result),
        "Source-rated concept. Actual altitude, equipment inlet range, "
        "coolant compatibility, hydraulics and heat rejection require qualified acceptance.",
    )
    for site_id, title, num in [
        ("RENO", "Switch customer-enclosure requirement", 8),
        ("BOISE", "Boise customer-enclosure requirement", 9),
    ]:
        size = next(
            x
            for x in result["capacity"]
            if x["year"] == 2027 and x["scenario"] == "base" and x["site"] == site_id
        )
        emit(
            num,
            f"{num:02}-enclosure-{site_id.lower()}",
            title,
            lambda s, sz=size, lbl="Switch Reno" if site_id == "RENO" else "IDACORE Boise": (
                _draw_enclosure(s, a, sz, lbl)
            ),
        )
    emit(
        10,
        "10-rack-elevations",
        "Reno base case: equipment placement by rack",
        lambda s: _draw_rack_elevations(s, result),
        "Source-driven configuration classes; no assigned provider cabinets. "
        "Each A/B feed carries full rack load. "
        "Vendor, thermal and installation acceptance pending.",
    )
    emit(
        11,
        "11-logical-boundaries",
        "Logical, management and recovery planes",
        lambda s: _draw_two_row_cards(
            s,
            "ENTERPRISE CONTROL & RESTRICTED AUTHORITY PLANES",
            "TENANT ISOLATION, OUT-OF-BAND CUSTODY & RECOVERY",
            [
                (
                    "PLANE 01",
                    "Enterprise Shared Plane",
                    [
                        "Central identity (Okta direction)",
                        "Authoritative DNS and time sync",
                        "Vendor direction not yet deployed",
                    ],
                    NAVY,
                ),
                (
                    "PLANE 02",
                    "Policy Enforcement",
                    [
                        "Evaluated before retrieval or model context",
                        "Enforces tenant and classification boundaries",
                        "Deployment qualification pending",
                    ],
                    TEAL,
                ),
                (
                    "PLANE 03",
                    "Restricted Alexandria",
                    [
                        "J2 content authority and control plane",
                        "Isolated from public simulator fixtures",
                        "Separate approval and key hierarchy",
                    ],
                    CRIMSON,
                ),
                (
                    "PLANE 04",
                    "Atlas / Foundry Tenants",
                    [
                        "Isolated product-line runtime planes",
                        "Product authority retained by business line",
                        "No shared cross-tenant training",
                    ],
                    NAVY_SOFT,
                ),
                (
                    "PLANE 05",
                    "Separate OOB & Vault",
                    [
                        "Independent admin keys and identities",
                        "Dedicated hardware security modules",
                        "Isolated from production directory",
                    ],
                    GOLD,
                ),
                (
                    "PLANE 06",
                    "Boise Bootstrap & Restore",
                    [
                        "Offline runbooks and recovery tombstones",
                        "No circular dependency on Reno primary",
                        "Live restore drills unexecuted",
                    ],
                    TEAL,
                ),
            ],
            connect_top=True,
            connect_bottom=False,
        ),
    )
    emit(
        12,
        "12-construction-schedule",
        "Construction forecast and accepted land event",
        lambda s: _draw_schedule(s, a),
    )

    manifest: dict[str, object] = {
        "source_sha256": result["source_sha256"],
        "classification": "SYNTHETIC_CONCEPT_NOT_AS_BUILT",
        "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    }
    illustrated = output / "03-site-concept-illustrated.png"
    if illustrated.is_file():
        manifest["companion_visuals"] = {
            illustrated.name: hashlib.sha256(illustrated.read_bytes()).hexdigest()
        }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    build(parser.parse_args().output)
