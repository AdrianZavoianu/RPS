"""An import dialog does not close while one of its workers runs (plan R19).

Esc, Cancel and the title-bar close all end in QDialog.reject(); closing then would destroy
the dialog under a running QThread.
"""

from __future__ import annotations

import pytest

from gui.dialogs.import_ import close_guard
from gui.dialogs.import_.folder_import_dialog import FolderImportDialog
from gui.dialogs.import_.import_project_dialog import ImportProjectDialog
from gui.dialogs.import_.pushover_global_import_dialog import PushoverGlobalImportDialog
from gui.dialogs.import_.pushover_import_dialog import PushoverImportDialog
from gui.dialogs.import_.time_history_import_dialog import TimeHistoryImportDialog


class _Worker:
    def __init__(self, running):
        self.running = running

    def isRunning(self):
        return self.running


def _folder(monkeypatch, tmp_path):
    return FolderImportDialog()


def _project(monkeypatch, tmp_path):
    monkeypatch.setattr(ImportProjectDialog, "_preview_file", lambda self: None)
    return ImportProjectDialog(tmp_path / "project.xlsx")


def _pushover_global(monkeypatch, tmp_path):
    def existing(self):
        self.existing_result_sets = ["PUSH"]
        return True

    monkeypatch.setattr(PushoverGlobalImportDialog, "_load_existing_result_sets", existing)
    monkeypatch.setattr(PushoverGlobalImportDialog, "start_scan", lambda self: None)
    return PushoverGlobalImportDialog(1, "T", str(tmp_path), lambda: None)


def _pushover_curves(monkeypatch, tmp_path):
    return PushoverImportDialog(1, "T", lambda: None)


def _time_history(monkeypatch, tmp_path):
    monkeypatch.setattr(TimeHistoryImportDialog, "_load_result_sets", lambda self: None)
    return TimeHistoryImportDialog(project_id=1, project_name="T", session_factory=lambda: None)


DIALOGS = [
    (_folder, "scan_worker"),
    (_folder, "import_worker"),
    (_project, "worker"),
    (_pushover_global, "scan_worker"),
    (_pushover_global, "import_worker"),
    (_pushover_curves, "worker"),
    (_time_history, "prescan_worker"),
    (_time_history, "worker"),
]


@pytest.mark.parametrize("make,attribute", DIALOGS)
def test_closing_waits_for_a_running_worker(qt_app, monkeypatch, tmp_path, make, attribute):
    told = []
    monkeypatch.setattr(close_guard.QMessageBox, "information", lambda *args: told.append(args))
    dialog = make(monkeypatch, tmp_path)
    dialog.show()
    worker = _Worker(running=True)
    setattr(dialog, attribute, worker)

    dialog.reject()
    assert dialog.isVisible()
    assert len(told) == 1

    dialog.close()
    assert dialog.isVisible()
    assert len(told) == 2

    worker.running = False
    dialog.reject()
    assert not dialog.isVisible()
