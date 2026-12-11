"""The pushover folder scan: a workbook that is not of a kind is quiet, a broken one is reported."""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from processing.pushover.pushover_folder import scan_pushover_folder


def _write(path, sheets):
    """Write ETABS-style sheets: a title row, the header row, then a units row and the data."""
    with pd.ExcelWriter(path) as writer:
        for name, (header, rows) in sheets.items():
            table = [[f"TABLE: {name}"] + [None] * (len(header) - 1), header]
            table += [["-"] * len(header)] + rows
            pd.DataFrame(table).to_excel(writer, sheet_name=name, header=False, index=False)
    return path


SOIL = (
    ["Output Case", "Soil Pressure"],
    [["Push_X+", 1.0], ["Push_Y+", 2.0]],
)


def test_a_workbook_of_another_kind_scans_quietly(tmp_path, caplog):
    soil = _write(tmp_path / "soil.xlsx", {"Soil Pressures": SOIL})
    # A time-history workbook: Story Drifts whose cases name no pushover direction
    _write(
        tmp_path / "th.xlsx",
        {"Story Drifts": (["Story", "Output Case", "Drift"], [["L1", "TH01", 0.1]])},
    )

    with caplog.at_level(logging.WARNING, logger="processing.pushover.pushover_folder"):
        result = scan_pushover_folder(tmp_path)

    assert result["soil_pressure_files"] == [soil]
    assert result["global_files"] == []
    assert result["scan_errors"] == []
    assert caplog.records == []


def test_a_malformed_sheet_is_reported_with_file_sheet_and_message(tmp_path, caplog):
    soil = _write(tmp_path / "soil.xlsx", {"Soil Pressures": SOIL})
    # A Pier Forces sheet with pushover cases but no Pier column cannot list its piers
    _write(
        tmp_path / "walls.xlsx",
        {"Pier Forces": (["Story", "Output Case", "V2"], [["L1", "Push_X+", 5.0]])},
    )

    with caplog.at_level(logging.WARNING, logger="processing.pushover.pushover_folder"):
        result = scan_pushover_folder(tmp_path)

    assert result["soil_pressure_files"] == [soil]
    assert result["wall_files"] == []
    assert result["piers"] == []
    [error] = result["scan_errors"]
    assert error.startswith("walls.xlsx, sheet 'Pier Forces' (wall results): KeyError")
    assert "Pier" in error
    [record] = caplog.records
    assert record.levelno == logging.WARNING and "walls.xlsx" in record.getMessage()


def test_scan_failures_are_named_when_nothing_was_found(tmp_path):
    _write(
        tmp_path / "walls.xlsx",
        {"Pier Forces": (["Story", "Output Case", "V2"], [["L1", "Push_X+", 5.0]])},
    )

    with pytest.raises(ValueError, match="walls.xlsx, sheet 'Pier Forces'"):
        scan_pushover_folder(tmp_path)
