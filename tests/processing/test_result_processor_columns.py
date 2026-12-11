"""A processor given a frame without a column it needs raises, naming the sheet and column.

The parsers bind every field by header, so a missing column here means a caller broke the
contract; before, each processor returned an empty frame and the import stored nothing.
"""

from __future__ import annotations

import pandas as pd
import pytest

from processing.result_processor import ResultProcessor

P = ResultProcessor
ROW = {
    "Story": "L1",
    "Output Case": "TH01",
    "Step Type": "Max",
    "StepType": "Max",
    "Location": "Bottom",
    "Direction": "X",
    "Pier": "P1",
    "Column": "C1",
    "Brace": "D1",
    "Frame/Wall": "B1",
    "Unique Name": "11",
    "Name": "Q1",
    "PropertyName": "W1",
    "Hinge": "H1",
    "Generated Hinge": "B1H1",
    "Rel Dist": 0.0,
    "Min UX": 0.0,  # accelerations read a Max and a Min column
}

# name -> (call, sheet, the value column the processor reads)
CASES = {
    "story_drifts": (lambda df: P.process_story_drifts(df, [], [], "X"), "Story Drifts", "Drift"),
    "story_accelerations": (
        lambda df: P.process_story_accelerations(df, [], [], "UX"),
        "Diaphragm Accelerations",
        "Max UX",
    ),
    "floor_displacements": (
        lambda df: P.process_joint_displacements(df, [], [], "Ux"),
        "Joint Displacements",
        "Ux",
    ),
    "story_forces": (lambda df: P.process_story_forces(df, [], [], "VX"), "Story Forces", "VX"),
    "pier_forces": (lambda df: P.process_pier_forces(df, [], [], [], "V2"), "Pier Forces", "V2"),
    "column_forces": (
        lambda df: P.process_column_forces(df, [], [], [], "V3"),
        "Element Forces - Columns",
        "V3",
    ),
    "column_axials": (
        lambda df: P.process_column_axials(df, [], [], []),
        "Element Forces - Columns",
        "P",
    ),
    "brace_axials": (
        lambda df: P.process_brace_axials(df, [], [], []),
        "Element Forces - Braces",
        "P",
    ),
    "column_rotations": (
        lambda df: P.process_column_rotations(df, [], [], [], "R2"),
        "Fiber Hinge States",
        "R2",
    ),
    "beam_rotations": (
        lambda df: P.process_beam_rotations(df, [], [], []),
        "Hinge States",
        "R3 Plastic",
    ),
    "wall_shear_hinges": (
        lambda df: P.process_wall_shear_hinge_displacements(df, [], [], []),
        "Hinge States",
        "U2 Plastic",
    ),
    "brace_axial_hinges": (
        lambda df: P.process_brace_axial_hinge_displacements(df, [], [], []),
        "Hinge States",
        "U1 Plastic",
    ),
    "quad_rotations": (
        lambda df: P.process_quad_rotations(df, [], [], []),
        "Quad Strain Gauge - Rotation",
        "Rotation",
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_missing_value_column_raises(name):
    call, sheet, column = CASES[name]
    df = pd.DataFrame([ROW])  # every identity column, no value column
    with pytest.raises(ValueError) as error:
        call(df)
    assert f"'{sheet}'" in str(error.value)
    assert f"'{column}'" in str(error.value)


@pytest.mark.parametrize("name", list(CASES))
def test_missing_identity_column_raises(name):
    call, sheet, column = CASES[name]
    df = pd.DataFrame([{**ROW, column: 1.0}]).drop(columns=["Output Case"])
    with pytest.raises(ValueError, match="'Output Case'"):
        call(df)


@pytest.mark.parametrize("name", list(CASES))
def test_empty_sheet_gives_empty_result(name):
    call, _, column = CASES[name]
    df = pd.DataFrame(columns=[*ROW, column])
    assert call(df).empty
