"""Tests for the import preparation service and helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List


from processing.import_preparation import (
    ImportPreparationService,
    detect_conflicts,
    detect_existing_result_set_conflicts,
    get_existing_load_cases_by_task_for_result_set,
)
from processing.import_stats import ImportIssue


class StubParser:
    """Minimal Excel parser stub for prescan tests."""

    def __init__(self, sheet_data: Dict[str, List[str]]) -> None:
        self.sheet_data = sheet_data

    def get_available_sheets(self):
        return list(self.sheet_data.keys())

    def validate_sheet_exists(self, sheet_name: str) -> bool:
        return sheet_name in self.sheet_data

    def get_story_drifts(self):
        return None, self.sheet_data.get("Story Drifts", []), None

    def get_foundation_joints(self):
        return self.sheet_data.get("Fou", [])

    def get_floor_displacements(self):
        return None, self.sheet_data.get("Joint Displacements", []), None

    def get_load_cases_only(self, sheet_name: str):
        if sheet_name not in self.sheet_data:
            return None
        return self.sheet_data.get(sheet_name, [])


class StubParserFactory:
    """Factory that returns StubParser instances based on file name."""

    def __init__(self, mapping: Dict[str, Dict[str, List[str]]]) -> None:
        self.mapping = mapping

    def __call__(self, path: Path) -> StubParser:
        return StubParser(self.mapping[path.name])


def test_prescan_merges_foundation_joints() -> None:
    files = [Path("file1.xlsx"), Path("file2.xlsx")]
    parser_data = {
        "file1.xlsx": {
            "Story Drifts": ["DES_X"],
            "Fou": ["J1", "J2"],
        },
        "file2.xlsx": {
            "Story Drifts": ["MCE_X"],
            "Fou": ["J2", "J3"],
        },
    }
    service = ImportPreparationService(
        target_sheets={"Story Drifts": ["Story Drifts"]},
        parser_factory=StubParserFactory(parser_data),
    )

    result = service.prescan_files(files, result_types=None, progress_callback=None)

    assert list(result.file_load_cases.keys()) == ["file1.xlsx", "file2.xlsx"]
    assert result.file_load_cases["file1.xlsx"]["Story Drifts"] == ["DES_X"]
    assert result.foundation_joints == ["J1", "J2", "J3"]
    summary = result.file_summaries["file1.xlsx"]
    assert summary.available_sheets == {"Story Drifts", "Fou"}
    assert summary.foundation_joints == ["J1", "J2"]


def test_prescan_includes_vertical_displacements_when_requested() -> None:
    files = [Path("file.xlsx")]
    parser_data = {
        "file.xlsx": {
            "Joint Displacements": ["VDES_X", "VDES_Y"],
        }
    }
    service = ImportPreparationService(
        target_sheets={"Story Drifts": ["Story Drifts"]},  # not requested
        parser_factory=StubParserFactory(parser_data),
    )

    result = service.prescan_files(
        files,
        result_types={"vertical displacements"},
        progress_callback=None,
    )

    assert "Vertical Displacements" in result.file_load_cases["file.xlsx"]
    assert result.file_load_cases["file.xlsx"]["Vertical Displacements"] == ["VDES_X", "VDES_Y"]
    assert "file.xlsx" in result.file_summaries
    assert "Joint Displacements" in result.file_summaries["file.xlsx"].available_sheets


def test_prescan_records_summary_even_without_target_sheets() -> None:
    files = [Path("file.xlsx")]
    parser_data = {
        "file.xlsx": {
            "Fou": ["J1"],
            "Random Sheet": ["LC1"],
        }
    }

    service = ImportPreparationService(
        target_sheets={"Story Drifts": ["Story Drifts"]},
        parser_factory=StubParserFactory(parser_data),
    )

    result = service.prescan_files(files, result_types=None, progress_callback=None)

    assert "file.xlsx" not in result.file_load_cases
    assert "file.xlsx" in result.file_summaries
    summary = result.file_summaries["file.xlsx"]
    assert summary.available_sheets == {"Fou", "Random Sheet"}
    assert summary.foundation_joints == ["J1"]


class BrokenSheetParser(StubParser):
    """Reads "Story Drifts" and fails on "Story Forces" with a long, specific message."""

    MESSAGE = (
        "Sheet 'Story Forces' in forces.xlsx: column 'Output Case' not found; header row is "
        "['Story', 'Case', 'Location', 'VX', 'VY']"
    )

    def get_load_cases_only(self, sheet_name: str):
        if sheet_name == "Story Forces":
            raise ValueError(self.MESSAGE)
        return super().get_load_cases_only(sheet_name)


def test_prescan_keeps_every_sheet_error_in_full() -> None:
    files = [Path("forces.xlsx"), Path("other.xlsx")]
    sheets = {"Story Drifts": ["DES_X"], "Story Forces": ["DES_X"], "Program Control": []}
    service = ImportPreparationService(
        target_sheets={"Story Drifts": ["Story Drifts"], "Story Forces": ["Story Forces"]},
        parser_factory=lambda path: BrokenSheetParser(sheets),
    )
    progress = []

    result = service.prescan_files(
        files, result_types=None, progress_callback=lambda message, *_: progress.append(message)
    )

    assert result.errors == [
        ImportIssue("forces.xlsx", "Story Forces", BrokenSheetParser.MESSAGE),
        ImportIssue("other.xlsx", "Story Forces", BrokenSheetParser.MESSAGE),
    ]
    assert progress.count(f"  ✗ Story Forces: {BrokenSheetParser.MESSAGE}") == 2
    # The readable sheet still counts; the broken one contributes no load cases
    assert result.file_load_cases["forces.xlsx"] == {"Story Drifts": ["DES_X"]}


def test_prescan_records_a_workbook_it_cannot_open_in_full() -> None:
    def factory(path):
        if path.name == "locked.xlsx":
            raise PermissionError("[Errno 13] Permission denied: 'locked.xlsx'")
        return StubParser({"Story Drifts": ["DES_X"]})

    service = ImportPreparationService({"Story Drifts": ["Story Drifts"]}, parser_factory=factory)

    result = service.prescan_files([Path("good.xlsx"), Path("locked.xlsx")])

    assert result.errors == [
        ImportIssue("locked.xlsx", None, "[Errno 13] Permission denied: 'locked.xlsx'")
    ]
    assert "locked.xlsx" not in result.file_summaries


def test_prescan_lists_the_sheets_no_importer_reads() -> None:
    sheets = {"Story Drifts": ["DES_X"], "Story Accelerations": ["DES_X"], "FOU": ["J1"]}
    service = ImportPreparationService(
        {"Story Drifts": ["Story Drifts"]}, parser_factory=lambda path: StubParser(sheets)
    )

    result = service.prescan_files([Path("global.xlsx")])

    summary = result.file_summaries["global.xlsx"]
    assert summary.unrecognised_sheets == ["Story Accelerations"]
    assert summary.recognised_sheets == ["FOU", "Story Drifts"]


def test_detect_conflicts_flags_duplicate_load_cases() -> None:
    file_load_cases = {
        "file1.xlsx": {"Story Drifts": ["DES_X", "MCE_X"]},
        "file2.xlsx": {"Story Drifts": ["DES_X"]},
    }
    conflicts = detect_conflicts(file_load_cases, {"DES_X"})
    assert conflicts == {"DES_X": {"Story Drifts": ["file1.xlsx", "file2.xlsx"]}}


def test_get_existing_load_cases_by_task_groups_cache_result_types(
    db_session, sample_project, sample_result_set, sample_stories
) -> None:
    from database.models import GlobalResultsCache, ElementResultsCache, Element

    story = sample_stories[0]
    quad = Element(project_id=sample_project.id, name="Q1", element_type="Quad")
    db_session.add(quad)
    db_session.flush()
    db_session.add_all(
        [
            GlobalResultsCache(
                project_id=sample_project.id,
                result_set_id=sample_result_set.id,
                result_type="Drifts",
                story_id=story.id,
                results_matrix={"LC1_X": 0.1},
                story_sort_order=story.sort_order,
            ),
            ElementResultsCache(
                project_id=sample_project.id,
                result_set_id=sample_result_set.id,
                result_type="QuadRotations_Pier",
                element_id=quad.id,
                story_id=story.id,
                results_matrix={"LC2": 0.002},
                story_sort_order=story.sort_order,
            ),
        ]
    )
    db_session.commit()

    existing = get_existing_load_cases_by_task_for_result_set(
        db_session, sample_project.id, sample_result_set.id
    )

    assert existing["Story Drifts"] == {"LC1"}
    assert existing["Quad Rotations"] == {"LC2"}


def test_detect_existing_result_set_conflicts_no_project_returns_empty() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.base import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        assert detect_existing_result_set_conflicts(session, "missing", "DES", {"LC1"}) == {}
    finally:
        session.close()
        engine.dispose()


def test_detect_existing_result_set_conflicts_finds_cached_load_cases() -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from database.base import Base
    import database.models as models

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        project = models.Project(name="P1")
        session.add(project)
        session.commit()

        result_set = models.ResultSet(project_id=project.id, name="DES")
        session.add(result_set)
        session.commit()

        story = models.Story(project_id=project.id, name="S1", sort_order=1)
        session.add(story)
        session.commit()

        session.add(
            models.GlobalResultsCache(
                project_id=project.id,
                result_set_id=result_set.id,
                result_type="Drifts",
                story_id=story.id,
                results_matrix={"LC1": 0.1, "LC2": 0.2},
            )
        )
        session.commit()

        # Without a prescan, all tasks with existing data are checked.
        conflicts = detect_existing_result_set_conflicts(session, "P1", "DES", {"LC1", "LC9"})
        assert "LC1" in conflicts
        assert "LC9" not in conflicts
    finally:
        session.close()
        engine.dispose()


def test_existing_load_cases_strip_the_direction_of_global_cache_keys(
    db_session, sample_project, sample_result_set
) -> None:
    """Story caches key by f"{case}_{direction}"; element caches by the case alone."""
    from database.models import ElementResultsCache, GlobalResultsCache, Story
    from processing.import_preparation import get_existing_load_cases_by_task_for_result_set

    story = Story(project_id=sample_project.id, name="L1", sort_order=0)
    db_session.add(story)
    db_session.flush()
    ids = {"project_id": sample_project.id, "result_set_id": sample_result_set.id}
    db_session.add_all(
        [
            GlobalResultsCache(
                **ids,
                result_type="Drifts",
                story_id=story.id,
                results_matrix={"MCE_X_01_X": 0.1, "MCE_X_01_Y": 0.2, "TH01_X": 0.3},
            ),
            GlobalResultsCache(
                **ids, result_type="Accelerations", story_id=story.id, results_matrix={"TH02_UX": 1}
            ),
            ElementResultsCache(
                **ids,
                result_type="WallShears_V2",
                element_id=1,
                story_id=story.id,
                results_matrix={"TH_03": 5.0},
            ),
        ]
    )
    db_session.flush()

    existing = get_existing_load_cases_by_task_for_result_set(
        db_session, sample_project.id, sample_result_set.id
    )

    assert existing["Story Drifts"] == {"MCE_X_01", "TH01"}
    assert existing["Story Accelerations"] == {"TH02"}
    assert existing["Pier Forces"] == {"TH_03"}
