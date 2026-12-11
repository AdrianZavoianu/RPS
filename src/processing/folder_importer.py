"""Folder-based batch importer for processing multiple Excel files."""

from __future__ import annotations

import logging
from typing import Callable, Dict, List, Optional, Set, Tuple

from sqlalchemy import text
from sqlalchemy.orm import Session

from database.models import LoadCase
from database.repositories import (
    LoadCaseRepository,
    ProjectRepository,
    ResultCategoryRepository,
    ResultSetRepository,
    StoryRepository,
)
from database.session import session_scope

from .data_deleter import LoadCaseDataDeleter

from .import_preparation import (
    FilePrescanSummary,
    ImportPreparationService,
    PrescanResult,
    get_existing_load_cases_by_task_for_result_set,
)
from .data_importer import DataImporter
from .base_importer import BaseFolderImporter
from .import_stats import FolderImportResult, ImportIssue, SkippedWorkbook, SkipReason
from .import_tasks import DEFAULT_IMPORT_TASKS, TARGET_SHEETS, ImportTask
from .import_runner import task_sheets_available
from . import import_logging

logger = logging.getLogger(__name__)

# Page cache ceiling (KiB) for a workbook's write transaction. SQLite takes an EXCLUSIVE lock
# when it spills dirty pages before commit, and the default 2 MiB spilled within one large
# workbook, failing reads from an open project window with "database is locked" (plan R8, E1).
# A ceiling, not an allocation; connection-local, so it ends with the session.
WORKBOOK_CACHE_KIB = 262144


