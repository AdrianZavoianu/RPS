"""Headless helpers for preparing enhanced imports."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .excel_parser import ExcelParser
from .import_stats import ImportIssue
from .import_tasks import TASK_CACHE_RESULT_TYPES


def is_foundation_joint_sheet(sheet_name: str) -> bool:
    """The optional "Fou" sheet listing foundation joints (any case, as the parser reads it)."""
    return sheet_name.strip().lower() == "fou"


@dataclass
class FilePrescanSummary:
    """Summary for a single Excel file."""

    load_cases_by_sheet: Dict[str, List[str]]
    available_sheets: Set[str]
    foundation_joints: List[str]
    # Sheets present that no importer reads, in workbook order
    unrecognised_sheets: List[str]

    @property
    def recognised_sheets(self) -> List[str]:
        unrecognised = set(self.unrecognised_sheets)
        return sorted(sheet for sheet in self.available_sheets if sheet not in unrecognised)


@dataclass
class PrescanResult:
    """Results from scanning a folder of Excel files."""

    file_load_cases: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)
    file_summaries: Dict[str, FilePrescanSummary] = field(default_factory=dict)
    foundation_joints: List[str] = field(default_factory=list)
    files_scanned: int = 0
    # Every workbook or sheet that could not be read, with its full message
    errors: List[ImportIssue] = field(default_factory=list)


class ImportPreparationService:
    """Collects metadata needed before running the enhanced import."""

    def __init__(
        self,
        target_sheets: Dict[str, List[str]],
        parser_factory: Callable[[Path], ExcelParser] = ExcelParser,
    ) -> None:
        self._target_sheets = target_sheets
        self._parser_factory = parser_factory

    def prescan_folder(
        self,
        folder_path: Path,
        result_types: Optional[Set[str]] = None,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> PrescanResult:
        """Prescan every Excel file under a folder."""
        files: List[Path] = []
        for pattern in ("*.xlsx", "*.xls"):
            files.extend(folder_path.glob(pattern))
        excel_files = sorted(f for f in files if not f.name.startswith("~$"))
        return self.prescan_files(excel_files, result_types, progress_callback)

    def prescan_files(
        self,
        excel_files: Sequence[Path],
        result_types: Optional[Set[str]] = None,
        progress_callback: Optional[Callable[[str, int, int], None]] = None,
    ) -> PrescanResult:
        """Prescan a provided list of Excel files."""
        result = PrescanResult(files_scanned=len(excel_files))
        foundation_seen: Set[str] = set()

        def _scan_file(
            file_path: Path,
        ) -> Tuple[str, Dict[str, List[str]], List[str], List[ImportIssue], List[str], List[str]]:
            file_name = file_path.name
            parser = self._parser_factory(file_path)
            load_cases_by_sheet: Dict[str, List[str]] = {}
            sheets_found: List[str] = []
            sheet_errors: List[ImportIssue] = []
            sheets = list(parser.get_available_sheets())
            available_sheets = set(sheets)
            foundation_joints: List[str] = []

            for sheet_name, result_labels in self._target_sheets.items():
                if not self._should_import_any(result_labels, result_types):
                    continue
                if sheet_name not in available_sheets and sheet_name != "Vertical Displacements":
                    continue

                try:
                    load_cases = self._extract_load_cases_from_sheet(parser, sheet_name)
                    if load_cases:
                        load_cases_by_sheet[sheet_name] = load_cases
                        sheets_found.append(f"{sheet_name}({len(load_cases)})")
                except Exception as exc:  # noqa: PERF203
                    sheet_errors.append(ImportIssue(file_name, sheet_name, str(exc)))

            fou_sheet = next((sheet for sheet in sheets if is_foundation_joint_sheet(sheet)), None)
            if fou_sheet is not None or "Joint Displacements" in available_sheets:
                try:
                    foundation_joints = parser.get_foundation_joints()
                except Exception as exc:  # noqa: PERF203
                    sheet_errors.append(
                        ImportIssue(file_name, fou_sheet or "Joint Displacements", str(exc))
                    )

            if "Joint Displacements" in available_sheets:
                if result_types is None or "vertical displacements" in result_types:
                    try:
                        if hasattr(parser, "get_load_cases_only"):
                            load_cases = parser.get_load_cases_only("Joint Displacements") or []
                        else:
                            _, load_cases, _ = parser.get_floor_displacements()
                        if load_cases:
                            load_cases_by_sheet["Vertical Displacements"] = load_cases
                            sheets_found.append(f"Vertical Displacements({len(load_cases)})")
                    except Exception as exc:  # noqa: PERF203
                        sheet_errors.append(ImportIssue(file_name, "Joint Displacements", str(exc)))

            return (
                file_name,
                load_cases_by_sheet,
                sheets_found,
                sheet_errors,
                foundation_joints,
                sheets,
            )

        with ThreadPoolExecutor(max_workers=min(6, len(excel_files) or 1)) as executor:
            futures = {
                executor.submit(_scan_file, path): (idx, path)
                for idx, path in enumerate(excel_files)
            }
            for future in as_completed(futures):
                idx, file_path = futures[future]
                if progress_callback:
                    progress_callback(f"Scanning {file_path.name}...", idx, len(excel_files))
                try:
                    (
                        file_name,
                        load_cases_by_sheet,
                        sheets_found,
                        sheet_errors,
                        joints,
                        sheets,
                    ) = future.result()
                except Exception as exc:  # noqa: PERF203
                    result.errors.append(ImportIssue(file_path.name, None, str(exc)))
                    if progress_callback:
                        progress_callback(f"  ✗ {file_path.name}: {exc}", idx, len(excel_files))
                    continue

                if load_cases_by_sheet:
                    result.file_load_cases[file_name] = load_cases_by_sheet

                result.file_summaries[file_name] = FilePrescanSummary(
                    load_cases_by_sheet=load_cases_by_sheet,
                    available_sheets=set(sheets),
                    foundation_joints=joints,
                    unrecognised_sheets=[
                        sheet for sheet in sheets if not self.is_recognised_sheet(sheet)
                    ],
                )
                result.errors.extend(sheet_errors)

                for joint in joints:
                    if joint not in foundation_seen:
                        foundation_seen.add(joint)
                        result.foundation_joints.append(joint)

                if progress_callback:
                    if sheets_found:
                        progress_callback(
                            f"  ✓ {', '.join(sheets_found[:3])}"
                            f"{'...' if len(sheets_found) > 3 else ''}",
                            idx,
                            len(excel_files),
                        )
                    for issue in sheet_errors:
                        progress_callback(
                            f"  ✗ {issue.sheet}: {issue.message}", idx, len(excel_files)
                        )

        # Workers finish in any order; report the issues in file order
        file_order = {path.name: index for index, path in enumerate(excel_files)}
        result.errors.sort(key=lambda issue: file_order[issue.file])
        return result

    def is_recognised_sheet(self, sheet_name: str) -> bool:
        """Whether an importer reads this sheet (its task declarations, or the Fou list)."""
        return sheet_name in self._target_sheets or is_foundation_joint_sheet(sheet_name)

    def _should_import_any(self, labels: Iterable[str], result_types: Optional[Set[str]]) -> bool:
        if not result_types:
            return True
        for label in labels:
            if label.strip().lower() in result_types:
                return True
        return False

    def _extract_load_cases_from_sheet(self, parser: ExcelParser, sheet_name: str) -> List[str]:
        if hasattr(parser, "get_load_cases_only"):
            quick_cases = parser.get_load_cases_only(sheet_name)
            if quick_cases is not None:
                return quick_cases
        if sheet_name == "Story Drifts":
            _, load_cases, _ = parser.get_story_drifts()
            return load_cases
        if sheet_name == "Diaphragm Accelerations":
            _, load_cases, _ = parser.get_story_accelerations()
            return load_cases
        if sheet_name == "Story Forces":
            _, load_cases, _ = parser.get_story_forces()
            return load_cases
        if sheet_name == "Joint Displacements":
            _, load_cases, _ = parser.get_floor_displacements()
            return load_cases
        if sheet_name == "Pier Forces":
            _, load_cases, _, _ = parser.get_pier_forces()
            return load_cases
        if sheet_name == "Element Forces - Columns":
            _, load_cases, _, _ = parser.get_column_forces()
            return load_cases
        if sheet_name == "Element Forces - Braces":
            _, load_cases, _, _ = parser.get_brace_forces()
            return load_cases
        if sheet_name == "Fiber Hinge States":
            _, load_cases, _, _ = parser.get_fiber_hinge_states()
            return load_cases
        if sheet_name == "Hinge States":
            # Legacy parsers without get_load_cases_only need all independent
            # families because a workbook can contain only beam, wall, or brace
            # rows on this shared ETABS sheet.
            combined_cases: List[str] = []
            for getter_name in (
                "get_hinge_states",
                "get_wall_shear_hinge_states",
                "get_brace_axial_hinge_states",
            ):
                getter = getattr(parser, getter_name, None)
                if not callable(getter):
                    continue
                _, family_cases, _, _ = getter()
                for case_name in family_cases:
                    if case_name not in combined_cases:
                        combined_cases.append(case_name)
            return combined_cases
        if sheet_name == "Quad Strain Gauge - Rotation":
            _, load_cases, _, _ = parser.get_quad_rotations()
            return load_cases
        if sheet_name == "Soil Pressures":
            _, load_cases, _ = parser.get_soil_pressures()
            return load_cases
        return []


def detect_conflicts(
    file_load_cases: Dict[str, Dict[str, List[str]]],
    selected_load_cases: Set[str],
) -> Dict[str, Dict[str, List[str]]]:
    """Detect conflicting load cases (same sheet + load case appearing in multiple files)."""
    conflicts: Dict[str, Dict[str, List[str]]] = {}
    sheet_types = {sheet for sheets in file_load_cases.values() for sheet in sheets.keys()}

    for sheet_name in sheet_types:
        lc_files: Dict[str, List[str]] = defaultdict(list)
        for file_name, sheets in file_load_cases.items():
            if sheet_name not in sheets:
                continue
            for load_case in sheets[sheet_name]:
                if load_case in selected_load_cases:
                    lc_files[load_case].append(file_name)
        for load_case, files in lc_files.items():
            if len(files) > 1:
                conflicts.setdefault(load_case, {})[sheet_name] = files
    return conflicts


def get_existing_load_cases_by_task_for_result_set(
    session,
    project_id: int,
    result_set_id: int,
) -> Dict[str, Set[str]]:
    """Return existing load cases grouped by import task/result type.

    This uses the display cache tables because they represent the current
    imported state for each result type.
    """
    from database.models.cache import GlobalResultsCache, ElementResultsCache, JointResultsCache

    result_type_to_task = {
        result_type: task_label
        for task_label, result_types in TASK_CACHE_RESULT_TYPES.items()
        for result_type in result_types
    }
    existing_by_task: Dict[str, Set[str]] = {
        task_label: set() for task_label in TASK_CACHE_RESULT_TYPES
    }

    # Global (story) cache keys are f"{load_case}_{direction}" (cache_builder); direction
    # tokens hold no underscore, so the last one splits them. Element and joint keys are names.
    cache_queries = [
        (
            session.query(GlobalResultsCache.result_type, GlobalResultsCache.results_matrix)
            .filter(GlobalResultsCache.project_id == project_id)
            .filter(GlobalResultsCache.result_set_id == result_set_id),
            lambda key: key.rsplit("_", 1)[0],
        ),
        (
            session.query(ElementResultsCache.result_type, ElementResultsCache.results_matrix)
            .filter(ElementResultsCache.project_id == project_id)
            .filter(ElementResultsCache.result_set_id == result_set_id),
            lambda key: key,
        ),
        (
            session.query(JointResultsCache.result_type, JointResultsCache.results_matrix)
            .filter(JointResultsCache.project_id == project_id)
            .filter(JointResultsCache.result_set_id == result_set_id),
            lambda key: key,
        ),
    ]

    for query, load_case_of in cache_queries:
        for result_type, matrix in query.all():
            task_label = result_type_to_task.get(result_type)
            if not task_label or not isinstance(matrix, dict):
                continue
            existing_by_task[task_label].update(load_case_of(key) for key in matrix)

    return existing_by_task


def detect_existing_result_set_conflicts(
    session,
    project_name: str,
    result_set_name: str,
    selected_load_cases: Set[str],
    prescan_result: Optional[PrescanResult] = None,
    result_types: Optional[Sequence[str]] = None,
) -> Dict[str, Set[str]]:
    """Find selected load cases that already exist in a result set.

    Returns {load_case: {task labels with existing data}}. When a prescan is
    available, only tasks whose sheets are actually present in the incoming
    files are considered; otherwise all tasks with existing data are checked.
    """
    from database.repositories import ProjectRepository, ResultSetRepository
    from processing.import_runner import task_sheets_available
    from processing.import_tasks import DEFAULT_IMPORT_TASKS

    project = ProjectRepository(session).get_by_name(project_name)
    if not project:
        return {}

    result_repo = ResultSetRepository(session)
    result_set = (
        session.query(result_repo.model)
        .filter_by(project_id=project.id, name=result_set_name)
        .first()
    )
    if not result_set:
        return {}

    existing_by_task = get_existing_load_cases_by_task_for_result_set(
        session, project.id, result_set.id
    )

    result_type_filter = (
        {label.strip().lower() for label in result_types if label.strip()} if result_types else None
    )
    conflicts: Dict[str, Set[str]] = {}

    if prescan_result:
        for file_sheets in prescan_result.file_load_cases.values():
            available_sheets = set(file_sheets)
            for task in DEFAULT_IMPORT_TASKS:
                if result_type_filter and task.label.strip().lower() not in result_type_filter:
                    continue
                task_available = task_sheets_available(
                    task, lambda sheet_name: sheet_name in available_sheets
                )
                if task.load_case_sheet and task.load_case_sheet in available_sheets:
                    task_available = True
                if not task_available:
                    continue

                task_cases: Set[str] = set()
                for sheet_name in task.sheets:
                    task_cases.update(file_sheets.get(sheet_name, []))
                if task.load_case_sheet:
                    task_cases.update(file_sheets.get(task.load_case_sheet, []))

                for load_case in (
                    selected_load_cases & task_cases & existing_by_task.get(task.label, set())
                ):
                    conflicts.setdefault(load_case, set()).add(task.label)
    else:
        for task_label, existing_cases in existing_by_task.items():
            for load_case in selected_load_cases & existing_cases:
                conflicts.setdefault(load_case, set()).add(task_label)

    return conflicts
