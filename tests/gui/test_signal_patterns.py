"""Signal consistency tests for worker threads."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from gui.dialogs.import_.folder_import_dialog import LoadCaseScanWorker, FolderImportWorker
from gui.dialogs.import_.import_project_dialog import ImportProjectWorker
from gui.dialogs.import_.pushover_global_import_dialog import (
    PushoverImportWorker,
    PushoverScanWorker,
)
from gui.dialogs.import_.time_history_import_dialog import (
    TimeHistoryImportWorker,
    TimeHistoryPrescanWorker,
)


class _DummyContext:
    name = "TestProject"

    def session_factory(self):
        return lambda: None


def _build_workers():
    return [
        LoadCaseScanWorker(Path("C:/tmp")),
        FolderImportWorker(
            context=_DummyContext(),
            folder_path=Path("C:/tmp"),
            result_set_name="DES",
            selected_load_cases={"LC1"},
        ),
        TimeHistoryPrescanWorker(Path("C:/tmp")),
        TimeHistoryImportWorker(
            session_factory=lambda: None,
            file_paths=[],
            file_load_cases={},
            project_id=1,
            result_set_id=1,
            selected_load_cases=set(),
        ),
        PushoverScanWorker(Path("C:/tmp")),
        PushoverImportWorker(
            project_id=1,
            session_factory=lambda: None,
            folder_path=Path("C:/tmp"),
            result_set_name="DES",
            global_files=[],
            wall_files=[],
            column_files=[],
            beam_files=[],
            brace_files=[],
            selected_load_cases_x=[],
            selected_load_cases_y=[],
        ),
        ImportProjectWorker(MagicMock()),
    ]


def test_all_workers_have_consistent_signal_signatures(qt_app):
    """Workers emit progress with (str, int, int)."""
    for worker in _build_workers():
        worker.progress.emit("Step", 1, 2)
