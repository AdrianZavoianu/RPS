"""Story and element sheets bind their fields by header name, like the joint sheets of plan R1.

Each sheet is written in its ETABS layout and with an extra `Step Number` column after the
step type column (TH02_Global and 711Vic_PushCurves_DES carry one); both must give the same
values. A missing column names the workbook, the sheet and the column. Synthetic fixtures.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, List

import pytest
from openpyxl import Workbook

from processing.excel_parser import ExcelParser
from processing.result_processor import ResultProcessor

LAYOUTS = ["plain", "step_number"]


def _write_workbook(path, title, headers, rows, *, step_number):
    """Write one ETABS-style sheet: table title, header, units, data.

    With `step_number`, a `Step Number` column (value 42) follows the step type column.
    """
    if step_number:
        step = "StepType" if "StepType" in headers else "Step Type"
        at = headers.index(step) + 1
        headers = headers[:at] + ["Step Number"] + headers[at:]
        rows = [row[:at] + [42] + row[at:] for row in rows]
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.append([f"TABLE: {title}"])
    sheet.append(headers)
    sheet.append([None] * len(headers))
    for row in rows:
        sheet.append(row)
    workbook.save(path)
    workbook.close()
    return ExcelParser(str(path))


@dataclass
class SheetCase:
    sheet: str
    headers: List[str]
    rows: List[list]
    read: Callable  # parser -> parsed tuple
    check: Callable  # parsed tuple -> None (asserts the values)
    numeric: str  # a numeric column the reader requires


DRIFT_HEADERS = [
    "Story",
    "Output Case",
    "Case Type",
    "Step Type",
    "Direction",
    "Drift",
    "Drift/",  # ETABS writes the ratio as text ("1/424") beside the drift
    "Label",
    "X",
    "Y",
    "Z",
]


def _check_drifts(parsed):
    df, cases, stories = parsed
    assert df["Direction"].tolist() == ["X", "Y"]
    assert df["Drift"].tolist() == [0.002, 0.004]
    assert cases == ["TH01"] and stories == ["L2"]


def _check_accelerations(parsed):
    df, cases, stories = parsed
    ux = ResultProcessor.process_story_accelerations(df, cases, stories, "UX")
    uy = ResultProcessor.process_story_accelerations(df, cases, stories, "UY")
    assert ux[["MaxAcceleration", "MinAcceleration"]].values.tolist() == [[0.1, -0.05]]
    assert uy[["MaxAcceleration", "MinAcceleration"]].values.tolist() == [[0.2, -0.3]]


def _check_story_forces(parsed):
    df, cases, stories = parsed
    assert df["Location"].tolist() == ["Top", "Bottom"]
    assert df["VX"].tolist() == [110.0, 120.0]
    assert df["VY"].tolist() == [210.0, 220.0]
    assert cases == ["TH01"] and stories == ["L1"]


def _check_pier_forces(parsed):
    df, cases, stories, piers = parsed
    assert df["Location"].tolist() == ["Bottom"]
    assert df["V2"].tolist() == [12.0] and df["V3"].tolist() == [13.0]
    assert piers == ["P1"]


def _check_column_forces(parsed):
    df, _, _, columns = parsed
    assert df["Unique Name"].tolist() == [501]
    assert df["P"].tolist() == [-800.0]
    assert df["V2"].tolist() == [21.0] and df["V3"].tolist() == [31.0]
    assert columns == ["C1"]


def _check_brace_forces(parsed):
    df, _, _, braces = parsed
    assert df["Unique Name"].tolist() == [601]
    assert df["P"].tolist() == [-55.0]
    assert braces == ["D1"]


def _check_quad_rotations(parsed):
    df, cases, stories, piers = parsed
    result = ResultProcessor.process_quad_rotations(df, cases, stories, piers)
    assert result[["QuadName", "MaxRotation", "MinRotation"]].values.tolist() == [
        ["Q7", 0.001, -0.003]
    ]
    assert piers == ["W1"]


HINGE_HEADERS = [
    "Story",
    "Frame/Wall",
    "Unique Name",
    "Output Case",
    "Case Type",
    "Step Type",
    "Hinge",
    "Generated Hinge",
    "Rel Dist",
    "Abs Dist",
    "P",
    "V2",
    "V3",
    "T",
    "M2",
    "M3",
]
FIBER_HEADERS = HINGE_HEADERS + ["U1", "U2", "U3", "R1", "R2", "R3", "Hinge State", "Hinge Status"]
PLASTIC_HEADERS = HINGE_HEADERS + [
    "U1 Plastic",
    "U2 Plastic",
    "U3 Plastic",
    "R1 Plastic",
    "R2 Plastic",
    "R3 Plastic",
    "Hinge State",
    "Hinge Status",
]
_FORCES = [0, 0, 0, 0, 0, 0]
# Story, Frame/Wall, Unique Name, Output Case, Case Type, Step Type, Hinge, Generated Hinge,
# Rel Dist, Abs Dist, then forces; then U1..R3 and the state columns
HINGE_ROWS = [
    ["L1", "C1", 11, "TH01", "NonDirHist", "Max", "H1", "C1H1", 0, 0, *_FORCES]
    + [0.5, 0.6, 0.7, 0.8, 0.0021, 0.0031, "A to B", "<=B"],
    ["L1", "B2", 22, "TH01", "NonDirHist", "Max", "H2", "B2H1", 1, 3, *_FORCES]
    + [0.0, 0.0, 0.0, 0.0, 0.0, 0.0042, "A to B", "<=B"],
    ["L1", "W3", 33, "TH01", "NonDirHist", "Max", "H3", "W3H1", 0, 0, *_FORCES]
    + [0.0, 2.5, 0.0, 0.0, 0.0, 0.0, "A to B", "<=B"],
    ["L1", "D4", 44, "TH01", "NonDirHist", "Max", "H4", "D4H1", 0.5, 2, *_FORCES]
    + [7.5, 0.0, 0.0, 0.0, 0.0, 0.0, "A to B", "<=B"],
]


def _check_fiber(parsed):
    df, _, _, columns = parsed
    assert columns == ["C1"]
    assert df["R2"].tolist() == [0.0021] and df["R3"].tolist() == [0.0031]


def _check_beam_hinges(parsed):
    df, _, _, beams = parsed
    assert beams == ["B2"]
    assert df["R3 Plastic"].tolist() == [0.0042]
    assert df["Rel Dist"].tolist() == [1]
    assert df["Generated Hinge"].tolist() == ["B2H1"]
    assert df["Step Type"].tolist() == ["Max"]


def _check_wall_hinges(parsed):
    df, _, _, walls = parsed
    assert walls == ["W3"]
    assert df["U2 Plastic"].tolist() == [2.5]


def _check_brace_hinges(parsed):
    df, _, _, braces = parsed
    assert braces == ["D4"]
    assert df["U1 Plastic"].tolist() == [7.5]
    assert df["Rel Dist"].tolist() == [0.5]


CASES = {
    "story_drifts": SheetCase(
        "Story Drifts",
        DRIFT_HEADERS,
        [
            ["L2", "TH01", "NonDirHist", "Max", "X", 0.002, "1/500", 3, 0, 0, 0],
            ["L2", "TH01", "NonDirHist", "Min", "Y", 0.004, "1/250", 3, 0, 0, 0],
        ],
        lambda p: p.get_story_drifts(),
        _check_drifts,
        "Drift",
    ),
    "story_accelerations": SheetCase(
        "Diaphragm Accelerations",
        ["Story", "Diaphragm", "Output Case", "Case Type", "Step Type"]
        + ["Max UX", "Max UY", "Max UZ", "Max RX", "Max RY", "Max RZ"]
        + ["Min UX", "Min UY", "Min UZ", "Min RX", "Min RY", "Min RZ"],
        [
            ["L1", "D1", "TH01", "NonDirHist", "Max", 981.0, 1962.0, 1, 1, 1, 1] + [None] * 6,
            ["L1", "D1", "TH01", "NonDirHist", "Min"]
            + [None] * 6
            + [-490.5, -2943.0, -1, -1, -1, -1],
        ],
        lambda p: p.get_story_accelerations(),
        _check_accelerations,
        "Max UX",
    ),
    "story_forces": SheetCase(
        "Story Forces",
        ["Story", "Output Case", "Case Type", "Step Type", "Location"]
        + ["P", "VX", "VY", "T", "MX", "MY"],
        [
            ["L1", "TH01", "NonDirHist", "Max", "Top", 5.0, 110.0, 210.0, 1, 2, 3],
            ["L1", "TH01", "NonDirHist", "Max", "Bottom", 6.0, 120.0, 220.0, 1, 2, 3],
        ],
        lambda p: p.get_story_forces(),
        _check_story_forces,
        "VX",
    ),
    "pier_forces": SheetCase(
        "Pier Forces",
        ["Story", "Pier", "Output Case", "Case Type", "Step Type", "Location"]
        + ["P", "V2", "V3", "T", "M2", "M3"],
        [["L1", "P1", "TH01", "NonDirHist", "Max", "Bottom", -900.0, 12.0, 13.0, 1, 2, 3]],
        lambda p: p.get_pier_forces(),
        _check_pier_forces,
        "V2",
    ),
    "column_forces": SheetCase(
        "Element Forces - Columns",
        ["Story", "Column", "Unique Name", "Output Case", "Case Type", "Step Type", "Station"]
        + ["P", "V2", "V3", "T", "M2", "M3", "Element", "Elem Station", "Location"],
        [
            ["L1", "C1", 501, "TH01", "NonDirHist", "Max", 0, -800.0, 21.0, 31.0]
            + [1, 2, 3, "501-1", 0, "Bottom"]
        ],
        lambda p: p.get_column_forces(),
        _check_column_forces,
        "P",
    ),
    "brace_forces": SheetCase(
        "Element Forces - Braces",
        ["Story", "Brace", "Unique Name", "Output Case", "Case Type", "Step Type", "Station"]
        + ["P", "V2", "V3", "T", "M2", "M3", "Element", "Elem Station", "Location"],
        [
            ["L1", "D1", 601, "TH01", "NonDirHist", "Max", 0, -55.0, 1, 2, 3, 4, 5]
            + ["601-1", 0, "Bottom"]
        ],
        lambda p: p.get_brace_forces(),
        _check_brace_forces,
        "P",
    ),
    "quad_rotations": SheetCase(
        "Quad Strain Gauge - Rotation",
        ["Story", "Name", "PropertyName", "Output Case", "CaseType", "StepType", "Direction"]
        + ["Rotation", "MaxRotation", "MinRotation", "GaugeStatus"],
        [
            ["L1", "Q7", "W1", "TH01", "NonDirHist", "Max", "Gauge", 0.001, 0.009, -0.009] + ["OK"],
            ["L1", "Q7", "W1", "TH01", "NonDirHist", "Min", "Gauge", -0.003, 0.009, -0.009]
            + ["OK"],
        ],
        lambda p: p.get_quad_rotations(),
        _check_quad_rotations,
        "Rotation",
    ),
    "fiber_hinges": SheetCase(
        "Fiber Hinge States",
        FIBER_HEADERS,
        HINGE_ROWS,
        lambda p: p.get_fiber_hinge_states(),
        _check_fiber,
        "R3",
    ),
    "beam_hinges": SheetCase(
        "Hinge States",
        PLASTIC_HEADERS,
        HINGE_ROWS,
        lambda p: p.get_hinge_states(),
        _check_beam_hinges,
        "R3 Plastic",
    ),
    "wall_hinges": SheetCase(
        "Hinge States",
        PLASTIC_HEADERS,
        HINGE_ROWS,
        lambda p: p.get_wall_shear_hinge_states(),
        _check_wall_hinges,
        "U2 Plastic",
    ),
    "brace_hinges": SheetCase(
        "Hinge States",
        PLASTIC_HEADERS,
        HINGE_ROWS,
        lambda p: p.get_brace_axial_hinge_states(),
        _check_brace_hinges,
        "U1 Plastic",
    ),
}


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("name", list(CASES))
def test_reader_binds_fields_by_header(tmp_path, name, layout):
    case = CASES[name]
    parser = _write_workbook(
        tmp_path / f"{name}-{layout}.xlsx",
        case.sheet,
        case.headers,
        case.rows,
        step_number=layout == "step_number",
    )
    case.check(case.read(parser))


@pytest.mark.parametrize("name", list(CASES))
def test_missing_column_names_workbook_sheet_and_column(tmp_path, name):
    case = CASES[name]
    drop = case.headers.index(case.numeric)
    headers = case.headers[:drop] + case.headers[drop + 1 :]
    rows = [row[:drop] + row[drop + 1 :] for row in case.rows]
    parser = _write_workbook(
        tmp_path / f"no-{name}.xlsx", case.sheet, headers, rows, step_number=False
    )
    with pytest.raises(ValueError) as error:
        case.read(parser)
    message = str(error.value)
    assert f"no-{name}.xlsx" in message
    assert f"'{case.sheet}'" in message
    assert f"'{case.numeric}'" in message


def test_drift_ratio_column_is_not_taken_for_drift(tmp_path):
    """`Drift/` holds the ratio text; only `Drift` is the drift (punctuation counts)."""
    headers = [h for h in DRIFT_HEADERS if h != "Drift"]
    rows = [["L2", "TH01", "NonDirHist", "Max", "X", "1/500", 3, 0, 0, 0]]
    parser = _write_workbook(
        tmp_path / "ratio-only.xlsx", "Story Drifts", headers, rows, step_number=False
    )
    with pytest.raises(ValueError, match="ratio-only.xlsx.*'Story Drifts'.*'Drift'"):
        parser.get_story_drifts()


def test_step_by_step_drifts_envelope_every_step(tmp_path):
    """TH02_Global layout: one row per time step; the drift envelope covers all of them."""
    rows = [
        ["L2", "TH02", "NonDirHist", "Step By Step", "X", value, "", 3, 0, 0, 0]
        for value in (0.001, -0.005, 0.003)
    ]
    parser = _write_workbook(
        tmp_path / "steps.xlsx", "Story Drifts", DRIFT_HEADERS, rows, step_number=True
    )
    df, cases, stories = parser.get_story_drifts()
    result = ResultProcessor.process_story_drifts(df, cases, stories, "X")
    row = result.iloc[0]
    assert (row["MaxDrift"], row["MinDrift"], row["Drift"]) == (0.003, -0.005, 0.005)
    assert not math.isnan(row["Drift"])


# Joint and soil sheets (plan R1) share the numeric rule; checks are in test_excel_parser_headers
JOINT_HEADERS = ["Story", "Label", "Unique Name", "Output Case", "Case Type", "Step Type"]
JOINT_ROW = ["Base", 7, 7, "EQ_X", "NonStatic", "Max"]
NUMERIC_CASES = {
    **CASES,
    "joint_displacements": SheetCase(
        "Joint Displacements",
        JOINT_HEADERS + ["Ux", "Uy", "Uz", "Rx", "Ry", "Rz"],
        [JOINT_ROW + [1.0, 2.0, -3.0, 0, 0, 0]],
        lambda p: p.get_joint_displacements(),
        None,
        "Uz",
    ),
    "joint_reactions": SheetCase(
        "Joint Reactions",
        JOINT_HEADERS + ["FX", "FY", "FZ", "MX", "MY", "MZ"],
        [JOINT_ROW + [1.0, 2.0, 300.0, 0, 0, 0]],
        lambda p: p.get_joint_reactions(),
        None,
        "FZ",
    ),
    "joint_accelerations": SheetCase(
        "Joint Accelerations - Absolute",
        JOINT_HEADERS + ["UX", "UY", "UZ", "RX", "RY", "RZ"],
        [JOINT_ROW + [981.0, 981.0, 1.0, 0, 0, 0]],
        lambda p: p.get_joint_accelerations(),
        None,
        "UX",
    ),
    "joint_drifts": SheetCase(
        "Joint Drifts",
        JOINT_HEADERS + ["Disp X", "Disp Y", "Drift  X", "Drift Y"],
        [JOINT_ROW + [3.0, 4.0, 0.002, 0.004]],
        lambda p: p.get_joint_drifts(),
        None,
        "Drift  X",
    ),
    "soil_pressures": SheetCase(
        "Soil Pressures",
        ["Story", "Shell Object", "Unique Name", "Shell Element", "Joint", "Output Case"]
        + ["Case Type", "Step Type", "Soil Pressure", "Global X", "Global Y", "Global Z"],
        [["Base", "F1", 11, 1, 1, "EQ_X", "NonStatic", "Min", -80.0, 0, 0, 0]],
        lambda p: p.get_soil_pressures(),
        None,
        "Soil Pressure",
    ),
}


@pytest.mark.parametrize("name", list(NUMERIC_CASES))
def test_text_in_numeric_cell_names_workbook_sheet_column_and_row(tmp_path, name):
    case = NUMERIC_CASES[name]
    at = case.headers.index(case.numeric)
    rows = [list(row) for row in case.rows]
    rows[-1][at] = "n/a"  # pandas would read this text as blank by default
    excel_row = 3 + len(rows)  # title, header and units rows come first
    parser = _write_workbook(
        tmp_path / f"text-{name}.xlsx", case.sheet, case.headers, rows, step_number=False
    )
    with pytest.raises(ValueError) as error:
        case.read(parser)
    message = str(error.value)
    field = " ".join(case.numeric.split())  # the field name, not the header spelling
    assert f"text-{name}.xlsx" in message
    assert f"'{case.sheet}'" in message
    assert f"'{field}'" in message
    assert f"row {excel_row}" in message
    assert "'n/a'" in message


def test_blank_numeric_cell_stays_missing(tmp_path):
    rows = [
        ["L2", "TH01", "NonDirHist", "Max", "X", 0.002, "1/500", 3, 0, 0, 0],
        ["L2", "TH01", "NonDirHist", "Min", "X", None, None, 3, 0, 0, 0],
        ["L2", "TH01", "NonDirHist", "Min", "X", " ", None, 3, 0, 0, 0],
    ]
    parser = _write_workbook(
        tmp_path / "blank.xlsx", "Story Drifts", DRIFT_HEADERS, rows, step_number=False
    )
    df, cases, stories = parser.get_story_drifts()
    assert df["Drift"].isna().tolist() == [False, True, True]
    result = ResultProcessor.process_story_drifts(df, cases, stories, "X")
    assert result[["MaxDrift", "MinDrift"]].values.tolist() == [[0.002, 0.002]]


def test_wall_hinge_without_rel_dist_keeps_it_missing(tmp_path):
    """ETABS leaves Rel Dist blank for wall hinges; the envelope keeps the row, not 0.0."""
    rows = [list(row) for row in HINGE_ROWS]
    rows[2][8] = None  # W3: Rel Dist
    min_row = list(rows[2])
    min_row[5], min_row[17] = "Min", -4.0  # Step Type, U2 Plastic
    rows.append(min_row)
    parser = _write_workbook(
        tmp_path / "wall.xlsx", "Hinge States", PLASTIC_HEADERS, rows, step_number=False
    )
    df, cases, stories, walls = parser.get_wall_shear_hinge_states()
    result = ResultProcessor.process_wall_shear_hinge_displacements(df, cases, stories, walls)
    assert len(result) == 1
    row = result.iloc[0]
    assert (row["MaxDisplacement"], row["MinDisplacement"], row["Displacement"]) == (
        2.5,
        -4.0,
        4.0,
    )
    assert math.isnan(row["RelDist"])


@pytest.mark.parametrize("name", ["story_drifts", "soil_pressures"])
def test_excel_error_cell_names_workbook_sheet_column_and_row(tmp_path, name):
    """openpyxl stores "#VALUE!" as an error cell, which pandas reads as blank."""
    case = NUMERIC_CASES[name]
    at = case.headers.index(case.numeric)
    rows = [list(row) for row in case.rows]
    rows[0][at] = "#VALUE!"
    parser = _write_workbook(
        tmp_path / f"error-{name}.xlsx", case.sheet, case.headers, rows, step_number=False
    )
    with pytest.raises(ValueError) as error:
        case.read(parser)
    message = str(error.value)
    assert f"error-{name}.xlsx" in message
    assert f"'{case.sheet}'" in message and f"'{case.numeric}'" in message
    assert "row 4" in message and "#VALUE!" in message


def test_soil_pressure_blank_for_every_min_row_raises(tmp_path):
    """The minimum is stored and cannot be missing; before, SQLite refused the insert."""
    case = NUMERIC_CASES["soil_pressures"]
    rows = [list(case.rows[0]), list(case.rows[0])]
    rows[0][8] = rows[1][8] = None
    parser = _write_workbook(
        tmp_path / "blank-soil.xlsx", case.sheet, case.headers, rows, step_number=False
    )
    with pytest.raises(ValueError, match="blank-soil.xlsx.*'Soil Pressures'.*'11'.*'EQ_X'"):
        parser.get_soil_pressures()


def test_foundation_uz_blank_for_every_min_row_raises(tmp_path):
    headers = NUMERIC_CASES["joint_displacements"].headers
    rows = [["Base", 7, 7, "EQ_X", "NonStatic", "Min", 0.0, 0.0, None, 0, 0, 0]]
    parser = _write_workbook(
        tmp_path / "blank-uz.xlsx", "Joint Displacements", headers, rows, step_number=False
    )
    with pytest.raises(ValueError, match="blank-uz.xlsx.*'Joint Displacements'.*'Uz'.*'7'"):
        parser.get_vertical_displacements(foundation_joints=["7"])
