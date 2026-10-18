"""Validated semantic asset records, independent of Qt and result computation."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

from .svg import validate_svg

DIAGNOSTIC_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"
fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
<rect x="3" y="3" width="18" height="18" rx="3"/>
<path d="M8 8l8 8M16 8l-8 8"/></svg>"""


class IconError(ValueError):
    """An icon ID or its declared artwork cannot be used."""


def resource_directory() -> Path:
    """Resolve the same resources/ layout in source and PyInstaller bundles."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "resources"
    return Path(__file__).resolve().parents[3] / "resources"


@dataclass(frozen=True)
class IconVariant:
    optical_size: int
    svg: bytes
    digest: str


@dataclass(frozen=True)
class IconAsset:
    semantic_id: str
    revision: str
    provenance: str
    variants: tuple[IconVariant, ...]

    def variant_for(self, logical_size: int) -> IconVariant:
        # Prefer the larger optical master on a tie, never choose by physical DPR.
        return min(
            self.variants, key=lambda v: (abs(v.optical_size - logical_size), -v.optical_size)
        )


class IconRegistry:
    """Load only declared, reviewed assets; unknown IDs never inherit a quantity."""

    def __init__(self, root: Path | None = None):
        self.root = (root or resource_directory()).resolve()
        self._assets: dict[str, IconAsset] = {}
        path = self.root / "icons" / "manifest.json"
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
            if document["schema"] != "rps.icons.v1":
                raise IconError(f"Unsupported icon manifest schema: {path}")
            for row in document["icons"]:
                semantic_id = row["id"]
                if not isinstance(semantic_id, str) or not semantic_id:
                    raise IconError("Icon IDs must be nonempty strings")
                if semantic_id in self._assets:
                    raise IconError(f"Duplicate icon ID: {semantic_id}")
                if row["paint"] != "currentColor" or row["status"] not in {"approved", "retained"}:
                    raise IconError(f"Unapproved artwork/paint contract: {semantic_id}")
                variants = []
                for size, relative_path in row["variants"].items():
                    optical_size = int(size)
                    if optical_size not in (16, 24):
                        raise IconError(f"Unsupported optical master: {size}")
                    asset_path = (self.root / relative_path).resolve()
                    if not asset_path.is_relative_to(self.root):
                        raise IconError(f"Icon path escapes resources: {relative_path}")
                    svg = asset_path.read_bytes()
                    validate_svg(svg)
                    variants.append(IconVariant(optical_size, svg, hashlib.sha256(svg).hexdigest()))
                if not variants or not row["revision"] or not row["provenance"]:
                    raise IconError(f"Incomplete icon record: {semantic_id}")
                self._assets[semantic_id] = IconAsset(
                    semantic_id, row["revision"], row["provenance"], tuple(variants)
                )
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise IconError(f"Cannot load icon registry {path}: {exc}") from exc

    def get(self, semantic_id: str) -> IconAsset:
        try:
            return self._assets[semantic_id]
        except KeyError as exc:
            raise IconError(f"Unknown or unapproved icon: {semantic_id}") from exc

    def __iter__(self):
        return iter(self._assets)


@lru_cache(maxsize=1)
def default_registry() -> IconRegistry:
    return IconRegistry()
