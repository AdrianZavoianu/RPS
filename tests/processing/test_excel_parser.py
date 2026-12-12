"""Tests for Excel parser."""

import pytest
from pathlib import Path
from processing.excel_parser import ExcelParser

SAMPLE = Path(__file__).resolve().parents[1] / "resources" / "nltha" / "sample_des.xlsx"


def test_excel_parser_init():
    """Test ExcelParser initialization with non-existent file."""
    with pytest.raises(FileNotFoundError):
        ExcelParser("nonexistent.xlsx")


def test_get_available_sheets():
    """Sheets come back in workbook order."""
    parser = ExcelParser(str(SAMPLE))

    assert parser.get_available_sheets() == ["Story Drifts", "Story Forces", "Pier Forces"]


def test_validate_sheet_exists():
    """Test sheet validation."""
    parser = ExcelParser(str(SAMPLE))

    assert parser.validate_sheet_exists("Story Drifts") is True
    assert parser.validate_sheet_exists("NonExistentSheet12345") is False
