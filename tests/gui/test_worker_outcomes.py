"""Import and export workers report failed items; a partial result warns and stays open (R5).

GUI modules are imported inside the tests: importing them while pytest collects, before the
qt_app fixture creates the QApplication, makes Qt abort later in the run.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest


def _drifts():
    data = pd.DataFrame({"Story": ["L2", "L1"], "TH01": [0.2, 0.1]})
    return SimpleNamespace(data=data, load_case_columns=["TH01"])


def _export(tmp_path, monkeypatch, get_standard_dataset):
    from gui.export import comprehensive_worker
    from gui.export.comprehensive_worker import ComprehensiveExportWorker

    monkeypatch.setattr(
        comprehensive_worker.DataAccessService,
        "get_result_set_names",
        lambda self, ids: {1: "DES"},
    )
    monkeypatch.setattr(
        comprehensive_worker.ExportService,
        "prepare_dataset_for_export",
        lambda self, dataset, result_type: dataset.data,
    )
    worker = ComprehensiveExportWorker(
        context=MagicMock(session=MagicMock()),
        result_service=SimpleNamespace(get_standard_dataset=get_standard_dataset),
        result_set_ids=[1],
        result_types=["Drifts_X", "Accelerations_X"],
        format_type="excel",
        is_combined=True,
        output_file=tmp_path / "out.xlsx",
        output_folder=tmp_path,
        analysis_context="NLTHA",
    )
    outcomes = []
    worker.finished.connect(lambda *args: outcomes.append(args))
    worker.run()
    [outcome] = outcomes
    return outcome


def test_export_reports_a_failed_type_as_an_error(qt_app, tmp_path, monkeypatch):
    def get_standard_dataset(result_type, direction, result_set_id, is_pushover):
        if result_type == "Accelerations":
            raise RuntimeError("cache unreadable")
        return _drifts()

    success, message, path, errors = _export(tmp_path, monkeypatch, get_standard_dataset)

    assert success and path == str(tmp_path / "out.xlsx")
    assert errors == ["DES - Accelerations_X: cache unreadable"]
    assert "Accelerations" not in message  # not listed as "no data"


def test_export_without_failures_has_no_errors(qt_app, tmp_path, monkeypatch):
    outcome = _export(tmp_path, monkeypatch, lambda *args, **kwargs: _drifts())

    assert outcome[0] is True and outcome[3] == []


@pytest.fixture
def export_dialog(qt_app, monkeypatch):
    from gui.export.comprehensive_dialog import ComprehensiveExportDialog, QMessageBox

    shown = []
    for kind in ("information", "warning", "critical"):
        monkeypatch.setattr(
            QMessageBox,
            kind,
            lambda parent, title, text, kind=kind: shown.append((kind, title, text)),
        )

    def discover_sets(self):
        self.available_result_sets = [(1, "DES")]

    def discover_types(self):
        self.available_types = {"global": ["Drifts"], "element": [], "joint": []}

    monkeypatch.setattr(ComprehensiveExportDialog, "_discover_result_sets", discover_sets)
    monkeypatch.setattr(ComprehensiveExportDialog, "_discover_result_types", discover_types)
    dialog = ComprehensiveExportDialog(
        context=SimpleNamespace(name="P", session=MagicMock()),
        result_service=MagicMock(),
        current_result_set_id=1,
        project_name="P",
    )
    shown.clear()
    return dialog, shown


def test_export_dialog_warns_and_stays_open_on_errors(export_dialog):
    dialog, shown = export_dialog

    dialog._on_finished(True, "Exported 1 sheet", "out.xlsx", ["DES - Accelerations_X: boom"])

    [(kind, title, text)] = shown
    assert kind == "warning" and "DES - Accelerations_X: boom" in text
    assert dialog.result() != dialog.DialogCode.Accepted


def test_export_dialog_closes_on_a_clean_export(export_dialog):
    dialog, shown = export_dialog

    dialog._on_finished(True, "Exported 2 sheets", "out.xlsx", [])

    assert [kind for kind, _, _ in shown] == ["information"]
    assert dialog.result() == dialog.DialogCode.Accepted


def test_pushover_import_keeps_going_past_a_failed_importer(qt_app):
    from gui.dialogs.import_.pushover_global_import_workers import PushoverImportWorker

    worker = PushoverImportWorker.__new__(PushoverImportWorker)
    combined = {"x_drifts": 4, "errors": []}

    class Failing:
        def import_all(self):
            raise ValueError("Pier Forces: no 'V2' column")

    class Working:
        def import_all(self):
            return {"x_v2_shears": 3, "errors": []}

    worker._run_importer(combined, "Walls", Path("walls.xlsx"), Failing())
    worker._run_importer(combined, "Column shears", Path("cols.xlsx"), Working())

    assert combined["errors"] == ["Walls (walls.xlsx): Pier Forces: no 'V2' column"]
    assert combined["x_v2_shears"] == 3 and combined["x_drifts"] == 4
