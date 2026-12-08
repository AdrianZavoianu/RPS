"""The label-keyed import tables derived from DEFAULT_IMPORT_TASKS keep their content.

The expected maps are the literals the code held before R15 derived them from the tasks.
"""

from typing import Dict, List

from processing.import_tasks import TARGET_SHEETS, TASK_CACHE_RESULT_TYPES

EXPECTED_CACHE_RESULT_TYPES: Dict[str, List[str]] = {
    "Story Drifts": ["Drifts"],
    "Story Accelerations": ["Accelerations"],
    "Story Forces": ["Forces"],
    "Floors Displacements": ["Displacements"],
    "Pier Forces": ["WallShears_V2", "WallShears_V3"],
    "Column Forces": ["ColumnShears_V2", "ColumnShears_V3"],
    "Column Axials": ["ColumnAxials_Min", "ColumnAxials_Max"],
    "Brace Axials": ["BraceAxials_Min", "BraceAxials_Max"],
    "Column Rotations": ["ColumnRotations_R2", "ColumnRotations_R3"],
    "Beam Rotations": ["BeamRotations_R3Plastic"],
    "Wall Shear Hinges": ["WallShearHinges_Displacement"],
    "Brace Axial Hinges": ["BraceAxialHinges_Displacement"],
    "Quad Rotations": ["QuadRotations", "QuadRotations_Pier"],
    "Soil Pressures": ["SoilPressures_Min"],
    "Vertical Displacements": ["VerticalDisplacements_Min"],
    "Joint Reactions": ["JointReactions_Max", "JointReactions_Min"],
    # JointDrifts_Max is legacy (envelope view removed) - kept so old cache rows are purged
    "Joint Drifts": ["JointDrifts_X", "JointDrifts_Y", "JointDrifts_Max"],
    "Joint Accelerations": ["JointAccelerations_X", "JointAccelerations_Y"],
    "Joint Displacements": ["JointDisplacements_X", "JointDisplacements_Y"],
}


EXPECTED_SHEETS: Dict[str, List[str]] = {
    "Story Drifts": ["Story Drifts"],
    "Diaphragm Accelerations": [
        "Story Accelerations"
    ],  # Using Diaphragm Accelerations sheet (newer ETABS format)
    "Story Forces": ["Story Forces"],
    "Joint Displacements": [
        "Floors Displacements",  # story-level displacements
        "Joint Displacements",  # per-joint displacements (story-scoped views)
        "Vertical Displacements",  # explicit or auto-detected foundation joints
    ],
    "Pier Forces": ["Pier Forces"],
    # Columns sheet supplies both shears and axial compression envelopes.
    "Element Forces - Columns": ["Column Forces", "Column Axials"],
    "Element Forces - Braces": ["Brace Axials"],
    # Fiber Hinge States sheet supplies column rotations (R2, R3).
    "Fiber Hinge States": ["Column Rotations"],
    # Hinge States contains independent beam, wall, and brace hinge families.
    "Hinge States": [
        "Beam Rotations",
        "Wall Shear Hinges",
        "Brace Axial Hinges",
    ],
    "Quad Strain Gauge - Rotation": ["Quad Rotations"],
    "Soil Pressures": ["Soil Pressures"],  # Foundation soil pressures
    "Joint Reactions": ["Joint Reactions"],
    "Joint Drifts": ["Joint Drifts"],
    "Joint Accelerations - Absolute": ["Joint Accelerations"],
    "Joint Accelerations": ["Joint Accelerations"],
}


def test_cache_result_types_per_task_are_unchanged():
    assert TASK_CACHE_RESULT_TYPES == EXPECTED_CACHE_RESULT_TYPES


def test_tasks_per_sheet_are_unchanged():
    # Only membership is read (the prescan asks whether any of a sheet's tasks is selected)
    assert list(TARGET_SHEETS) == list(EXPECTED_SHEETS)
    assert {sheet: set(labels) for sheet, labels in TARGET_SHEETS.items()} == {
        sheet: set(labels) for sheet, labels in EXPECTED_SHEETS.items()
    }
