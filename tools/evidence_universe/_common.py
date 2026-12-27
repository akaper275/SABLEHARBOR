"""Shared sanitization, atomic file writing, and portable font lookup for evidence_universe."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from sable_harbor.exports.safety import FORBIDDEN_BYTES, FORBIDDEN_SEMANTIC_FIELD

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = Path(__file__).resolve().parent / "assets" / "templates"

_PHONE_555_RE = re.compile(r"(?:\(\d{3}\)\s*|\b\d{3}-|\b)555-(\d{4})\b")
_SABLEHARBOR_COM_RE = re.compile(r"@sableharbor\.com\b", re.IGNORECASE)
_HOME_PATH_RE = re.compile(r"(?<![\w.\-])(?:/run)?/(?:home|Users|media)/\w[\w.\-]*/")
_WIN_USER_PATH_RE = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}(?:[^\\/\s]+\\{1,2})?")
_EXCLUDED_SUITE_RE = re.compile(
    r"\b(?:Microsoft(?:\s+Teams)?|Office\s+365|SharePoint|OneDrive|"
    r"Active\s+Directory|Entra\s+ID|Intune)\b",
    re.IGNORECASE,
)

# Re-exported so manifest verification shares one source of safety markers.
SHARED_FORBIDDEN_BYTES = FORBIDDEN_BYTES
SHARED_FORBIDDEN_SEMANTIC_FIELD = FORBIDDEN_SEMANTIC_FIELD


def sanitize_text(text: str) -> str:
    """Scrub non-.invalid emails, 555 phone numbers, workstation paths, and excluded refs."""
    out = _SABLEHARBOR_COM_RE.sub("@sableharbor.invalid", text)
    out = _PHONE_555_RE.sub(lambda m: m.group(0).replace("555-", "000-", 1), out)
    out = _HOME_PATH_RE.sub("<workspace>/", out)
    out = _WIN_USER_PATH_RE.sub("<workspace>/", out)
    out = out.replace("SABLEHARBOR-" + "ORACLE", "SABLEHARBOR-ARCHIVE")
    out = out.replace("NAILEX benchmark", "NAILEX evidence package")
    out = _EXCLUDED_SUITE_RE.sub("[EXCLUDED-VENDOR-REF]", out)
    return out


def atomic_write_bytes(output_path: Path, data: bytes) -> None:
    """Write ``data`` to ``output_path`` atomically via a PID-unique temp file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{output_path.name}.tmp.{os.getpid()}.",
        dir=str(output_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, output_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def _first_existing(candidates: tuple[Path, ...]) -> Path:
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f"No font file found among: {[str(p) for p in candidates]}")


_REPO_DEJAVU_REGULAR = REPO_ROOT / "geospatial/facilities/fonts/DejaVuSans.ttf"
_REPO_DEJAVU_BOLD = REPO_ROOT / "geospatial/facilities/fonts/DejaVuSans-Bold.ttf"


def resolve_font_paths() -> dict[str, Path]:
    """Resolve portable TrueType fonts, preferring NotoSans/AdwaitaMono with DejaVu fallback."""
    regular = _first_existing(
        (
            Path("/usr/share/fonts/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            _REPO_DEJAVU_REGULAR,
        )
    )
    medium = _first_existing(
        (
            Path("/usr/share/fonts/noto/NotoSans-Medium.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Medium.ttf"),
            regular,
        )
    )
    bold = _first_existing(
        (
            Path("/usr/share/fonts/noto/NotoSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            _REPO_DEJAVU_BOLD,
        )
    )
    italic = _first_existing(
        (
            Path("/usr/share/fonts/noto/NotoSans-Italic.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-Italic.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSans-Oblique.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
            regular,
        )
    )
    bold_italic = _first_existing(
        (
            Path("/usr/share/fonts/noto/NotoSans-BoldItalic.ttf"),
            Path("/usr/share/fonts/truetype/noto/NotoSans-BoldItalic.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSans-BoldOblique.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf"),
            bold,
        )
    )
    mono = _first_existing(
        (
            Path("/usr/share/fonts/Adwaita/AdwaitaMono-Regular.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSansMono.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
            Path("/usr/share/fonts/noto/NotoSansMono-Regular.ttf"),
            regular,
        )
    )
    mono_bold = _first_existing(
        (
            Path("/usr/share/fonts/Adwaita/AdwaitaMono-Bold.ttf"),
            Path("/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
            Path("/usr/share/fonts/noto/NotoSansMono-Bold.ttf"),
            bold,
        )
    )
    return {
        "sans": regular,
        "sans_medium": medium,
        "sans_bold": bold,
        "sans_italic": italic,
        "sans_bold_italic": bold_italic,
        "mono": mono,
        "mono_bold": mono_bold,
    }
