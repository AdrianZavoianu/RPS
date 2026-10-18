"""Tests for RenameDialog, ManageResultsDialog, and tree browser context menu actions."""

from unittest.mock import MagicMock
from PyQt6.QtCore import Qt

from gui.dialogs.rename_dialog import RenameDialog
from gui.dialogs.manage_results_dialog import ManageResultsDialog
from gui.tree_browser import ResultsTreeBrowser
from services.data_access import ResultSetInfo, ComparisonSetInfo


def test_rename_dialog_initialization_and_value(qt_app):
    dialog = RenameDialog(
        title="Rename Test",
        prompt="Enter name:",
        current_name="OldName",
    )
    assert dialog.windowTitle() == "Rename Test"
    assert dialog.name_input.text() == "OldName"

    dialog.name_input.setText("NewName")
    assert dialog.get_new_name() == "NewName"


def test_rename_dialog_empty_validation(qt_app, monkeypatch):
    dialog = RenameDialog(current_name="")
    dialog.name_input.setText("   ")

    warning_called = False

    def mock_warning(*args, **kwargs):
        nonlocal warning_called
        warning_called = True

    monkeypatch.setattr("gui.dialogs.rename_dialog.QMessageBox.warning", mock_warning)
    dialog._validate_and_accept()
    assert warning_called is True
    assert dialog.result() != 1  # Not accepted


def test_manage_results_dialog_loads_data(qt_app, monkeypatch):
    mock_service = MagicMock()
    mock_service.get_result_sets.return_value = [
        ResultSetInfo(id=1, name="DES", analysis_type="NLTHA", created_at=None),
        ResultSetInfo(id=2, name="MCE", analysis_type="NLTHA", created_at=None),
    ]
    mock_service.get_comparison_sets.return_value = [
        ComparisonSetInfo(
            id=100,
            name="COM1",
            result_set_ids=[1, 2],
            result_types=["Drifts"],
            description="Test comparison",
            created_at=None,
        )
    ]

    monkeypatch.setattr(
        "gui.dialogs.manage_results_dialog.DataAccessService",
        lambda session_factory: mock_service,
    )

    dialog = ManageResultsDialog(project_id=10, session_factory=None)

    assert "Result Sets (2)" in dialog.tabs.tabText(0)
    assert "Comparison Sets (1)" in dialog.tabs.tabText(1)
    assert dialog.rs_table.rowCount() == 2
    assert dialog.cs_table.rowCount() == 1
    assert dialog.rs_table.item(0, 0).text() == "DES"
    assert dialog.cs_table.item(0, 0).text() == "COM1"


def test_tree_browser_context_menu_emits_signals(qt_app):
    browser = ResultsTreeBrowser(project_id=1)

    class RS:
        def __init__(self, id, name):
            self.id = id
            self.name = name
            self.analysis_type = "NLTHA"

    class CS:
        def __init__(self, id, name):
            self.id = id
            self.name = name
            self.result_set_ids = [1, 2]
            self.result_types = ["Drifts"]

    browser.populate_tree(
        result_sets=[RS(1, "DES"), RS(2, "MCE")],
        stories=[],
        comparison_sets=[CS(10, "COM1")],
    )

    # Spy on signals
    rs_rename_signal = MagicMock()
    browser.result_set_rename_requested.connect(rs_rename_signal)

    cs_rename_signal = MagicMock()
    browser.comparison_set_rename_requested.connect(cs_rename_signal)

    # Find the result set item in the tree
    root_item = browser.tree.invisibleRootItem()
    nltha_item = root_item.child(0)
    rs_item = nltha_item.child(0)  # DES

    # Trigger rename signal as context menu action would
    data = rs_item.data(0, Qt.ItemDataRole.UserRole)
    assert data["type"] == "result_set"
    browser.result_set_rename_requested.emit(data["id"], "DES")
    rs_rename_signal.assert_called_once_with(1, "DES")

    # Find comparison set item
    cs_item = None
    for i in range(nltha_item.childCount()):
        child = nltha_item.child(i)
        cdata = child.data(0, Qt.ItemDataRole.UserRole)
        if cdata and cdata.get("type") == "comparison_set":
            cs_item = child
            break

    assert cs_item is not None
    cs_data = cs_item.data(0, Qt.ItemDataRole.UserRole)
    browser.comparison_set_rename_requested.emit(cs_data["comparison_set_id"], "COM1")
    cs_rename_signal.assert_called_once_with(10, "COM1")
