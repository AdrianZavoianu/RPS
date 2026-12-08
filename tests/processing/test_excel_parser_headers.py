"""Joint and soil sheets bind their fields by header name (plan R1).

Each sheet is written in the plain ETABS layout and with an extra `Step Number` column after
`Step Type`, which some exports carry; both must yield the same values. Synthetic fixtures.
"""

from __future__ import annotations

import pytest
from openpyxl import Workbook

from processing.excel_parser import ExcelParser

LAYOUTS = ["plain", "step_number"]


def _write_sheet(path, title, headers, rows, *, step_number):
    """Write one ETABS-style sheet: table title, header, units, data.

    With `step_number`, a `Step Number` column (value 42) follows `Step Type`.
    """
    if step_number:
        at = headers.index("Step Type") + 1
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


JOINT_HEADERS = ["Story", "Label", "Unique Name", "Output Case", "Case Type", "Step Type"]


def _joint_displacements(tmp_path, layout):
    headers = JOINT_HEADERS + ["Ux", "Uy", "Uz", "Rx", "Ry", "Rz"]
    rows = [
        ["Base", 101, 101, "EQ_X", "NonStatic", "Max", 11.0, 22.0, -5.0, 0, 0, 0],
        ["Base", 101, 101, "EQ_X", "NonStatic", "Min", -12.0, -20.0, -33.0, 0, 0, 0],
    ]
    return _write_sheet(
        tmp_path / f"jd-{layout}.xlsx",
        "Joint Displacements",
        headers,
        rows,
        step_number=layout == "step_number",
    )


@pytest.mark.parametrize("layout", LAYOUTS)
def test_floor_displacements_read_ux_uy(tmp_path, layout):
    df, cases, stories = _joint_displacements(tmp_path, layout).get_floor_displacements()
    assert df["Ux"].tolist() == [11.0, -12.0]
    assert df["Uy"].tolist() == [22.0, -20.0]
    assert cases == ["EQ_X"] and stories == ["Base"]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_joint_displacement_envelopes(tmp_path, layout):
    df, _, joints = _joint_displacements(tmp_path, layout).get_joint_displacements()
    assert joints == ["101"]
    assert df["Max Disp X"].tolist() == [12.0]
    assert df["Max Disp Y"].tolist() == [22.0]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_foundation_uz_keeps_sign(tmp_path, layout):
    parser = _joint_displacements(tmp_path, layout)
    df, _, _ = parser.get_vertical_displacements(foundation_joints=["101"])
    assert df["Min Uz"].tolist() == [-33.0]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_joint_reaction_envelopes(tmp_path, layout):
    headers = JOINT_HEADERS + ["FX", "FY", "FZ", "MX", "MY", "MZ"]
    rows = [
        ["Base", 7, 7, "EQ_X", "NonStatic", "Max", 1.0, 2.0, 300.0, 0, 0, 0],
        ["Base", 7, 7, "EQ_X", "NonStatic", "Min", -1.0, -2.0, -150.0, 0, 0, 0],
    ]
    parser = _write_sheet(
        tmp_path / "jr.xlsx", "Joint Reactions", headers, rows, step_number=layout == "step_number"
    )
    df, _, joints = parser.get_joint_reactions()
    assert joints == ["7"]
    assert df["Max FZ"].tolist() == [300.0]
    assert df["Min FZ"].tolist() == [-150.0]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_joint_acceleration_envelopes(tmp_path, layout):
    headers = JOINT_HEADERS + ["UX", "UY", "UZ", "RX", "RY", "RZ"]
    rows = [
        ["L1", 5, 5, "EQ_X", "NonStatic", "Max", 4905.0, 981.0, 1.0, 0, 0, 0],
        ["L1", 5, 5, "EQ_X", "NonStatic", "Min", -9810.0, -490.5, -1.0, 0, 0, 0],
    ]
    parser = _write_sheet(
        tmp_path / "ja.xlsx",
        "Joint Accelerations - Absolute",
        headers,
        rows,
        step_number=layout == "step_number",
    )
    df, _, _ = parser.get_joint_accelerations()
    assert df["Max Accel X"].tolist() == [1.0]
    assert df["Max Accel Y"].tolist() == [0.1]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_joint_drift_envelopes(tmp_path, layout):
    # ETABS writes "Drift  X" with two spaces
    headers = JOINT_HEADERS + ["Disp X", "Disp Y", "Drift  X", "Drift Y"]
    rows = [
        ["L2", 9, 9, "EQ_X", "NonStatic", "Max", 3.0, 4.0, 0.002, 0.004],
        ["L2", 9, 9, "EQ_X", "NonStatic", "Min", -3.5, -4.5, -0.003, -0.001],
    ]
    parser = _write_sheet(
        tmp_path / "jdr.xlsx", "Joint Drifts", headers, rows, step_number=layout == "step_number"
    )
    df, _, _ = parser.get_joint_drifts()
    assert df["Max Drift X"].tolist() == [0.003]
    assert df["Max Drift Y"].tolist() == [0.004]


@pytest.mark.parametrize("layout", LAYOUTS)
def test_soil_pressure_minimum(tmp_path, layout):
    headers = [
        "Story",
        "Shell Object",
        "Unique Name",
        "Shell Element",
        "Joint",
        "Output Case",
        "Case Type",
        "Step Type",
        "Soil Pressure",
        "Global X",
        "Global Y",
        "Global Z",
    ]
    rows = [
        ["Base", "F1", 11, 1, 1, "EQ_X", "NonStatic", "Min", -80.0, 0, 0, 0],
        ["Base", "F1", 11, 1, 2, "EQ_X", "NonStatic", "Min", -95.0, 0, 0, 0],
        ["Base", "F1", 11, 1, 2, "EQ_X", "NonStatic", "Max", 1.0, 0, 0, 0],
    ]
    parser = _write_sheet(
        tmp_path / "sp.xlsx", "Soil Pressures", headers, rows, step_number=layout == "step_number"
    )
    df, cases, elements = parser.get_soil_pressures()
    assert df["Soil Pressure"].tolist() == [-95.0]
    assert cases == ["EQ_X"] and elements == [11]


def test_missing_field_of_present_sheet_raises(tmp_path):
    headers = JOINT_HEADERS + ["Ux", "Uy"]  # no Uz
    rows = [["Base", 1, 1, "EQ_X", "NonStatic", "Max", 1.0, 2.0]]
    parser = _write_sheet(
        tmp_path / "missing.xlsx", "Joint Displacements", headers, rows, step_number=False
    )
    with pytest.raises(ValueError, match="Joint Displacements.*'Uz'"):
        parser.get_joint_displacements()


def test_ambiguous_header_raises(tmp_path):
    headers = JOINT_HEADERS + ["Ux", "UX", "Uy", "Uz"]
    rows = [["Base", 1, 1, "EQ_X", "NonStatic", "Max", 1.0, 9.0, 2.0, 3.0]]
    parser = _write_sheet(
        tmp_path / "ambiguous.xlsx", "Joint Displacements", headers, rows, step_number=False
    )
    with pytest.raises(ValueError, match="Joint Displacements.*'Ux'.*more than one"):
        parser.get_floor_displacements()


def test_absent_sheet_returns_empty(tmp_path):
    parser = _write_sheet(tmp_path / "other.xlsx", "Other", ["A"], [[1]], step_number=False)
    for read in (
        parser.get_floor_displacements,
        parser.get_joint_displacements,
        parser.get_joint_reactions,
        parser.get_joint_accelerations,
        parser.get_joint_drifts,
    ):
        df, cases, names = read()
        assert df.empty and cases == [] and names == []
