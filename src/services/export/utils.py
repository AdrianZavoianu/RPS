"""Shared helpers for export workflows (direction parsing, filenames, configs)."""

from __future__ import annotations

import re
from typing import Mapping

from config.result_config import RESULT_CONFIGS

ELEMENT_RESULT_PREFIXES = (
    "WallShears",
    "WallShearHinges",
    "QuadRotations",
    "ColumnShears",
    "ColumnAxials",
    "BraceAxials",
    "BraceAxialHinges",
    "ColumnRotations",
    "BeamRotations",
)

JOINT_RESULT_PREFIXES = (
    "SoilPressures",
    "VerticalDisplacements",
    "JointReactions",
    "JointDrifts",
    "JointAccelerations",
    "JointDisplacements",
)


def classify_result_scope(result_type: str) -> str:
    """Return the storage/export scope for a result type.

    Result types arrive either as a base name (dialog discovery) or as an exact
    cache/config key (for example ``JointReactions_Max``). Prefix matching keeps
    those two forms on the same export route.
    """
    if result_type == "Curves":
        return "curves"
    if result_type.startswith(ELEMENT_RESULT_PREFIXES):
        return "element"
    if result_type.startswith(JOINT_RESULT_PREFIXES):
        return "joint"
    return "global"


def export_display_name(result_type: str) -> str:
    """Name a result type's sheet or file: joint types drop `_Min` (`SoilPressures_Min` is the
    only soil pressure table), but joint reactions keep `_Max`/`_Min`, which are compression and
    tension."""
    if classify_result_scope(result_type) == "joint" and "JointReactions" not in result_type:
        return result_type.replace("_Min", "")
    return result_type


def unique_excel_sheet_name(writer, requested_name: str) -> str:
    """Return a valid worksheet name that does not collide in ``writer``."""
    cleaned = re.sub(r"[\\/*?:\[\]]", "_", requested_name).strip() or "Results"
    candidate = cleaned[:31]
    suffix_index = 2
    while candidate in writer.sheets:
        suffix = f"_{suffix_index}"
        candidate = f"{cleaned[: 31 - len(suffix)]}{suffix}"
        suffix_index += 1
    return candidate


def extract_direction(result_type: str, config) -> str:
    """Extract direction suffix from a result type name."""
    direction_suffix = getattr(config, "direction_suffix", "")
    if not direction_suffix:
        return ""

    if "_" in result_type:
        return result_type.split("_")[-1]
    return direction_suffix


def extract_base_type(result_type: str) -> str:
    """Return the base result type without the trailing direction."""
    if "_" in result_type:
        return result_type.rsplit("_", 1)[0]
    return result_type


def get_result_config(result_type: str, configs: Mapping[str, object] = RESULT_CONFIGS):
    """Lookup a ResultConfig by name or raise ValueError."""
    config = configs.get(result_type)
    if not config:
        raise ValueError(f"Unknown result type: {result_type}")
    return config
