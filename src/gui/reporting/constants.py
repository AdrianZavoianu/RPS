"""Shared constants for report rendering (PDF and Preview)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

# Colors for print (light background)
PRINT_COLORS = {
    "text": "#1f2937",
    "text_muted": "#6b7280",
    "border": "#d1d5db",
    "grid": "#e5e7eb",
    "header_bg": "#f3f4f6",
    "row_alt": "#f9fafb",
    "plot_bg": "#f8f9fa",
}

# Plot colors - high contrast for light background (12 colors for load cases)
PLOT_COLORS = (
    "#dc2626",
    "#2563eb",
    "#16a34a",
    "#ea580c",
    "#7c3aed",
    "#0891b2",
    "#ca8a04",
    "#db2777",
    "#4f46e5",
    "#059669",
    "#0284c7",
    "#be185d",
)

# A global plot draws one line per load case up to one per color
MAX_PLOT_LINES = len(PLOT_COLORS)

# Average line color - strong orange-red for light backgrounds
AVERAGE_COLOR = "#c2410c"


@dataclass(frozen=True)
class RotationKind:
    """What the beam and column rotation sections differ in, in both the preview and the PDF."""

    result_type: str  # result configuration of the values (decimals)
    header: str  # table header of the element column
    name_column: str  # dataframe column holding the element name
    tag_column: str  # dataframe column (and header) of the hinge or the direction
    x_label: str
    jitter_seeds: Tuple[int, int]  # numpy seeds for the Max and the Min scatter jitter


ROTATION_KINDS = {
    "beam": RotationKind(
        "BeamRotations", "Beam", "Frame/Wall", "Hinge", "Beam Rotation [%]", (42, 43)
    ),
    "column": RotationKind(
        "ColumnRotations", "Column", "Column", "Dir", "Column Rotation [%]", (44, 45)
    ),
}
