"""Pushover parsers return None only for an absent sheet; a broken sheet raises (plan R5)."""

from dataclasses import fields

import openpyxl
import pytest

from processing.pushover.pushover_brace_parser import PushoverBraceParser
from processing.pushover.pushover_column_parser import PushoverColumnParser
from processing.pushover.pushover_column_shear_parser import PushoverColumnShearParser
from processing.pushover.pushover_global_parser import PushoverGlobalParser
from processing.pushover.pushover_joint_parser import PushoverJointParser
from processing.pushover.pushover_joint_reactions_parser import PushoverJointReactionsParser
from processing.pushover.pushover_soil_pressure_parser import PushoverSoilPressureParser
from processing.pushover.pushover_vert_displacement_parser import PushoverVertDisplacementParser
from processing.pushover.pushover_wall_parser import PushoverWallParser

PARSERS = [
    PushoverBraceParser,
    PushoverColumnParser,
    PushoverColumnShearParser,
    PushoverGlobalParser,
    PushoverJointParser,
    PushoverJointReactionsParser,
    PushoverSoilPressureParser,
    PushoverVertDisplacementParser,
    PushoverWallParser,
]


def _workbook(path, sheets):
    """ETABS layout: a title row, a header row, a units row, then data."""
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, header in sheets.items():
        sheet = book.create_sheet(name)
        sheet.append([f"TABLE:  {name}"])
        sheet.append(header)
        sheet.append([""] * len(header))
        sheet.append(["L1", "Push_X+", 1.0][: len(header)])
    book.save(path)
    return path


def _results(parser):
    result = parser.parse("X")
    return {f.name: getattr(result, f.name) for f in fields(result) if f.name != "direction"}


@pytest.mark.parametrize("parser_class", PARSERS, ids=lambda cls: cls.__name__)
def test_absent_sheets_give_none(tmp_path, parser_class):
    path = _workbook(tmp_path / "other.xlsx", {"Other": ["Story", "Output Case", "Value"]})

    assert set(_results(parser_class(path)).values()) == {None}


@pytest.mark.parametrize("parser_class", PARSERS, ids=lambda cls: cls.__name__)
def test_unreadable_sheet_raises_with_its_name(tmp_path, parser_class):
    sheet = parser_class.PRIMARY_SHEET
    path = _workbook(tmp_path / "broken.xlsx", {sheet: ["Story", "Output Case", "Unexpected"]})

    with pytest.raises(ValueError, match=f"broken.xlsx, sheet '{sheet}'"):
        parser_class(path).parse("X")


def test_global_import_keeps_no_rows_of_a_workbook_that_fails(db_session, sample_project):
    """A workbook whose Y parse fails must not leave its X rows behind."""
    from pathlib import Path

    from database.models import ResultSet, StoryDrift
    from processing.pushover.pushover_global_importer import PushoverGlobalImporter

    workbook = Path(__file__).resolve().parents[1] / "resources" / "pushover" / "push_trimmed.xlsx"
    parse_direction = PushoverGlobalParser._parse_direction

    def failing_y(self, direction):
        if direction == "Y":
            raise ValueError("unreadable Y")
        return parse_direction(self, direction)

    db_session.add(ResultSet(project_id=sample_project.id, name="DES", analysis_type="Pushover"))
    db_session.commit()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(PushoverGlobalParser, "_parse_direction", failing_y)
        stats = PushoverGlobalImporter(
            sample_project.id,
            db_session,
            workbook.parent,
            "DES",
            [workbook],
            ["Push Modal X"],
            ["Push Modal Y"],
        ).import_all()

    assert stats["errors"] == [f"Failed to import {workbook.name}: unreadable Y"]
    assert db_session.query(StoryDrift).count() == 0
