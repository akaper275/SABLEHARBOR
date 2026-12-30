"""Deterministic geometric brand palette, SVG mark, and minimal PNG generator.

Produces ReportLab/OpenPyXL/Pillow-compatible WorldBrandSpec objects with zero
real-company trademark leakage and zero runtime filesystem or Pillow dependency.
"""

from __future__ import annotations

import base64
import colorsys
import random
import re
import struct
import zlib
from typing import Literal

from .spec import ArchetypeId, WorldBrandSpec, WorldPackError

# Strict real-company / SaaS trademark denylist to guarantee synthetic cleanliness.
REAL_TRADEMARK_DENYLIST: frozenset[str] = frozenset(
    {
        "slack",
        "microsoft",
        "teams",
        "google",
        "workspace",
        "salesforce",
        "workday",
        "netsuite",
        "oracle",
        "okta",
        "crowdstrike",
        "snowflake",
        "databricks",
        "stripe",
        "amazon",
        "aws",
        "apple",
        "meta",
        "facebook",
        "sap",
        "servicenow",
        "atlassian",
        "jira",
        "confluence",
        "github",
        "gitlab",
        "jpmorgan",
        "goldman",
        "citibank",
        "blackrock",
        "pfizer",
        "moderna",
        "novartis",
        "boeing",
        "lockheed",
        "exxon",
        "chevron",
        "fedex",
        "maersk",
        "bnsf",
        "palantir",
        "openai",
        "anthropic",
    }
)

_ARCHETYPE_HUE_BANDS: dict[ArchetypeId, tuple[float, float]] = {
    "industrial_logistics": (200.0, 235.0),
    "enterprise_b2b_saas": (215.0, 255.0),
    "healthcare_life_sciences": (150.0, 195.0),
    "regional_financial_services": (335.0, 360.0),
    "regulated_infrastructure": (18.0, 46.0),
}

_MOTIFS: tuple[
    Literal["hex_crest", "bridge_arch", "orbit_grid", "diamond_prism", "chevron_stack"], ...
] = (
    "hex_crest",
    "bridge_arch",
    "orbit_grid",
    "diamond_prism",
    "chevron_stack",
)


def _hsl_hex(h_deg: float, s: float, l: float) -> str:
    r, g, b = colorsys.hls_to_rgb((h_deg % 360.0) / 360.0, l, s)
    return f"#{int(round(r * 255)):02X}{int(round(g * 255)):02X}{int(round(b * 255)):02X}"


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _build_geometric_svg(
    motif: str,
    primary_hex: str,
    accent_hex: str,
    paper_hex: str,
) -> str:
    if motif == "hex_crest":
        shape = (
            f'<polygon points="32,4 56,18 56,46 32,60 8,46 8,18" fill="{primary_hex}"/>'
            f'<polygon points="32,14 46,22 46,42 32,50 18,42 18,22" fill="{accent_hex}"/>'
            f'<circle cx="32" cy="32" r="7" fill="{paper_hex}"/>'
        )
    elif motif == "bridge_arch":
        shape = (
            f'<rect x="6" y="10" width="52" height="44" rx="8" fill="{primary_hex}"/>'
            f'<path d="M12,44 Q32,14 52,44 Z" fill="{accent_hex}"/>'
            f'<rect x="12" y="42" width="40" height="5" fill="{paper_hex}"/>'
        )
    elif motif == "orbit_grid":
        shape = (
            f'<rect x="6" y="6" width="52" height="52" rx="12" fill="{primary_hex}"/>'
            f'<circle cx="32" cy="32" r="16" fill="none" stroke="{paper_hex}" stroke-width="4"/>'
            f'<circle cx="43" cy="21" r="6" fill="{accent_hex}"/>'
        )
    elif motif == "diamond_prism":
        shape = (
            f'<polygon points="32,4 60,32 32,60 4,32" fill="{primary_hex}"/>'
            f'<polygon points="32,14 50,32 32,50 14,32" fill="{accent_hex}"/>'
            f'<rect x="27" y="27" width="10" height="10" fill="{paper_hex}"/>'
        )
    else:  # chevron_stack
        shape = (
            f'<rect x="6" y="6" width="52" height="52" rx="6" fill="{primary_hex}"/>'
            f'<polygon points="14,30 32,14 50,30 43,30 32,20 21,30" fill="{paper_hex}"/>'
            f'<polygon points="14,46 32,30 50,46 43,46 32,36 21,46" fill="{accent_hex}"/>'
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
        f"{shape}</svg>"
    )


