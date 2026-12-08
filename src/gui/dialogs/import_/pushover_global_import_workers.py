"""Worker threads for pushover global results import."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, List

from PyQt6.QtCore import QThread, pyqtSignal

logger = logging.getLogger(__name__)


class PushoverImportWorker(QThread):
    """Worker thread for importing pushover data (global + elements).

    Thread Safety: Creates its own session using the provided session_factory to ensure
    thread-safe database access. Never shares a session with the main UI thread.
    """

    progress = pyqtSignal(str, int, int)  # message, current, total
    finished = pyqtSignal(dict)  # stats
    error = pyqtSignal(str)  # error message

    def __init__(
        self,
        project_id: int,
        session_factory: Callable[[], object],
        folder_path: Path,
        result_set_name: str,
        global_files: List[Path],
        wall_files: List[Path],
        column_files: List[Path],
        beam_files: List[Path],
        brace_files: List[Path],
        selected_load_cases_x: List[str],
        selected_load_cases_y: List[str],
        reaction_files: List[Path] = None,
        soil_pressure_files: List[Path] = None,
    ):
        super().__init__()
        self.project_id = project_id
        self.session_factory = session_factory
        self.folder_path = folder_path
        self.result_set_name = result_set_name
        self.global_files = global_files
        self.wall_files = wall_files
        self.column_files = column_files
        self.beam_files = beam_files
        self.brace_files = brace_files
        self.reaction_files = reaction_files or []
        self.soil_pressure_files = soil_pressure_files or []
        self.selected_load_cases_x = selected_load_cases_x
        self.selected_load_cases_y = selected_load_cases_y

    def run(self):
        """Run import in background thread with thread-safe session."""
        from processing.pushover.pushover_folder import import_pushover_results

        try:
            stats = import_pushover_results(
                session_factory=self.session_factory,
                project_id=self.project_id,
                folder_path=self.folder_path,
                result_set_name=self.result_set_name,
                files={
                    "global_files": self.global_files,
                    "wall_files": self.wall_files,
                    "column_files": self.column_files,
                    "beam_files": self.beam_files,
                    "brace_files": self.brace_files,
                    "reaction_files": self.reaction_files,
                    "soil_pressure_files": self.soil_pressure_files,
                },
                selected_load_cases_x=self.selected_load_cases_x,
                selected_load_cases_y=self.selected_load_cases_y,
                progress=self.progress.emit,
            )
        except Exception as e:
            self.error.emit(str(e))
            logger.exception("Import failed")
            return
        self.finished.emit(stats)


class PushoverScanWorker(QThread):
    """Worker thread for scanning pushover files."""

    progress = pyqtSignal(str, int, int)  # message, current, total
    finished = pyqtSignal(object)  # scan results
    error = pyqtSignal(str)  # error message

    def __init__(self, folder_path: Path):
        super().__init__()
        self.folder_path = folder_path

    def run(self):
        """Scan folder for pushover global and element results files."""
        from processing.pushover.pushover_folder import scan_pushover_folder

        try:
            results = scan_pushover_folder(self.folder_path, progress=self.progress.emit)
        except Exception as e:
            self.error.emit(str(e))
            return
        self.finished.emit(results)
