"""Import data from Excel files into database."""

import logging
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, TYPE_CHECKING

from sqlalchemy.orm import Session

from database.models import ResultSet
from database.repositories import MaterializationRepository
from utils.provenance import file_source

from .excel_parser import ExcelParser
from .base_importer import BaseImporter
from .import_tasks import DEFAULT_IMPORT_TASKS, ImportTask
from utils.timing import PhaseTimer
from utils.timing import timed
from .metadata_importer import MetadataImporter
from .import_runner import run_import_tasks
from .import_logging import (
    log_import_complete,
    log_import_failure,
    log_phase_timings,
    log_import_start,
)
from .import_utils import sheet_available

if TYPE_CHECKING:
    from .import_preparation import FilePrescanSummary


logger = logging.getLogger(__name__)


class DataImporter(BaseImporter):
    """Import one workbook's structural analysis results into the database.

    ``allowed_load_cases_by_task`` limits each task to its load cases (a folder import passes
    what each workbook supplies); a task it does not name imports nothing. None imports every
    load case. ``foundation_joints`` is the folder's shared foundation joint list.
    """

    def __init__(
        self,
        file_path: str,
        project_name: str,
        result_set_name: str,
        analysis_type: Optional[str] = None,
        result_types: Optional[List[str]] = None,
        session_factory: Optional[Callable[[], Session]] = None,
        file_summary: Optional["FilePrescanSummary"] = None,
        generate_cache: bool = True,
        allowed_load_cases_by_task: Optional[Dict[str, Set[str]]] = None,
        foundation_joints: Optional[List[str]] = None,
    ):
        """Initialize importer.

        Args:
            file_path: Path to Excel file
            project_name: Name of the project
            result_set_name: Name for this result set (e.g., DES, MCE, SLE)
            analysis_type: Optional analysis type (e.g., 'DERG', 'MCR')
        """
        super().__init__(result_types=result_types, session_factory=session_factory)
        self.file_path = Path(file_path)
        self.project_name = project_name
        self.result_set_name = result_set_name
        self.analysis_type = analysis_type or "General"
        self.parser = ExcelParser(file_path)
        self.file_summary = file_summary
        self._available_sheets_hint: Optional[Set[str]] = (
            set(file_summary.available_sheets) if file_summary else None
        )
        self._phase_timer = PhaseTimer({"file": self.file_path.name})
        self._generate_cache_after_import = generate_cache
        self._project_id: Optional[int] = None
        self._import_tasks: tuple[ImportTask, ...] = DEFAULT_IMPORT_TASKS
        # Task label -> load cases it imported (None: every case in its sheets), for provenance
        self._imported_scope: Dict[str, Optional[List[str]]] = {}
        self.allowed_load_cases_by_task = allowed_load_cases_by_task
        self.foundation_joints = foundation_joints

    def _sheet_available(self, sheet_name: str) -> bool:
        """Check sheet availability using prescan data when available."""
        if self._available_sheets_hint is not None:
            return sheet_name in self._available_sheets_hint
        return sheet_available(sheet_name, self.parser.validate_sheet_exists)

    @timed
    def import_all(self, session: Optional[Session] = None) -> dict:
        """Import all available data from Excel file.

        Args:
            session: Session of a caller that owns the transaction (the folder import); when
                omitted the importer opens, commits and closes its own.

        Returns:
            Dictionary with import statistics
        """
        stats = {"errors": []}

        log_import_start(
            logger=logger,
            project_name=self.project_name,
            result_set_name=self.result_set_name,
            file_name=self.file_path.name,
            result_types=self.result_types if hasattr(self, "result_types") else None,
        )

        try:
            with self.session_scope(session) as session:
                meta_importer = MetadataImporter(
                    session=session,
                    project_name=self.project_name,
                    result_set_name=self.result_set_name,
                )
                stats, project_id, category_id = meta_importer.ensure_project_and_result_set()

                self._project_id = project_id
                self.result_category_id = category_id
                self.result_set_id = stats["result_set_id"]

                self._run_import_tasks(session, project_id, stats)

                # Generate cache for fast display after all imports (optional)
                if self._generate_cache_after_import:
                    with self._phase_timer.measure("cache_generation"):
                        self._generate_cache(session, project_id, self.result_set_id)

                # In the workbook's transaction: no data without its event, and vice versa
                MaterializationRepository(session).record(
                    result_set=session.get(ResultSet, self.result_set_id),
                    operation="nltha_import",
                    scope={"load_cases_by_family": self._imported_scope},
                    sources=[file_source(self.file_path)],
                    outcome="complete",
                )

        except Exception as e:
            stats.setdefault("errors", []).append(str(e))
            log_import_failure(
                logger=logger,
                project_name=self.project_name,
                result_set_name=self.result_set_name,
                file_name=self.file_path.name,
                error=e,
            )
            raise
        finally:
            stats["phase_timings"] = self._phase_timer.as_list()
            log_phase_timings(
                logger=logger,
                project_name=self.project_name,
                result_set_name=self.result_set_name,
                file_name=self.file_path.name,
                phase_timings=stats["phase_timings"],
            )

        log_import_complete(
            logger=logger,
            project_name=self.project_name,
            result_set_name=self.result_set_name,
            file_name=self.file_path.name,
            stats=stats,
        )

        return stats

    def _run_import_tasks(self, session, project_id: int, stats: dict) -> None:
        run_import_tasks(
            tasks=self._import_tasks,
            should_import=self._should_import,
            sheet_available=self._sheet_available,
            run_task=self._run_task,
            phase_timer=self._phase_timer,
            session=session,
            project_id=project_id,
            stats=stats,
            file_name=self.file_path.name,
        )

    def _run_task(self, task: ImportTask, session, project_id: int) -> dict:
        """Run one task's importer, limited to the task's allowed load cases."""
        allowed: Optional[Set[str]] = None
        if self.allowed_load_cases_by_task is not None:
            allowed = self.allowed_load_cases_by_task.get(task.label, set())
            if not allowed or not self._sheet_has_allowed_load_cases(task, allowed):
                return {}
        self._imported_scope[task.label] = sorted(allowed) if allowed is not None else None

        import_results = getattr(
            self._build_importer(task, session, project_id, allowed), task.method
        )
        if task.importer == "foundation":
            return import_results()  # FoundationImporter names the failing import itself
        try:
            return import_results()
        except Exception as e:
            raise ValueError(f"Error importing {task.label.lower()}: {e}")

    def _build_importer(
        self, task: ImportTask, session, project_id: int, allowed: Optional[Set[str]]
    ):
        if task.importer == "foundation":
            from .foundation_importer import FoundationImporter

            return FoundationImporter(
                session=session,
                parser=self.parser,
                project_id=project_id,
                result_set_id=self.result_set_id,
                allowed_load_cases=allowed,
                foundation_joints=self.foundation_joints,
            )
        if task.importer == "global":
            from .global_importer import GlobalImporter as importer_class
        elif task.importer == "element":
            from .element_importer import ElementImporter as importer_class
        else:
            raise ValueError(f"Unknown importer {task.importer!r} for {task.label}")
        return importer_class(
            session=session,
            parser=self.parser,
            project_id=project_id,
            result_category_id=self.result_category_id,
            allowed_load_cases=allowed,
        )

    def _sheet_has_allowed_load_cases(self, task: ImportTask, allowed: Set[str]) -> bool:
        """Whether the prescan saw any allowed load case for the task (True without a prescan)."""
        if not self.file_summary:
            return True
        sheet = task.load_case_sheet or next(
            (name for name in task.sheets if self._sheet_available(name)), None
        )
        sheet_cases = self.file_summary.load_cases_by_sheet.get(sheet)
        if sheet_cases is None:
            return True  # not scanned: let the importer read the sheet
        return any(case in allowed for case in sheet_cases)

    def _generate_cache(self, session, project_id: int, result_set_id: int):
        """Generate wide-format cache tables for fast tabular display."""
        from .cache_builder import CacheBuilder

        builder = CacheBuilder(
            session=session,
            project_id=project_id,
            result_set_id=result_set_id,
            result_category_id=self.result_category_id,
        )
        builder.generate_all()
