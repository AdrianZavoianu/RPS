"""Tests for import dialogs and base helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from gui.dialogs.import_.folder_import_dialog import FolderImportDialog
from gui.dialogs.load_case.existing_data_conflict_dialog import ExistingDataConflictDialog
from gui.dialogs.import_.pushover_import_dialog import PushoverImportDialog
from gui.dialogs.import_.time_history_import_dialog import TimeHistoryImportDialog
from processing.import_preparation import PrescanResult


def test_folder_import_dialog_setup_ui(qt_app):
    """Dialog builds core widgets and starts disabled."""
    dialog = FolderImportDialog()

    assert dialog.import_btn.isEnabled() is False
    assert dialog.folder_input is not None
    assert dialog.result_set_input is not None
    assert dialog.load_case_list.checkboxes == {}
    assert dialog.load_case_list.select_all_btn.isEnabled() is False


def test_folder_import_dialog_prescan(qt_app):
    """Prescan results populate load case checkboxes."""
    dialog = FolderImportDialog()

    prescan = PrescanResult(
        file_load_cases={
            "file1.xlsx": {
                "Story Drifts": ["DES_X", "DES_Y"],
                "Story Forces": ["MCE_X"],
            },
            "file2.xlsx": {"Story Drifts": ["DES_X"]},
        },
        files_scanned=2,
    )

    dialog._on_scan_finished(prescan)

    assert dialog.load_case_list.selected() == ["DES_X", "DES_Y", "MCE_X"]
    assert dialog.load_case_list.select_all_btn.isEnabled() is True
    assert dialog.load_case_list.select_none_btn.isEnabled() is True


def test_folder_import_requires_a_ticked_load_case(qt_app, tmp_path):
    """Import stays disabled while no load case is ticked (no import-everything fallback)."""
    with patch.object(FolderImportDialog, "_get_validation_context", return_value=None):
        dialog = FolderImportDialog()
        dialog.folder_path = tmp_path
        dialog._excel_files = [tmp_path / "file1.xlsx"]
        dialog.project_input.setText("Tower")
        dialog.result_set_input.setText("DES")
        dialog._on_scan_finished(
            PrescanResult(
                file_load_cases={"file1.xlsx": {"Story Drifts": ["DES_X", "DES_Y"]}},
                files_scanned=1,
            )
        )
        assert dialog.import_btn.isEnabled() is True

        dialog.load_case_list.select_none_btn.click()
        assert dialog.import_btn.isEnabled() is False

        dialog.load_case_list.checkboxes["DES_Y"].setChecked(True)
        assert dialog.import_btn.isEnabled() is True


def test_folder_import_start_refuses_without_ticked_load_case(qt_app, tmp_path):
    """start_import never launches a worker when nothing is ticked."""
    with (
        patch.object(FolderImportDialog, "_get_validation_context", return_value=None),
        patch("gui.dialogs.import_.folder_import_dialog.ensure_project_context") as ensure_context,
        patch("gui.dialogs.import_.folder_import_dialog.result_set_exists", return_value=False),
    ):
        ensure_context.return_value.name = "Tower"
        dialog = FolderImportDialog()
        dialog.folder_path = tmp_path
        dialog._excel_files = [tmp_path / "file1.xlsx"]
        dialog.project_input.setText("Tower")
        dialog.result_set_input.setText("DES")

        dialog.start_import()

    assert dialog.import_worker is None
    assert "Tick at least one load case" in dialog.log_output.toPlainText()
    assert dialog.import_btn.isEnabled() is True


def test_existing_data_conflict_dialog_returns_result_type_resolution(qt_app):
    """Existing data conflicts can be resolved per load case and result type."""
    dialog = ExistingDataConflictDialog({"LC1": {"Story Drifts", "Story Forces"}})

    for button in dialog.button_groups[("LC1", "Story Forces")].buttons():
        if button.property("action") == "replace":
            button.setChecked(True)

    resolution = dialog.get_resolution()

    assert resolution["LC1"]["Story Drifts"] == "keep"
    assert resolution["LC1"]["Story Forces"] == "replace"


def test_existing_data_conflict_dialog_applies_action_by_result_type(qt_app):
    """Bulk result-type actions apply across all conflicting load cases."""
    dialog = ExistingDataConflictDialog(
        {
            "LC1": {"Story Drifts", "Story Forces"},
            "LC2": {"Story Drifts", "Story Forces"},
        }
    )

    dialog._set_result_type_options("Story Forces", "replace")
    resolution = dialog.get_resolution()

    assert resolution["LC1"]["Story Drifts"] == "keep"
    assert resolution["LC2"]["Story Drifts"] == "keep"
    assert resolution["LC1"]["Story Forces"] == "replace"
    assert resolution["LC2"]["Story Forces"] == "replace"


def test_pushover_import_dialog_validation(qt_app):
    """Missing required fields trigger warnings."""
    dialog = PushoverImportDialog(
        project_id=1,
        project_name="Test",
        session_factory=lambda: None,
    )

    with patch("gui.dialogs.import_.pushover_import_dialog.QMessageBox.warning") as warn:
        dialog._on_import()
        dialog.file_path = Path("fake.xlsx")
        dialog._on_import()
        dialog.result_set_edit.setText("RS1")
        dialog._on_import()

        assert warn.call_args_list[0][0][1] == "No File"
        assert warn.call_args_list[1][0][1] == "No Result Set"
        assert warn.call_args_list[2][0][1] == "No Base Story"


def test_time_history_import_dialog_load_cases(qt_app, monkeypatch):
    """Scan results populate load case list and enable import."""
    monkeypatch.setattr(TimeHistoryImportDialog, "_load_result_sets", lambda self: None)
    dialog = TimeHistoryImportDialog(
        project_id=1,
        project_name="Test",
        session_factory=lambda: None,
    )

    dialog.folder_path = Path("C:/tmp")
    dialog.result_set_combo.addItem("DES", 1)
    dialog.result_set_combo.setCurrentIndex(0)

    file_load_cases = {
        "C:/tmp/th01.xlsx": "TH01",
        "C:/tmp/th02.xlsx": "TH02",
    }

    dialog._on_scan_finished(file_load_cases, {})

    assert dialog.load_case_list.selected() == ["TH01", "TH02"]
    assert dialog.import_btn.isEnabled() is True


def test_pushover_scan_worker_detects_soil_pressure_files(tmp_path):
    """PushoverScanWorker detects standalone soil pressure files."""
    import pandas as pd

    from gui.dialogs.import_.pushover_global_import_workers import PushoverScanWorker

    soil_file = tmp_path / "Soil_Pressures.xlsx"
    rows = [["TABLE: Soil Pressures", None], ["Output Case", "Pressure"], [None, "kN/m2"]]
    rows += [["Push_X+", 1.0], ["Push_Y+", 2.0]]
    pd.DataFrame(rows).to_excel(soil_file, sheet_name="Soil Pressures", header=False, index=False)

    worker = PushoverScanWorker(tmp_path)
    captured = {}
    errors = []
    worker.finished.connect(lambda res: captured.update(res))
    worker.error.connect(lambda err: errors.append(err))
    worker.run()

    assert not errors
    assert captured["soil_pressure_files"] == [soil_file]
    assert captured["global_files"] == [] and captured["column_files"] == []
    assert captured["load_cases_x"] == ["Push_X+"]
    assert captured["load_cases_y"] == ["Push_Y+"]


def test_pushover_import_worker_imports_soil_pressure_files(monkeypatch, tmp_path):
    """PushoverImportWorker runs PushoverSoilPressureImporter on soil_pressure_files."""
    from gui.dialogs.import_.pushover_global_import_workers import PushoverImportWorker
    from processing.pushover.pushover_soil_pressure_importer import PushoverSoilPressureImporter

    soil_file = tmp_path / "Soil_Pressures.xlsx"
    imported_files = []

    def mock_import_all(self):
        imported_files.append(self.file_path)
        return {"x_soil_pressures": 10, "y_soil_pressures": 10}

    monkeypatch.setattr(PushoverSoilPressureImporter, "import_all", mock_import_all)

    class DummyResultSet:
        id = 42

    class DummySession:
        def commit(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(
        "processing.pushover.pushover_folder.ensure_pushover_result_set",
        lambda session, project_id, name: DummyResultSet(),
    )

    worker = PushoverImportWorker(
        project_id=1,
        session_factory=lambda: DummySession(),
        folder_path=tmp_path,
        result_set_name="Push",
        global_files=[],
        wall_files=[],
        column_files=[],
        beam_files=[],
        brace_files=[],
        selected_load_cases_x=["Push_X+"],
        selected_load_cases_y=["Push_Y+"],
        soil_pressure_files=[soil_file],
    )

    captured_stats = {}
    worker.finished.connect(lambda stats: captured_stats.update(stats))
    worker.run()

    assert soil_file in imported_files
    assert captured_stats.get("x_soil_pressures") == 10
    assert captured_stats.get("y_soil_pressures") == 10