class EnhancedFolderImporter(BaseFolderImporter):
    """
    Enhanced folder importer with load case selection and conflict resolution.

    Workflow:
    1. Pre-scan all files to discover load cases
    2. Show selection dialog for user to choose which load cases to import
    3. Detect conflicts in selected load cases
    4. Show conflict resolution dialog if needed
    5. Import with user's selections and resolutions applied
    """

    def __init__(
        self,
        folder_path: str,
        project_name: str,
        result_set_name: str,
        result_types: Optional[List[str]] = None,
        session_factory: Optional[Callable[[], Session]] = None,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
        selected_load_cases: Optional[Set[str]] = None,
        conflict_resolution: Optional[Dict[str, Dict[str, Optional[str]]]] = None,
        preparation_service: Optional[ImportPreparationService] = None,
        prescan_result: Optional[PrescanResult] = None,
        existing_data_resolution: Optional[Dict[str, Dict[str, str]] | Dict[str, str]] = None,
    ):
        """
        Initialize enhanced folder importer.

        Args:
            folder_path: Path to folder containing Excel files
            project_name: Name of project to import into
            result_set_name: Name of result set
            result_types: Optional list of result type labels to filter
            session_factory: Factory function to create database sessions
            progress_callback: Optional callback for progress updates
            selected_load_cases: Pre-selected load cases (if None, all will be imported)
            conflict_resolution: Sheet-based conflict resolution {sheet: {load_case: file}}
            existing_data_resolution: Resolution for existing DB data
                {load_case: {result_type: "keep" | "replace"}}
        """
        super().__init__(
            folder_path=folder_path,
            result_types=result_types,
            session_factory=session_factory,
            progress_callback=progress_callback,
        )
        self.project_name = project_name
        self.result_set_name = result_set_name
        self.selected_load_cases = selected_load_cases
        self.conflict_resolution = conflict_resolution
        self.foundation_joints = []  # Will be populated during pre-scan
        self.preparation_service = preparation_service or ImportPreparationService(TARGET_SHEETS)
        self.prescan_result = prescan_result
        self.existing_data_resolution = existing_data_resolution or {}
        self._file_summaries: Dict[str, FilePrescanSummary] = (
            prescan_result.file_summaries if prescan_result else {}
        )

    def import_all(self) -> FolderImportResult:
        """Import with load case selection and conflict resolution.

        The result carries the prescan's unreadable workbooks and sheets as errors: the
        load cases of a sheet the prescan could not read are not imported.
        """
        if not self.excel_files:
            raise ValueError(f"No Excel files found in folder: {self.folder_path}")

        import_logging.log_import_start(
            logger=logger,
            project_name=self.project_name,
            result_set_name=self.result_set_name,
            file_name=f"{self.folder_path}/*",
            result_types=self.result_types,
        )

        # Phase 1: Pre-scan all files for load cases and foundation joints
        self._report_progress("Scanning files for load cases...", 0, len(self.excel_files))
        prescan = self.prescan_result or self._prescan()
        file_load_cases = prescan.file_load_cases
        self.foundation_joints = list(prescan.foundation_joints)
        self._file_summaries = prescan.file_summaries

        if file_load_cases:
            if self.selected_load_cases is None:
                selected_load_cases, _ = self._collect_load_case_sources(file_load_cases)
            else:
                selected_load_cases = self.selected_load_cases
            result = self._import_with_selection_and_resolution(
                file_load_cases, selected_load_cases, self.conflict_resolution or {}
            )
        else:
            result = FolderImportResult(files_total=len(self.excel_files))
            result.skipped = [
                self._skipped_without_load_cases(path.name) for path in self.excel_files
            ]
        result.errors[:0] = prescan.errors

        import_logging.log_phase_timings(
            logger=logger,
            project_name=self.project_name,
            result_set_name=self.result_set_name,
            file_name=f"{self.folder_path}/*",
            phase_timings=result.phase_timings,
        )
        import_logging.log_folder_import_complete(
            logger=logger,
            project_name=self.project_name,
            result_set_name=self.result_set_name,
            folder=str(self.folder_path),
            result=result,
        )
        return result

    def _prescan(self) -> PrescanResult:
        """Scan every workbook for its sheets, load cases and foundation joints."""
        return self.preparation_service.prescan_files(
            self.excel_files,
            self.result_types,
            self._report_progress,
        )

    def _skipped_without_load_cases(self, file_name: str) -> SkippedWorkbook:
        """Why a workbook the prescan found no load case in is not imported."""
        summary = self._file_summaries.get(file_name)
        if summary is None:
            return SkippedWorkbook(file_name, SkipReason.UNREADABLE)
        recognised = summary.recognised_sheets
        if not recognised:
            return SkippedWorkbook(
                file_name, SkipReason.NO_RECOGNISED_SHEET, tuple(summary.unrecognised_sheets)
            )
        return SkippedWorkbook(file_name, SkipReason.NO_LOAD_CASES, tuple(recognised))

    @staticmethod
    def _load_cases_for_task(
        task: ImportTask,
        file_sheets: Dict[str, List[str]],
    ) -> Set[str]:
        """Return load cases present for a task in a prescanned file."""
        load_cases: Set[str] = set()
        for sheet_name in task.sheets:
            load_cases.update(file_sheets.get(sheet_name, []))

        if task.load_case_sheet:
            load_cases.update(file_sheets.get(task.load_case_sheet, []))

        return load_cases

    @staticmethod
    def _task_sheet_available(task: ImportTask, file_sheets: Dict[str, List[str]]) -> bool:
        available_sheets = set(file_sheets)
        if task.load_case_sheet and task.load_case_sheet in available_sheets:
            return True
        return task_sheets_available(task, lambda sheet_name: sheet_name in available_sheets)

    def _get_allowed_load_cases_by_task(
        self,
        file_name: str,
        file_sheets: Dict[str, List[str]],
        selected_load_cases: Set[str],
        resolution: Dict[str, Dict[str, Optional[str]]],
        already_imported: Dict[str, Set[str]],
    ) -> Dict[str, Set[str]]:
        """Determine importable load cases for each result type task."""
        allowed_by_task: Dict[str, Set[str]] = {}

        for task in DEFAULT_IMPORT_TASKS:
            if not self._should_import(task.label):
                continue
            if not self._task_sheet_available(task, file_sheets):
                continue

            task_allowed: Set[str] = set()
            for load_case in self._load_cases_for_task(task, file_sheets):
                if load_case not in selected_load_cases:
                    continue

                use_case = True
                for sheet_name in task.sheets:
                    sheet_resolution = resolution.get(sheet_name, {})
                    if load_case not in sheet_resolution:
                        continue
                    winner = sheet_resolution[load_case]
                    if winner is None or winner != file_name:
                        use_case = False
                        break

                if load_case in already_imported.get(task.label, set()):
                    use_case = False

                if use_case:
                    task_allowed.add(load_case)

            if task_allowed:
                allowed_by_task[task.label] = task_allowed

        return allowed_by_task

    def _collect_incoming_load_cases_by_task(
        self,
        file_load_cases: Dict[str, Dict[str, List[str]]],
        selected_load_cases: Set[str],
        resolution: Dict[str, Dict[str, Optional[str]]],
    ) -> Dict[str, Set[str]]:
        """Collect the result types/load cases that will actually be imported."""
        incoming_by_task: Dict[str, Set[str]] = {}
        already_imported: Dict[str, Set[str]] = {}

        for file_name, file_sheets in file_load_cases.items():
            allowed_by_task = self._get_allowed_load_cases_by_task(
                file_name,
                file_sheets,
                selected_load_cases,
                resolution,
                already_imported,
            )
            for task_label, load_cases in allowed_by_task.items():
                incoming_by_task.setdefault(task_label, set()).update(load_cases)
                already_imported.setdefault(task_label, set()).update(load_cases)

        return incoming_by_task

    def _existing_data_action(self, load_case: str, task_label: str) -> Optional[str]:
        """Return keep/replace for a load case and result type.

        The old dialog returned {load_case: action}; support that shape so
        tests or saved callers do not break.
        """
        action_or_mapping = self.existing_data_resolution.get(load_case)
        if isinstance(action_or_mapping, dict):
            return action_or_mapping.get(task_label)
        return action_or_mapping

    def _collect_load_case_sources(
        self,
        file_load_cases: Dict[str, Dict[str, List[str]]],
    ) -> Tuple[Set[str], Dict[str, List[Tuple[str, str]]]]:
        """Collect all load cases and their originating (file, sheet) pairs."""
        all_load_cases: Set[str] = set()
        load_case_sources: Dict[str, List[Tuple[str, str]]] = {}

        for file_name, sheets in file_load_cases.items():
            for sheet_name, load_cases in sheets.items():
                for lc in load_cases:
                    all_load_cases.add(lc)
                    load_case_sources.setdefault(lc, []).append((file_name, sheet_name))

        return all_load_cases, load_case_sources

    def _resolve_existing_data(
        self, session: Session, incoming_by_task: Dict[str, Set[str]]
    ) -> Tuple[Optional[Tuple[int, int, int]], Dict[str, Set[str]], Dict[str, Set[str]]]:
        """Split incoming (task, load case) pairs that already exist into keep and replace.

        Returns the (project, result set, category) ids the deletions apply to (None for a new
        project), the load cases to replace by task, and the load cases to skip by task.
        """
        replace_by_task: Dict[str, Set[str]] = {}
        skip_by_task: Dict[str, Set[str]] = {}
        project = ProjectRepository(session).get_by_name(self.project_name)
        if not project or not self.existing_data_resolution:
            return None, replace_by_task, skip_by_task

        result_set = ResultSetRepository(session).get_or_create(project.id, self.result_set_name)
        category = ResultCategoryRepository(session).get_or_create(
            result_set.id, "Envelopes", "Global"
        )
        existing_by_task = get_existing_load_cases_by_task_for_result_set(
            session, project.id, result_set.id
        )
        for task_label, incoming_cases in incoming_by_task.items():
            for load_case in incoming_cases & existing_by_task.get(task_label, set()):
                action = self._existing_data_action(load_case, task_label)
                if action == "keep":
                    skip_by_task.setdefault(task_label, set()).add(load_case)
                elif action == "replace":
                    replace_by_task.setdefault(task_label, set()).add(load_case)
        return (project.id, result_set.id, category.id), replace_by_task, skip_by_task

    @staticmethod
    def _delete_replaced_data(
        session: Session,
        target: Optional[Tuple[int, int, int]],
        replace_by_task: Dict[str, Set[str]],
        allowed_load_cases_by_task: Dict[str, Set[str]],
    ) -> None:
        """Delete the existing rows this workbook replaces, in the workbook's transaction."""
        if target is None:
            return
        project_id, result_set_id, category_id = target
        for task_label, load_cases in allowed_load_cases_by_task.items():
            to_replace = load_cases & replace_by_task.get(task_label, set())
            if not to_replace:
                continue
            load_case_ids = [
                load_case.id
                for load_case in session.query(LoadCase).filter(
                    LoadCase.project_id == project_id, LoadCase.name.in_(to_replace)
                )
            ]
            if load_case_ids:
                LoadCaseDataDeleter.delete_load_case_data(
                    session,
                    project_id,
                    result_set_id,
                    category_id,
                    load_case_ids,
                    task_labels=[task_label],
                )

    def _import_with_selection_and_resolution(
        self,
        file_load_cases: Dict[str, Dict[str, List[str]]],
        selected_load_cases: Set[str],
        resolution: Dict[str, Dict[str, Optional[str]]],
    ) -> FolderImportResult:
        """Import files with load case selection and conflict resolution applied (sheet-aware).

        Each workbook commits on its own: one transaction holds the deletes of the results it
        replaces, its inserts and the rebuilt caches, so a failed workbook (cache step
        included) leaves the previous results in place and the other workbooks continue.
        A single folder-wide transaction was measured to block reads from an open project
        window ("database is locked") once it grew (plan R8, experiment E1).
        """
        result = FolderImportResult(files_total=len(self.excel_files))

        incoming_by_task = self._collect_incoming_load_cases_by_task(
            file_load_cases,
            selected_load_cases,
            resolution,
        )

        with session_scope(self._session_factory) as session:
            target, replace_by_task, skip_by_task = self._resolve_existing_data(
                session, incoming_by_task
            )

        # Skipped (kept) load cases count as already imported so no file takes them
        imported_load_cases_by_task: Dict[str, Set[str]] = {
            task.label: set(skip_by_task.get(task.label, set())) for task in DEFAULT_IMPORT_TASKS
        }

        for idx, file_path in enumerate(self.excel_files):
            file_name = file_path.name
            if file_name not in file_load_cases:
                result.skipped.append(self._skipped_without_load_cases(file_name))
                self._report_progress(f"  Skipping {file_name}", idx, len(self.excel_files))
                continue

            self._report_progress(f"Importing {file_name}...", idx, len(self.excel_files))

            allowed_load_cases_by_task = self._get_allowed_load_cases_by_task(
                file_name,
                file_load_cases[file_name],
                selected_load_cases,
                resolution,
                imported_load_cases_by_task,
            )
            allowed_load_cases = (
                set().union(*allowed_load_cases_by_task.values())
                if allowed_load_cases_by_task
                else set()
            )

            if not allowed_load_cases:
                result.skipped.append(SkippedWorkbook(file_name, SkipReason.NO_SELECTED_LOAD_CASES))
                self._report_progress(
                    f"  Skipping {file_name} (no allowed load cases)",
                    idx,
                    len(self.excel_files),
                )
                continue

            self._report_progress(
                f"  Importing {len(allowed_load_cases)} load case(s): {', '.join(sorted(allowed_load_cases)[:3])}{'...' if len(allowed_load_cases) > 3 else ''}",
                idx,
                len(self.excel_files),
            )

            result_types_list = list(self.result_types) if self.result_types else None
            try:
                with session_scope(self._session_factory) as session:
                    session.execute(text(f"PRAGMA cache_size = -{WORKBOOK_CACHE_KIB}"))
                    self._delete_replaced_data(
                        session, target, replace_by_task, allowed_load_cases_by_task
                    )
                    importer = DataImporter(
                        file_path=str(file_path),
                        project_name=self.project_name,
                        result_set_name=self.result_set_name,
                        result_types=result_types_list,
                        session_factory=self._session_factory,
                        foundation_joints=self.foundation_joints,
                        file_summary=self._file_summaries.get(file_name),
                        allowed_load_cases_by_task=allowed_load_cases_by_task,
                    )
                    file_stats = importer.import_all(session)
            except Exception as e:
                result.errors.append(ImportIssue(file_name, None, str(e)))
                import_logging.log_import_failure(
                    logger=logger,
                    project_name=self.project_name,
                    result_set_name=self.result_set_name,
                    file_name=file_name,
                    error=e,
                )
                continue

            result.add_workbook(file_name, file_stats)
            unrecognised = self._file_summaries[file_name].unrecognised_sheets
            if unrecognised:
                result.unrecognised_sheets[file_name] = list(unrecognised)

            for task_label, task_load_cases in allowed_load_cases_by_task.items():
                imported_load_cases_by_task.setdefault(task_label, set()).update(task_load_cases)

        if result.project_id is not None:
            with session_scope(self._session_factory) as session:
                result.project_load_cases = len(
                    LoadCaseRepository(session).get_by_project(result.project_id)
                )
                result.project_stories = len(
                    StoryRepository(session).get_by_project(result.project_id)
                )

        self._report_progress("Import complete", len(self.excel_files), len(self.excel_files))
        return result
