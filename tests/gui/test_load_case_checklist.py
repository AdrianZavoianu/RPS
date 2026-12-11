"""The load-case checklist the import dialogs share (plan R19)."""

from __future__ import annotations

from pathlib import Path

from gui.components.load_case_checklist import LoadCaseChecklist
from gui.dialogs.import_ import pushover_global_import_dialog as pushover_dialog
from gui.dialogs.import_.time_history_import_dialog import TimeHistoryImportDialog


def test_checklist_ticks_everything_and_reports_changes(qt_app):
    checklist = LoadCaseChecklist("Nothing scanned")
    changes = []
    checklist.changed.connect(lambda: changes.append(checklist.selected()))

    assert checklist.placeholder.text() == "Nothing scanned"
    assert not checklist.select_all_btn.isEnabled()

    checklist.set_load_cases(["TH02", "TH01"], labels={"TH01": "TH01 (2 files)"})

    assert checklist.placeholder is None
    assert checklist.selected() == ["TH02", "TH01"]
    assert [cb.text() for cb in checklist.checkboxes.values()] == ["TH02", "TH01 (2 files)"]
    assert checklist.select_all_btn.isEnabled() and checklist.select_none_btn.isEnabled()

    checklist.select_none_btn.click()
    assert checklist.selected() == []
    checklist.checkboxes["TH01"].setChecked(True)
    assert changes[-1] == ["TH01"]
    checklist.select_all_btn.click()
    assert checklist.selected() == ["TH02", "TH01"]

    checklist.set_buttons_enabled(False)
    assert not checklist.select_all_btn.isEnabled()
    checklist.set_buttons_enabled(True)
    assert checklist.select_all_btn.isEnabled()

    checklist.clear("No load cases found")
    assert checklist.checkboxes == {}
    assert checklist.placeholder.text() == "No load cases found"
    assert not checklist.select_none_btn.isEnabled()


def test_time_history_labels_load_cases_found_in_several_files(qt_app, monkeypatch):
    monkeypatch.setattr(TimeHistoryImportDialog, "_load_result_sets", lambda self: None)
    dialog = TimeHistoryImportDialog(project_id=1, project_name="T", session_factory=lambda: None)
    dialog.folder_path = Path("C:/tmp")

    dialog._on_scan_finished(
        {"C:/tmp/a.xlsx": "TH01", "C:/tmp/b.xlsx": "TH01", "C:/tmp/c.xlsx": "TH02"}, {}
    )

    labels = [cb.text() for cb in dialog.load_case_list.checkboxes.values()]
    assert labels == ["TH01 (2 files)", "TH02"]


class _Worker:
    created = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.progress = self.finished = self.error = self
        _Worker.created.append(self)

    def connect(self, _slot):
        pass

    def start(self):
        pass

    def isRunning(self):
        return True


def _pushover_dialog(monkeypatch, tmp_path):
    def existing(self):
        self.existing_result_sets = ["PUSH"]
        return True

    monkeypatch.setattr(
        pushover_dialog.PushoverGlobalImportDialog, "_load_existing_result_sets", existing
    )
    monkeypatch.setattr(pushover_dialog.PushoverGlobalImportDialog, "start_scan", lambda self: None)
    monkeypatch.setattr(pushover_dialog, "PushoverImportWorker", _Worker)
    return pushover_dialog.PushoverGlobalImportDialog(1, "T", str(tmp_path), lambda: None)


def _scan(load_cases_x, load_cases_y, tmp_path):
    return {
        "global_files": [tmp_path / "push.xlsx"],
        "wall_files": [],
        "load_cases_x": load_cases_x,
        "load_cases_y": load_cases_y,
        "scan_errors": [],
    }


def test_pushover_lists_show_each_direction(qt_app, monkeypatch, tmp_path):
    dialog = _pushover_dialog(monkeypatch, tmp_path)
    assert dialog.load_cases_x.placeholder.text() == "Scanning..."

    dialog.on_scan_finished(_scan(["Push Modal X", "Push Uniform X"], [], tmp_path))

    assert dialog.load_cases_x.selected() == ["Push Modal X", "Push Uniform X"]
    assert dialog.load_cases_y.checkboxes == {}
    assert dialog.load_cases_y.placeholder.text() == "No load cases found"
    assert dialog.import_btn.isEnabled()


def test_pushover_import_takes_the_ticked_cases_and_locks_the_lists(qt_app, monkeypatch, tmp_path):
    _Worker.created.clear()
    dialog = _pushover_dialog(monkeypatch, tmp_path)
    dialog.on_scan_finished(_scan(["Push Modal X", "Push Uniform X"], ["Push Modal Y"], tmp_path))
    dialog.load_cases_x.checkboxes["Push Modal X"].setChecked(False)

    dialog.start_import()

    [worker] = _Worker.created
    assert worker.kwargs["selected_load_cases_x"] == ["Push Uniform X"]
    assert worker.kwargs["selected_load_cases_y"] == ["Push Modal Y"]
    assert not dialog.load_cases_x.isEnabled() and not dialog.load_cases_y.isEnabled()

    monkeypatch.setattr(pushover_dialog.QMessageBox, "critical", lambda *a: None)
    dialog.on_import_error("boom")
    assert dialog.load_cases_x.isEnabled() and dialog.load_cases_y.isEnabled()
