"""Coverage for structured import logging helpers."""

import logging

from processing.import_logging import (
    log_folder_import_complete,
    log_import_complete,
    log_import_failure,
    log_phase_timings,
    log_import_start,
)
from processing.import_stats import FolderImportResult, ImportIssue, SkippedWorkbook, SkipReason


def test_log_import_start_sets_context(caplog):
    logger = logging.getLogger("rps.import.logging.start")
    with caplog.at_level(logging.INFO, logger=logger.name):
        log_import_start(
            logger=logger,
            project_name="Tower",
            result_set_name="DES",
            file_name="file.xlsx",
            result_types=["Drifts"],
        )

    record = caplog.records[-1]
    assert record.project == "Tower"
    assert record.result_set == "DES"
    assert record.file == "file.xlsx"
    assert record.event == "import.start"


def test_log_import_complete_records_every_count_and_error(caplog):
    logger = logging.getLogger("rps.import.logging.complete")
    stats = {
        "project": "Tower",
        "project_id": 1,
        "result_set_id": 3,
        "drifts": 2,
        "accelerations": 0,
        "joint_reactions": 7,
        "beam_rotations": 5,
        "load_cases": 1,
        "stories": 2,
        "errors": ["Story Drifts: column 'Drift' missing"],
    }

    with caplog.at_level(logging.INFO, logger=logger.name):
        log_import_complete(
            logger=logger,
            project_name="Tower",
            result_set_name="DES",
            file_name="file.xlsx",
            stats=stats,
        )

    record = caplog.records[-1]
    assert record.event == "import.complete"
    assert record.errors == ["Story Drifts: column 'Drift' missing"]
    assert record.counts == {
        "drifts": 2,
        "accelerations": 0,
        "joint_reactions": 7,
        "beam_rotations": 5,
        "load_cases": 1,
        "stories": 2,
    }


def test_log_folder_import_complete_records_outcome_skips_and_errors(caplog):
    logger = logging.getLogger("rps.import.logging.folder")
    result = FolderImportResult(
        files_total=3,
        project="Tower",
        project_id=1,
        result_set_id=2,
        files_processed=1,
        record_counts={"drifts": 4, "joint_reactions": 9},
        skipped=[SkippedWorkbook("J.xlsx", SkipReason.NO_RECOGNISED_SHEET, ("Joint X",))],
        unrecognised_sheets={"G.xlsx": ["Story Accelerations"]},
        errors=[ImportIssue("B.xlsx", "Story Drifts", "column 'Drift' missing")],
    )

    with caplog.at_level(logging.INFO, logger=logger.name):
        log_folder_import_complete(
            logger=logger,
            project_name="Tower",
            result_set_name="DES",
            folder="C:/data",
            result=result,
        )

    record = caplog.records[-1]
    assert record.levelno == logging.INFO
    assert record.outcome == "completed_with_errors"
    assert record.result_set_id == 2
    assert record.counts == {"drifts": 4, "joint_reactions": 9}
    assert record.skipped == [
        {"file": "J.xlsx", "reason": "no_recognised_sheet", "sheets": ["Joint X"]}
    ]
    assert record.unrecognised_sheets == {"G.xlsx": ["Story Accelerations"]}
    assert record.errors == [
        {"file": "B.xlsx", "sheet": "Story Drifts", "message": "column 'Drift' missing"}
    ]


def test_log_phase_timings_emits_debug(caplog):
    logger = logging.getLogger("rps.import.logging.phase")
    phases = [{"phase": "story_drifts", "duration_ms": 12}]

    with caplog.at_level(logging.DEBUG, logger=logger.name):
        log_phase_timings(
            logger=logger,
            project_name="Tower",
            result_set_name="DES",
            file_name="file.xlsx",
            phase_timings=phases,
        )

    assert any(rec.event == "import.phase" for rec in caplog.records)


def test_log_import_failure_records_exception(caplog):
    logger = logging.getLogger("rps.import.logging.failure")
    with caplog.at_level(logging.ERROR, logger=logger.name):
        log_import_failure(
            logger=logger,
            project_name="Tower",
            result_set_name="DES",
            file_name="file.xlsx",
            error=RuntimeError("boom"),
        )

    record = caplog.records[-1]
    assert record.event == "import.failure"
    assert "boom" in record.error
