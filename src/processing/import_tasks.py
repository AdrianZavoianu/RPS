"""Declarative task definitions for DataImporter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence


@dataclass(frozen=True)
class ImportTask:
    """One result type's import: the sheets it reads and the importer method that reads them."""

    label: str
    importer: str  # "global", "element" or "foundation"
    method: str  # that importer's import_* method
    phase: str
    sheets: Sequence[str]
    require_all_sheets: bool = True
    # Prescan key of the task's load cases; None means the first of its sheets present
    load_case_sheet: Optional[str] = None


DEFAULT_IMPORT_TASKS: tuple[ImportTask, ...] = (
    ImportTask(
        label="Story Drifts",
        importer="global",
        method="import_story_drifts",
        phase="story_drifts",
        sheets=("Story Drifts",),
    ),
    ImportTask(
        label="Story Accelerations",
        importer="global",
        method="import_story_accelerations",
        phase="story_accelerations",
        sheets=("Diaphragm Accelerations",),
    ),
    ImportTask(
        label="Story Forces",
        importer="global",
        method="import_story_forces",
        phase="story_forces",
        sheets=("Story Forces",),
    ),
    ImportTask(
        label="Floors Displacements",
        importer="global",
        method="import_joint_displacements",
        phase="floor_displacements",
        sheets=("Joint Displacements",),
    ),
    ImportTask(
        label="Pier Forces",
        importer="element",
        method="import_pier_forces",
        phase="pier_forces",
        sheets=("Pier Forces",),
    ),
    ImportTask(
        label="Column Forces",
        importer="element",
        method="import_column_forces",
        phase="column_forces",
        sheets=("Element Forces - Columns",),
    ),
    ImportTask(
        label="Column Axials",
        importer="element",
        method="import_column_axials",
        phase="column_axials",
        sheets=("Element Forces - Columns",),
    ),
    ImportTask(
        label="Brace Axials",
        importer="element",
        method="import_brace_axials",
        phase="brace_axials",
        sheets=("Element Forces - Braces",),
    ),
    ImportTask(
        label="Column Rotations",
        importer="element",
        method="import_column_rotations",
        phase="column_rotations",
        sheets=("Fiber Hinge States",),
    ),
    ImportTask(
        label="Beam Rotations",
        importer="element",
        method="import_beam_rotations",
        phase="beam_rotations",
        sheets=("Hinge States",),
    ),
    ImportTask(
        label="Wall Shear Hinges",
        importer="element",
        method="import_wall_shear_hinges",
        phase="wall_shear_hinges",
        sheets=("Hinge States",),
    ),
    ImportTask(
        label="Brace Axial Hinges",
        importer="element",
        method="import_brace_axial_hinges",
        phase="brace_axial_hinges",
        sheets=("Hinge States",),
    ),
    ImportTask(
        label="Quad Rotations",
        importer="element",
        method="import_quad_rotations",
        phase="quad_rotations",
        sheets=("Quad Strain Gauge - Rotation",),
    ),
    ImportTask(
        label="Soil Pressures",
        importer="foundation",
        method="import_soil_pressures",
        phase="soil_pressures",
        sheets=("Soil Pressures",),
    ),
    ImportTask(
        label="Vertical Displacements",
        importer="foundation",
        method="import_vertical_displacements",
        phase="vertical_displacements",
        sheets=("Joint Displacements",),
        # The prescan records the foundation joints' load cases under their own key
        load_case_sheet="Vertical Displacements",
    ),
    ImportTask(
        label="Joint Reactions",
        importer="foundation",
        method="import_joint_reactions",
        phase="joint_reactions",
        sheets=("Joint Reactions",),
    ),
    ImportTask(
        label="Joint Drifts",
        importer="foundation",
        method="import_joint_drifts",
        phase="joint_drifts",
        sheets=("Joint Drifts",),
    ),
    ImportTask(
        label="Joint Displacements",
        importer="foundation",
        method="import_joint_displacements",
        phase="joint_displacements",
        sheets=("Joint Displacements",),
    ),
    ImportTask(
        label="Joint Accelerations",
        importer="foundation",
        method="import_joint_accelerations",
        phase="joint_accelerations",
        # ETABS names the sheet either way depending on export options
        sheets=("Joint Accelerations - Absolute", "Joint Accelerations"),
        require_all_sheets=False,
    ),
)
