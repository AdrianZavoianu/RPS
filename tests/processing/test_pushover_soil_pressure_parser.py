"""Tests for pushover soil pressure parsing."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from processing.pushover.pushover_soil_pressure_parser import PushoverSoilPressureParser


def _soil_sheet_df(rows) -> pd.DataFrame:
    return pd.DataFrame(
        rows,
        columns=[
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
        ],
    )


def _parser_with_sheet(
    df: pd.DataFrame,
    sheet_names=("Soil Pressures",),
) -> PushoverSoilPressureParser:
    excel_stub = SimpleNamespace(sheet_names=list(sheet_names))
    with patch("processing.pushover.pushover_base_parser.pd.ExcelFile", return_value=excel_stub):
        parser = PushoverSoilPressureParser(Path("soil_pressures.xlsx"))
    parser._sheet_cache[("Soil Pressures", 1, True)] = df
    return parser


def test_missing_soil_pressures_sheet_returns_empty_directions():
    excel_stub = SimpleNamespace(sheet_names=["Story Drifts"])
    with patch("processing.pushover.pushover_base_parser.pd.ExcelFile", return_value=excel_stub):
        parser = PushoverSoilPressureParser(Path("other.xlsx"))
    assert parser.get_available_directions() == []
    assert parser.get_output_cases("X") == []
    assert parser.get_foundation_elements() == []


def test_available_directions_detects_x_and_y():
    df = _soil_sheet_df(
        [
            ("Base", "F1", "101", "1", "1", "Push_X+", "Nonlinear Static", "Min", -50.0, 0, 0, 0),
            ("Base", "F1", "101", "1", "1", "Push_Y+", "Nonlinear Static", "Min", -40.0, 0, 0, 0),
        ]
    )
    parser = _parser_with_sheet(df)
    assert parser.get_available_directions() == ["X", "Y"]
    assert parser.get_output_cases("X") == ["Push_X+"]
    assert parser.get_output_cases("Y") == ["Push_Y+"]


def test_min_step_type_takes_minimum_pressure_and_discards_max():
    df = _soil_sheet_df(
        [
            ("Base", "F1", "101", "1", "1", "Push_X+", "Nonlinear Static", "Max", -10.0, 0, 0, 0),
            ("Base", "F1", "101", "1", "1", "Push_X+", "Nonlinear Static", "Min", -80.0, 0, 0, 0),
            ("Base", "F1", "101", "1", "2", "Push_X+", "Nonlinear Static", "Min", -60.0, 0, 0, 0),
        ]
    )
    parser = _parser_with_sheet(df)
    results = parser.parse("X")
    assert results.soil_pressures is not None
    # Minimum across joints for the element should be -80.0
    val = results.soil_pressures.loc[0, "Push_X+"]
    assert val == -80.0
