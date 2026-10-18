"""SVG URLs for native Qt marks, using the same registry and paint policy.

QSS accepts file URLs rather than QIcon engines. Keep tinted SVGs in a private
process directory so Qt can rasterize each native mark at the display's DPR.
No raster fallback, shared temp filename, or writable resource folder is needed.
"""

from functools import lru_cache
import hashlib
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .registry import DIAGNOSTIC_SVG, IconError, default_registry
from .svg import tint_svg


@lru_cache(maxsize=1)
def _directory() -> TemporaryDirectory:
    return TemporaryDirectory(prefix="rps-icon-marks-")


def qss_icon_url(semantic_id: str, foreground: str) -> str:
    """Return a quoted-safe local path for a validated, tinted 16px master."""
    try:
        source = default_registry().get(semantic_id).variant_for(16).svg
    except IconError:
        if not getattr(sys, "frozen", False):
            raise
        logging.getLogger(__name__).exception(
            "Cannot render native mark %s; showing diagnostic glyph", semantic_id
        )
        source = DIAGNOSTIC_SVG
    svg = tint_svg(source, foreground)
    digest = hashlib.sha256(svg).hexdigest()
    path = Path(_directory().name) / f"{digest}.svg"
    if not path.exists():
        path.write_bytes(svg)
    return path.as_posix()
