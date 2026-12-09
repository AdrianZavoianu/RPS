"""Tests for Export dialogs and their decomposed modules."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


class TestExportDialogImports:
    """Tests for import compatibility."""

    def test_imports_from_package(self):
        """Test that export classes can be imported from the package."""
        from gui.export import ComprehensiveExportDialog
        from gui.export import ExportProjectExcelDialog
        from gui.export import ComprehensiveExportWorker
        from gui.export import ExportProjectExcelWorker

        assert ComprehensiveExportDialog is not None
        assert ExportProjectExcelDialog is not None
        assert ComprehensiveExportWorker is not None
        assert ExportProjectExcelWorker is not None


class TestExportWorkers:
    """Tests for export worker classes."""

    def test_comprehensive_worker_inherits_qthread(self):
        """Test that ComprehensiveExportWorker inherits from QThread."""
        from gui.export import ComprehensiveExportWorker
        from PyQt6.QtCore import QThread

        assert issubclass(ComprehensiveExportWorker, QThread)

    def test_comprehensive_export_worker_runs(self):
        """Test that comprehensive worker routes to combined export."""
        from gui.export.comprehensive_worker import ComprehensiveExportWorker

        worker = ComprehensiveExportWorker(
            context=MagicMock(session=MagicMock()),
            result_service=MagicMock(),
            result_set_ids=[1],
            result_types=["Drifts"],
            format_type="excel",
            is_combined=True,
            output_file=Path("out.xlsx"),
            output_folder=Path("C:/tmp"),
            analysis_context="NLTHA",
        )

        with (
            patch.object(ComprehensiveExportWorker, "_export_combined") as combined,
            patch.object(ComprehensiveExportWorker, "_export_per_file") as per_file,
        ):
            worker.run()
            combined.assert_called_once()
            per_file.assert_not_called()


class TestExportDialogs:
    """Tests for export dialog classes."""

    def test_project_export_completion_names_both_files(self, qt_app, monkeypatch, tmp_path):
        from gui.export.project_excel_dialog import ExportProjectExcelDialog, QMessageBox

        dialog = ExportProjectExcelDialog(MagicMock(), MagicMock(), "Synthetic export")
        output = tmp_path / "project.v0.xlsx"
        messages = []
        monkeypatch.setattr(
            QMessageBox, "information", lambda parent, title, text: messages.append(text)
        )
        dialog._on_finished(True, "Export succeeded", str(output))
        assert len(messages) == 1
        assert str(output) in messages[0]
        assert str(output.with_suffix(".result-package.json")) in messages[0]
        assert dialog.result() == dialog.DialogCode.Accepted

    def test_project_export_failure_keeps_dialog_open(self, qt_app, monkeypatch):
        from gui.export.project_excel_dialog import ExportProjectExcelDialog, QMessageBox

        dialog = ExportProjectExcelDialog(MagicMock(), MagicMock(), "Synthetic export")
        errors = []
        monkeypatch.setattr(
            QMessageBox, "critical", lambda parent, title, text: errors.append(text)
        )
        dialog._on_finished(False, "sidecar write denied", "")
        assert errors == ["sidecar write denied"]
        assert dialog.result() != dialog.DialogCode.Accepted

    def test_comprehensive_dialog_inherits_qdialog(self):
        """Test that ComprehensiveExportDialog inherits from QDialog."""
        from gui.export import ComprehensiveExportDialog
        from PyQt6.QtWidgets import QDialog

        assert issubclass(ComprehensiveExportDialog, QDialog)

    def test_export_format_selection(self, qt_app, monkeypatch):
        """CSV disables combine option; Excel re-enables it."""
        from gui.export.comprehensive_dialog import ComprehensiveExportDialog

        def fake_discover_sets(self):
            self.available_result_sets = [(1, "Set1")]

        def fake_discover_types(self):
            self.available_types = {"global": ["Drifts"], "element": [], "joint": []}

        monkeypatch.setattr(ComprehensiveExportDialog, "_discover_result_sets", fake_discover_sets)
        monkeypatch.setattr(
            ComprehensiveExportDialog, "_discover_result_types", fake_discover_types
        )

        context = SimpleNamespace(name="TestProject", session=MagicMock())
        dialog = ComprehensiveExportDialog(
            context=context,
            result_service=MagicMock(),
            current_result_set_id=1,
            project_name="TestProject",
            analysis_context="NLTHA",
        )

        dialog.csv_radio.setChecked(True)
        assert dialog.combine_check.isEnabled() is False
        assert dialog.combine_check.isChecked() is False

        dialog.excel_radio.setChecked(True)
        assert dialog.combine_check.isEnabled() is True

    def test_result_set_filtering_by_context(self, qt_app, monkeypatch):
        """Discovery receives analysis_context when populating result sets."""
        from gui.export import comprehensive_dialog

        class DummyDiscovery:
            def __init__(self, session):
                self.calls = []

            def discover_result_sets(self, project_name, analysis_context):
                self.calls.append(("sets", project_name, analysis_context))
                if analysis_context == "Pushover":
                    return [SimpleNamespace(id=2, name="PO")]
                return [SimpleNamespace(id=1, name="NLTHA")]

            def discover_result_types(self, result_set_ids, analysis_context):
                self.calls.append(("types", tuple(result_set_ids), analysis_context))
                return SimpleNamespace(global_types=["Drifts"], element_types=[], joint_types=[])

        monkeypatch.setattr(comprehensive_dialog, "ExportDiscoveryService", DummyDiscovery)

        context = SimpleNamespace(name="TestProject", session=MagicMock())
        dialog = comprehensive_dialog.ComprehensiveExportDialog(
            context=context,
            result_service=MagicMock(),
            current_result_set_id=2,
            project_name="TestProject",
            analysis_context="Pushover",
        )

        assert dialog.available_result_sets == [(2, "PO")]
        assert ("sets", "TestProject", "Pushover") in dialog.discovery_service.calls

    def test_new_result_families_expand_to_every_cached_export_type(self, qt_app, monkeypatch):
        """Wall hinges and both reaction envelopes reach the worker unchanged."""
        from gui.export import comprehensive_dialog

        monkeypatch.setattr(
            comprehensive_dialog.ComprehensiveExportDialog,
            "_discover_result_sets",
            lambda self: setattr(self, "available_result_sets", [(1, "DES")]),
        )
        monkeypatch.setattr(
            comprehensive_dialog.ComprehensiveExportDialog,
            "_discover_result_types",
            lambda self: setattr(
                self,
                "available_types",
                {
                    "global": [],
                    "element": ["WallShearHinges"],
                    "joint": ["JointReactions", "JointDrifts", "JointAccelerations"],
                },
            ),
        )

        class DataServiceStub:
            def __init__(self, session):
                pass

            def get_available_types(self, result_set_ids):
                from services.data_access import AvailableResultTypes

                return AvailableResultTypes(
                    global_types=[],
                    element_types=["WallShearHinges_Displacement"],
                    joint_types=[
                        "JointReactions_Max",
                        "JointReactions_Min",
                        "JointDrifts_X",
                        "JointDrifts_Y",
                        "JointAccelerations_X",
                        "JointAccelerations_Y",
                    ],
                )

        monkeypatch.setattr(comprehensive_dialog, "DataAccessService", DataServiceStub)
        dialog = comprehensive_dialog.ComprehensiveExportDialog(
            context=SimpleNamespace(name="TestProject", session=MagicMock()),
            result_service=MagicMock(),
            current_result_set_id=1,
            project_name="TestProject",
            analysis_context="NLTHA",
        )

        assert set(dialog._get_selected_result_types()) == {
            "WallShearHinges_Displacement",
            "JointReactions_Max",
            "JointReactions_Min",
            "JointDrifts_X",
            "JointDrifts_Y",
            "JointAccelerations_X",
            "JointAccelerations_Y",
        }
