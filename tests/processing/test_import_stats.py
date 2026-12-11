"""A folder import's result sums record counts and never identifiers."""

from __future__ import annotations

import pytest

from processing.import_stats import FolderImportResult, ImportIssue, ImportOutcome


def _workbook_stats(**counts):
    """DataImporter stats of one workbook written into project 7, result set 3."""
    return {
        "project": "Tower",
        "project_id": 7,
        "result_set_id": 3,
        "load_cases": 2,
        "stories": 4,
        "columns": 5,
        "errors": [],
        "phase_timings": [{"phase": "story_drifts", "duration": 0.1}],
        **counts,
    }


def test_identifiers_are_kept_and_record_counts_summed():
    result = FolderImportResult(files_total=3)

    result.add_workbook("A.xlsx", _workbook_stats(drifts=10, column_forces=6))
    result.add_workbook("B.xlsx", _workbook_stats(drifts=5, joint_reactions=9))

    assert (result.project, result.project_id, result.result_set_id) == ("Tower", 7, 3)
    assert result.record_counts == {"drifts": 15, "column_forces": 6, "joint_reactions": 9}
    assert result.files_processed == 2
    assert len(result.phase_timings) == 2


def test_a_workbook_in_another_result_set_is_refused():
    result = FolderImportResult(files_total=2)
    result.add_workbook("A.xlsx", _workbook_stats())

    with pytest.raises(ValueError, match="B.xlsx imported into result_set_id 4, not 3"):
        result.add_workbook("B.xlsx", {**_workbook_stats(), "result_set_id": 4})


def test_workbook_errors_keep_their_file_and_full_message():
    result = FolderImportResult(files_total=1)
    message = "Story Drifts: column 'Drift' not found in sheet header " + "x" * 200

    result.add_workbook("A.xlsx", _workbook_stats(errors=[message]))

    assert result.errors == [ImportIssue("A.xlsx", None, message)]


def test_outcome_distinguishes_success_errors_and_nothing_imported():
    nothing = FolderImportResult(files_total=2)
    assert nothing.outcome is ImportOutcome.NOTHING_IMPORTED
    nothing.errors.append(ImportIssue("A.xlsx", None, "boom"))
    assert nothing.outcome is ImportOutcome.NOTHING_IMPORTED

    completed = FolderImportResult(files_total=1)
    completed.add_workbook("A.xlsx", _workbook_stats(drifts=1))
    assert completed.outcome is ImportOutcome.COMPLETED

    completed.errors.append(ImportIssue("B.xlsx", "Story Forces", "boom"))
    assert completed.outcome is ImportOutcome.COMPLETED_WITH_ERRORS
