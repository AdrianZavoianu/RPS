"""Small monochrome SVG contract for trusted, repository-owned icon artwork.

This is an asset policy validator, not a general-purpose SVG sanitizer.
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
_TAGS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
_ATTRIBUTES = {
    "viewBox",
    "width",
    "height",
    "fill",
    "stroke",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "fill-rule",
    "d",
    "x",
    "y",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "points",
    "transform",
    "opacity",
    "fill-opacity",
    "stroke-opacity",
    "stroke-dasharray",
    "stroke-dashoffset",
}


def validate_svg(svg: bytes) -> ET.Element:
    """Reject unsupported content and return a fresh XML tree for safe tinting."""
    if len(svg) > 64 * 1024:
        raise ValueError("Atomic icon SVG exceeds 64 KiB")
    if b"<!DOCTYPE" in svg.upper() or b"<!ENTITY" in svg.upper():
        raise ValueError("SVG declarations/entities are not allowed")
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG XML: {exc}") from exc
    if root.tag != f"{{{SVG_NAMESPACE}}}svg" or root.get("viewBox") != "0 0 24 24":
        raise ValueError("Icon SVG must use the SVG namespace and a 0 0 24 24 viewBox")
    if root.get("fill") not in {"none", "currentColor"}:
        raise ValueError("Declare the root fill explicitly as none or currentColor")
    drawable = False
    for element in root.iter():
        tag = element.tag.removeprefix(f"{{{SVG_NAMESPACE}}}")
        if tag not in _TAGS:
            raise ValueError(f"Unsupported SVG element: {tag}")
        drawable |= tag not in {"svg", "g"}
        for name, value in element.attrib.items():
            if name not in _ATTRIBUTES or "url(" in value.lower():
                raise ValueError(f"Unsupported SVG attribute: {name}")
            if name in {"fill", "stroke"} and value not in {"none", "currentColor"}:
                raise ValueError(f"SVG {name} must be none or currentColor")
    if not drawable:
        raise ValueError("Icon SVG contains no geometry")
    return root


def tint_svg(svg: bytes, color: str) -> bytes:
    """Replace paint tokens in both fills and strokes, preserving every none."""
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("Icon foreground must be an opaque #RRGGBB color")
    root = validate_svg(svg)
    for element in root.iter():
        for attribute in ("fill", "stroke"):
            if element.get(attribute) == "currentColor":
                element.set(attribute, color)
    return ET.tostring(root, encoding="utf-8")
