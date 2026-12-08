"""Declarative task definitions for DataImporter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from database.models import (
    BeamRotation,
    BraceAxial,
    BraceAxialHinge,
    ColumnAxial,
    ColumnRotation,
    ColumnShear,
    JointAcceleration,
    JointDisplacement,
    JointDrift,
    QuadRotation,
    SoilPressure,
    StoryAcceleration,
    StoryDisplacement,
    StoryDrift,
    StoryForce,
    VerticalDisplacement,
    WallShear,
    WallShearHinge,
)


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
    # Result table the task writes (None: cache only); replacing a load case deletes its rows
    table: Optional[type] = None
    # Display-cache result types the task fills; existing data is detected through them
    cache_result_types: Sequence[str] = ()


DEFAULT_IMPORT_TASKS: tuple[ImportTask, ...] = (
    ImportTask(
        label="Story Drifts",
        importer="global",
        method="import_story_drifts",
        phase="story_drifts",
        sheets=("Story Drifts",),
        table=StoryDrift,
        cache_result_types=("Drifts",),
    ),
    ImportTask(
        label="Story Accelerations",
        importer="global",
        method="import_story_accelerations",
        phase="story_accelerations",
        sheets=("Diaphragm Accelerations",),
        table=StoryAcceleration,
        cache_result_types=("Accelerations",),
    ),
    ImportTask(
        label="Story Forces",
        importer="global",
        method="import_story_forces",
        phase="story_forces",
        sheets=("Story Forces",),
        table=StoryForce,
        cache_result_types=("Forces",),
    ),
    ImportTask(
        label="Floors Displacements",
        importer="global",
        method="import_joint_displacements",
        phase="floor_displacements",
        sheets=("Joint Displacements",),
        table=StoryDisplacement,
        cache_result_types=("Displacements",),
    ),
    ImportTask(
        label="Pier Forces",
        importer="element",
        method="import_pier_forces",
        phase="pier_forces",
        sheets=("Pier Forces",),
        table=WallShear,
        cache_result_types=("WallShears_V2", "WallShears_V3"),
    ),
    ImportTask(
        label="Column Forces",
        importer="element",
        method="import_column_forces",
        phase="column_forces",
        sheets=("Element Forces - Columns",),
        table=ColumnShear,
        cache_result_types=("ColumnShears_V2", "ColumnShears_V3"),
    ),
    ImportTask(
        label="Column Axials",
        importer="element",
        method="import_column_axials",
        phase="column_axials",
        sheets=("Element Forces - Columns",),
        table=ColumnAxial,
        cache_result_types=("ColumnAxials_Min", "ColumnAxials_Max"),
    ),
    ImportTask(
        label="Brace Axials",
        importer="element",
        method="import_brace_axials",
        phase="brace_axials",
        sheets=("Element Forces - Braces",),
        table=BraceAxial,
        cache_result_types=("BraceAxials_Min", "BraceAxials_Max"),
    ),
    ImportTask(
        label="Column Rotations",
        importer="element",
        method="import_column_rotations",
        phase="column_rotations",
        sheets=("Fiber Hinge States",),
        table=ColumnRotation,
        cache_result_types=("ColumnRotations_R2", "ColumnRotations_R3"),
    ),
    ImportTask(
        label="Beam Rotations",
        importer="element",
        method="import_beam_rotations",
        phase="beam_rotations",
        sheets=("Hinge States",),
        table=BeamRotation,
        cache_result_types=("BeamRotations_R3Plastic",),
    ),
    ImportTask(
        label="Wall Shear Hinges",
        importer="element",
        method="import_wall_shear_hinges",
        phase="wall_shear_hinges",
        sheets=("Hinge States",),
        table=WallShearHinge,
        cache_result_types=("WallShearHinges_Displacement",),
    ),
    ImportTask(
        label="Brace Axial Hinges",
        importer="element",
        method="import_brace_axial_hinges",
        phase="brace_axial_hinges",
        sheets=("Hinge States",),
        table=BraceAxialHinge,
        cache_result_types=("BraceAxialHinges_Displacement",),
    ),
    ImportTask(
        label="Quad Rotations",
        importer="element",
        method="import_quad_rotations",
        phase="quad_rotations",
        sheets=("Quad Strain Gauge - Rotation",),
        table=QuadRotation,
        cache_result_types=("QuadRotations", "QuadRotations_Pier"),
    ),
    ImportTask(
        label="Soil Pressures",
        importer="foundation",
        method="import_soil_pressures",
        phase="soil_pressures",
        sheets=("Soil Pressures",),
        table=SoilPressure,
        cache_result_types=("SoilPressures_Min",),
    ),
    ImportTask(
        label="Vertical Displacements",
        importer="foundation",
        method="import_vertical_displacements",
        phase="vertical_displacements",
        sheets=("Joint Displacements",),
        # The prescan records the foundation joints' load cases under their own key
        load_case_sheet="Vertical Displacements",
        table=VerticalDisplacement,
        cache_result_types=("VerticalDisplacements_Min",),
    ),
    ImportTask(
        label="Joint Reactions",
        importer="foundation",
        method="import_joint_reactions",
        phase="joint_reactions",
        sheets=("Joint Reactions",),
        # Cache only: reactions are written straight to JointResultsCache
        cache_result_types=("JointReactions_Max", "JointReactions_Min"),
    ),
    ImportTask(
        label="Joint Drifts",
        importer="foundation",
        method="import_joint_drifts",
        phase="joint_drifts",
        sheets=("Joint Drifts",),
        # JointDrifts_Max is legacy (envelope view removed): kept so old cache rows are purged
        table=JointDrift,
        cache_result_types=("JointDrifts_X", "JointDrifts_Y", "JointDrifts_Max"),
    ),
    ImportTask(
        label="Joint Displacements",
        importer="foundation",
        method="import_joint_displacements",
        phase="joint_displacements",
        sheets=("Joint Displacements",),
        table=JointDisplacement,
        cache_result_types=("JointDisplacements_X", "JointDisplacements_Y"),
    ),
    ImportTask(
        label="Joint Accelerations",
        importer="foundation",
        method="import_joint_accelerations",
        phase="joint_accelerations",
        # ETABS names the sheet either way depending on export options
        sheets=("Joint Accelerations - Absolute", "Joint Accelerations"),
        require_all_sheets=False,
        table=JointAcceleration,
        cache_result_types=("JointAccelerations_X", "JointAccelerations_Y"),
    ),
)


# Display-cache result types per task label
TASK_CACHE_RESULT_TYPES: Dict[str, List[str]] = {
    task.label: list(task.cache_result_types) for task in DEFAULT_IMPORT_TASKS
}


def _labels_by_sheet() -> Dict[str, List[str]]:
    labels: Dict[str, List[str]] = {}
    for task in DEFAULT_IMPORT_TASKS:
        for sheet in task.sheets:
            labels.setdefault(sheet, []).append(task.label)
    return labels


# Workbook sheet -> labels of the tasks that read it (what the prescan looks at)
TARGET_SHEETS: Dict[str, List[str]] = _labels_by_sheet()
