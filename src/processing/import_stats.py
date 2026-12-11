"""Typed outcome of a folder import: what was written, what was skipped and why, what failed.

The facts live here; the folder import dialog turns them into text.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Tuple

# Keys of a workbook's DataImporter stats that are not record counts. Identifiers are read,
# never summed. The workbook's load case, story and element counts are dropped: the tasks of
# one workbook report the same elements again (a column's forces and its rotations), so their
# sum over tasks and workbooks counts elements twice. The project's load case and story totals
# are read from the database after the import instead.
# TODO: drop these name sets once DataImporter returns a typed per-workbook result.
_IDENTIFIER_KEYS = ("project", "project_id", "result_set_id")
_NOT_RECORD_KEYS = frozenset(
    (
        *_IDENTIFIER_KEYS,
        "errors",
        "phase_timings",
        "load_cases",
        "stories",
        "piers",
        "columns",
        "beams",
        "walls",
        "braces",
    )
)


class ImportOutcome(Enum):
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    NOTHING_IMPORTED = "nothing_imported"


@dataclass(frozen=True)
class ImportIssue:
    """One failure in full: the workbook, the sheet when known, and the message."""

    file: str
    sheet: Optional[str]
    message: str


class SkipReason(Enum):
    UNREADABLE = "unreadable"  # the prescan could not open the workbook; its issue is in errors
    NO_RECOGNISED_SHEET = "no_recognised_sheet"  # no sheet any importer reads
    NO_LOAD_CASES = "no_load_cases"  # recognised sheets, but no load case was read from them
    NO_SELECTED_LOAD_CASES = "no_selected_load_cases"  # all its load cases unticked or taken


@dataclass(frozen=True)
class SkippedWorkbook:
    """A workbook the import did not read, with the reason and the sheets it holds."""

    file: str
    reason: SkipReason
    sheets: Tuple[str, ...] = ()


@dataclass
class FolderImportResult:
    """What a folder import wrote into which project and result set, and what it did not."""

    files_total: int
    project: Optional[str] = None
    project_id: Optional[int] = None
    result_set_id: Optional[int] = None
    files_processed: int = 0
    project_load_cases: int = 0  # totals in the project after the import
    project_stories: int = 0
    record_counts: Dict[str, int] = field(default_factory=dict)  # summed over workbooks
    skipped: List[SkippedWorkbook] = field(default_factory=list)
    # Imported workbook -> its sheets that no importer reads
    unrecognised_sheets: Dict[str, List[str]] = field(default_factory=dict)
    errors: List[ImportIssue] = field(default_factory=list)
    phase_timings: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def outcome(self) -> ImportOutcome:
        if self.files_processed == 0:
            return ImportOutcome.NOTHING_IMPORTED
        if self.errors:
            return ImportOutcome.COMPLETED_WITH_ERRORS
        return ImportOutcome.COMPLETED

    def add_workbook(self, file_name: str, stats: Mapping[str, Any]) -> None:
        """Merge one imported workbook's DataImporter stats.

        Every workbook of a folder writes into the same project and result set, so a
        workbook naming a different one is a defect, not something to sum or overwrite.
        """
        for key in _IDENTIFIER_KEYS:
            value = stats[key]
            current = getattr(self, key)
            if current is not None and current != value:
                raise ValueError(f"{file_name} imported into {key} {value!r}, not {current!r}")
            setattr(self, key, value)

        for key, value in stats.items():
            if key in _NOT_RECORD_KEYS:
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{file_name}: record count {key!r} is not an integer: {value!r}")
            self.record_counts[key] = self.record_counts.get(key, 0) + value

        self.errors.extend(ImportIssue(file_name, None, str(e)) for e in stats.get("errors") or [])
        self.phase_timings.extend(stats.get("phase_timings") or [])
        self.files_processed += 1
