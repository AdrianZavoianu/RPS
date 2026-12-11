"""Structured logging helpers for import pipeline."""

from __future__ import annotations

import logging
from typing import Iterable, Mapping, Optional

from .import_stats import FolderImportResult


def log_import_start(
    *,
    logger: logging.Logger,
    project_name: str,
    result_set_name: str,
    file_name: str,
    result_types: Optional[Iterable[str]],
) -> None:
    logger.info(
        "Structured import started",
        extra={
            "event": "import.start",
            "project": project_name,
            "result_set": result_set_name,
            "file": file_name,
            "result_types": list(result_types) if result_types else None,
        },
    )


def log_import_failure(
    *,
    logger: logging.Logger,
    project_name: str,
    result_set_name: str,
    file_name: str,
    error: Exception,
) -> None:
    logger.exception(
        "Import failed",
        extra={
            "event": "import.failure",
            "project": project_name,
            "result_set": result_set_name,
            "file": file_name,
            "error": str(error),
        },
    )


def log_phase_timings(
    *,
    logger: logging.Logger,
    project_name: str,
    result_set_name: str,
    file_name: str,
    phase_timings: Iterable[Mapping[str, object]],
) -> None:
    for entry in phase_timings:
        logger.debug(
            "Phase timing",
            extra={
                "event": "import.phase",
                "project": project_name,
                "result_set": result_set_name,
                "file": file_name,
                **entry,
            },
        )


def log_import_complete(
    *,
    logger: logging.Logger,
    project_name: str,
    result_set_name: str,
    file_name: str,
    stats: Mapping[str, object],
) -> None:
    """Log one workbook's import with every count it reports."""
    logger.info(
        "Structured import finished",
        extra={
            "event": "import.complete",
            "project": project_name,
            "result_set": result_set_name,
            "file": file_name,
            "counts": {
                key: value
                for key, value in stats.items()
                if isinstance(value, int)
                and not isinstance(value, bool)
                and key not in ("project_id", "result_set_id")
            },
            "errors": list(stats.get("errors") or []),
        },
    )


def log_folder_import_complete(
    *,
    logger: logging.Logger,
    project_name: str,
    result_set_name: str,
    folder: str,
    result: FolderImportResult,
) -> None:
    """Log a folder import's outcome: every count, each skipped workbook and each error."""
    logger.info(
        "Folder import finished",
        extra={
            "event": "import.folder.outcome",
            "project": project_name,
            "result_set": result_set_name,
            "folder": folder,
            "outcome": result.outcome.value,
            "project_id": result.project_id,
            "result_set_id": result.result_set_id,
            "files_processed": result.files_processed,
            "files_total": result.files_total,
            "project_load_cases": result.project_load_cases,
            "project_stories": result.project_stories,
            "counts": dict(result.record_counts),
            "skipped": [
                {"file": skip.file, "reason": skip.reason.value, "sheets": list(skip.sheets)}
                for skip in result.skipped
            ],
            "unrecognised_sheets": dict(result.unrecognised_sheets),
            "errors": [
                {"file": issue.file, "sheet": issue.sheet, "message": issue.message}
                for issue in result.errors
            ],
        },
    )
