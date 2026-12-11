"""A folder import reports what it wrote: the real ids (never a per-workbook sum), the
workbooks it skipped with the reason, and the sheets no importer reads."""

from __future__ import annotations

import shutil
from pathlib import Path

from openpyxl import Workbook, load_workbook

from database.models import Project, ResultSet
from processing.folder_importer import EnhancedFolderImporter
from processing.import_preparation import ImportPreparationService
from processing.import_stats import ImportIssue, ImportOutcome, SkippedWorkbook, SkipReason
from processing.import_tasks import TARGET_SHEETS
from services.project_service import ensure_project_context
from tests.integration.test_folder_import_transaction import _write_drifts

RESOURCES = Path(__file__).resolve().parents[1] / "resources" / "nltha"
JOINT_RESULTS = "joint_results_trimmed.xlsx"  # Joint Drifts + Joint Accelerations, TH01/TH02


def _folder(tmp_path, name, drift_workbooks=(), tracked=()):
    """A folder of Story Drifts workbooks (ETABS layout) plus copies of tracked workbooks."""
    folder = tmp_path / name
    folder.mkdir()
    for file_name in drift_workbooks:
        _write_drifts(folder / file_name, {"TH01": 0.001, "TH02": 0.002})
    for workbook in tracked:
        shutil.copy(RESOURCES / workbook, folder / workbook)
    return folder


def _import(context, folder):
    return EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context.name,
        result_set_name="DES",
        session_factory=context.session_factory(),
    ).import_all()


def _add_sheet(path, title):
    """Add a sheet with a header row only (the content no importer reads)."""
    workbook = load_workbook(path)
    workbook.create_sheet(title).append(["TABLE:  " + title])
    workbook.save(path)
    workbook.close()


def test_skipped_and_unread_sheets_are_reported(isolated_application_storage, tmp_path):
    """The 160 folder case: a workbook with only "Joint DisplacementsG" and an ignored
    "Story Accelerations" sheet next to the imported Story Drifts."""
    isolated_application_storage("skips")
    context = ensure_project_context("Skips")
    folder = _folder(tmp_path, "workbooks", drift_workbooks=["Global.xlsx"])
    _add_sheet(folder / "Global.xlsx", "Story Accelerations")
    joints = Workbook()
    joints.active.title = "Joint DisplacementsG"
    joints.create_sheet("Program Control")
    joints.save(folder / "Joints.xlsx")
    joints.close()

    result = _import(context, folder)

    assert result.outcome is ImportOutcome.COMPLETED
    assert result.files_processed == 1 and result.files_total == 2
    assert result.skipped == [
        SkippedWorkbook(
            "Joints.xlsx",
            SkipReason.NO_RECOGNISED_SHEET,
            ("Joint DisplacementsG", "Program Control"),
        )
    ]
    assert result.unrecognised_sheets == {"Global.xlsx": ["Story Accelerations"]}
    assert {key: value for key, value in result.record_counts.items() if value} == {"drifts": 8}
    assert result.errors == []


def test_prescan_errors_and_unselected_workbooks_reach_the_result(
    isolated_application_storage, tmp_path
):
    """A sheet the prescan could not read is an error of the import; a workbook whose load
    cases were all unticked is skipped with that reason."""
    isolated_application_storage("prescan")
    context = ensure_project_context("Prescan")
    folder = _folder(tmp_path, "workbooks", tracked=[JOINT_RESULTS])
    _write_drifts(folder / "Other.xlsx", {"OTHER": 0.001})
    prescan = ImportPreparationService(TARGET_SHEETS).prescan_folder(folder)
    broken = ImportIssue(JOINT_RESULTS, "Story Forces", "column 'Output Case' not found")
    prescan.errors.append(broken)

    result = EnhancedFolderImporter(
        folder_path=str(folder),
        project_name=context.name,
        result_set_name="DES",
        session_factory=context.session_factory(),
        prescan_result=prescan,
        selected_load_cases={"TH01", "TH02"},
    ).import_all()

    assert result.outcome is ImportOutcome.COMPLETED_WITH_ERRORS
    assert result.errors == [broken]
    assert result.skipped == [SkippedWorkbook("Other.xlsx", SkipReason.NO_SELECTED_LOAD_CASES)]
    assert result.files_processed == 1


def test_two_workbook_import_reports_the_real_ids(isolated_application_storage, tmp_path):
    isolated_application_storage("ids")
    context = ensure_project_context("Two Workbooks")
    folder = _folder(tmp_path, "two", drift_workbooks=["Global.xlsx"], tracked=[JOINT_RESULTS])

    stats = _import(context, folder)

    with context.session() as session:
        (project,) = session.query(Project).all()
        (result_set,) = session.query(ResultSet).all()
        project_id, result_set_id = project.id, result_set.id
    assert stats.files_processed == 2
    assert stats.result_set_id == result_set_id
    assert stats.project_id == project_id