def _build_wordmark_svg(
    display_name: str,
    motif: str,
    primary_hex: str,
    accent_hex: str,
    paper_hex: str,
) -> str:
    safe_label = (
        display_name.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    mark = _build_geometric_svg(motif, primary_hex, accent_hex, paper_hex)
    inner = mark[mark.find(">") + 1 : mark.rfind("</svg>")]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 64" width="360" height="64">'
        f'<g transform="translate(0,0)">{inner}</g>'
        f'<text x="78" y="40" font-family="Noto Sans, sans-serif" font-weight="700" '
        f'font-size="22" fill="{primary_hex}">{safe_label}</text>'
        "</svg>"
    )


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _render_minimal_mark_png_b64(
    motif: str, primary_hex: str, accent_hex: str, paper_hex: str, size: int = 32
) -> str:
    """Emit a deterministic pure-Python 32x32 RGB PNG mark (readable by Pillow/ReportLab)."""
    p_rgb = _hex_to_rgb(primary_hex)
    a_rgb = _hex_to_rgb(accent_hex)
    bg_rgb = _hex_to_rgb(paper_hex)
    half = size // 2

    rows = bytearray()
    for y in range(size):
        rows.append(0)  # PNG filter type 0 (None)
        for x in range(size):
            dx = abs(x - half + 0.5)
            dy = abs(y - half + 0.5)
            if motif == "diamond_prism":
                inside_outer = (dx + dy) <= (half - 2)
                inside_inner = (dx + dy) <= (half * 0.48)
            elif motif == "orbit_grid":
                dist2 = dx * dx + dy * dy
                inside_outer = dist2 <= (half - 2) ** 2
                inside_inner = (half * 0.35) ** 2 <= dist2 <= (half * 0.62) ** 2
            elif motif == "bridge_arch":
                inside_outer = 2 <= x < size - 2 and 4 <= y < size - 4
                inside_inner = y >= half and (dx * dx + (y - size + 4) ** 2) <= (half * 0.72) ** 2
            elif motif == "chevron_stack":
                inside_outer = 2 <= x < size - 2 and 2 <= y < size - 2
                inside_inner = abs((y - half) + dx * 0.6) <= 3.0
            else:  # hex_crest
                inside_outer = max(dx, dx * 0.5 + dy * 0.866) <= (half - 2)
                inside_inner = max(dx, dx * 0.5 + dy * 0.866) <= (half * 0.46)
            rgb = a_rgb if inside_inner else (p_rgb if inside_outer else bg_rgb)
            rows.extend(rgb)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )
    return base64.b64encode(png).decode("ascii")


def check_brand_trademark_safety(name: str, slug: str = "") -> list[str]:
    """Return any real-company trademark tokens found in ``name`` or ``slug``."""
    tokens = set(re.findall(r"[a-z0-9]+", f"{name} {slug}".lower()))
    hits = sorted(tokens & REAL_TRADEMARK_DENYLIST)
    return [f"TRADEMARK_LEAK:{tok}" for tok in hits]


def generate_brand_spec(
    slug: str,
    display_name: str,
    *,
    seed: int,
    archetype: ArchetypeId,
    role_index: int = 0,
    logo_light_path: str = "",
    logo_dark_path: str = "",
    mark_path: str = "",
) -> WorldBrandSpec:
    """Deterministically generate a high-contrast geometric WorldBrandSpec."""
    trademark_hits = check_brand_trademark_safety(display_name, slug)
    if trademark_hits:
        raise WorldPackError(f"Real-company trademark detected in brand: {trademark_hits}")

    rng = random.Random(f"worldgen-brand-v1:{archetype}:{seed}:{role_index}:{slug}")
    lo, hi = _ARCHETYPE_HUE_BANDS[archetype]
    base_hue = (rng.uniform(lo, hi) + role_index * 29.0) % 360.0
    accent_hue = (base_hue + rng.choice((28.0, 152.0, 198.0))) % 360.0

    primary_hex = _hsl_hex(base_hue, rng.uniform(0.42, 0.62), rng.uniform(0.22, 0.30))
    accent_hex = _hsl_hex(accent_hue, rng.uniform(0.55, 0.72), rng.uniform(0.38, 0.48))
    paper_hex = _hsl_hex(base_hue, rng.uniform(0.14, 0.24), rng.uniform(0.95, 0.98))
    dark_hex = _hsl_hex(base_hue, rng.uniform(0.40, 0.55), rng.uniform(0.09, 0.14))

    motif = _MOTIFS[(seed + role_index) % len(_MOTIFS)]
    mark_svg = _build_geometric_svg(motif, primary_hex, accent_hex, paper_hex)
    wordmark_svg = _build_wordmark_svg(display_name, motif, primary_hex, accent_hex, paper_hex)
    mark_png_b64 = _render_minimal_mark_png_b64(motif, primary_hex, accent_hex, paper_hex)

    return WorldBrandSpec(
        slug=slug,
        display_name=display_name,
        primary_hex=primary_hex,
        accent_hex=accent_hex,
        paper_hex=paper_hex,
        dark_hex=dark_hex,
        geometric_motif=motif,
        logo_light_path=logo_light_path,
        logo_dark_path=logo_dark_path,
        mark_path=mark_path,
        mark_svg=mark_svg,
        wordmark_svg=wordmark_svg,
        mark_png_base64=mark_png_b64,
    )
