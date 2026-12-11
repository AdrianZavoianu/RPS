"""Tests for RenameDialog, ManageResultsDialog, and tree browser context menu actions."""

from unittest.mock import MagicMock
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog, QPushButton, QWidget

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


def _manage_dialog(monkeypatch, parent=None):
    mock_service = MagicMock()
    mock_service.get_result_sets.return_value = [
        ResultSetInfo(id=1, name="DES", analysis_type="NLTHA", created_at=None),
        ResultSetInfo(id=2, name="MCE", analysis_type="NLTHA", created_at=None),
    ]
    mock_service.get_comparison_sets.return_value = []
    mock_service.get_comparison_sets_using_result_set.return_value = []
    monkeypatch.setattr(
        "gui.dialogs.manage_results_dialog.DataAccessService",
        lambda session_factory: mock_service,
    )
    return ManageResultsDialog(project_id=10, session_factory=None, parent=parent), mock_service


def test_manage_results_dialog_enter_runs_done(qt_app, monkeypatch, dispose_after):
    """Two primary buttons: Enter closes with Done, it never opens Create Comparison."""
    dialog, _ = _manage_dialog(monkeypatch, parent=None)
    dispose_after(dialog)
    opened = MagicMock(return_value=QDialog.DialogCode.Rejected)
    monkeypatch.setattr("gui.dialogs.manage_results_dialog.ComparisonSetDialog", MagicMock())
    monkeypatch.setattr("gui.dialogs.manage_results_dialog.show_dialog_with_blur", opened)
    (done_btn,) = [b for b in dialog.findChildren(QPushButton) if b.text() == "Done"]
    for tab in (0, 1):
        dialog.tabs.setCurrentIndex(tab)
        dialog.show()
        qt_app.processEvents()
        table = dialog.rs_table if tab == 0 else dialog.cs_table
        table.setFocus()

        QTest.keyClick(table, Qt.Key.Key_Return)
        qt_app.processEvents()

        assert done_btn.isDefault()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert not dialog.isVisible()
        dialog.setResult(0)
    opened.assert_not_called()


class _ProjectWindowStub(QWidget):
    """Parent whose result-service caches fail on any call."""

    def __init__(self):
        super().__init__()
        self.result_service = MagicMock()
        self.result_service.invalidate_result_set.side_effect = RuntimeError("cache broken")
        self.result_service.invalidate_comparison_cache.side_effect = RuntimeError("cache broken")


def test_delete_result_set_completes_without_touching_window_caches(qt_app, monkeypatch):
    """The window refreshes all caches when the dialog closes (open_manage_results), so a
    delete neither depends on nor hides a failure in the window's caches."""
    parent = _ProjectWindowStub()
    dialog, service = _manage_dialog(monkeypatch, parent=parent)
    service.delete_result_set.return_value = True
    monkeypatch.setattr("gui.dialogs.manage_results_dialog._confirm_delete", lambda *a: True)
    critical = MagicMock()
    warning = MagicMock()
    monkeypatch.setattr("gui.dialogs.manage_results_dialog.QMessageBox.critical", critical)
    monkeypatch.setattr("gui.dialogs.manage_results_dialog.QMessageBox.warning", warning)
    loads_before = service.get_result_sets.call_count

    dialog._delete_result_set(ResultSetInfo(id=1, name="DES", analysis_type="NLTHA"))

    service.delete_result_set.assert_called_once_with(1)
    assert dialog.has_changes is True
    assert service.get_result_sets.call_count > loads_before
    critical.assert_not_called()
    warning.assert_not_called()
    assert parent.result_service.method_calls == []


def test_comparison_set_changes_leave_window_caches_to_the_close_refresh(qt_app, monkeypatch):
    parent = _ProjectWindowStub()
    dialog, service = _manage_dialog(monkeypatch, parent=parent)
    monkeypatch.setattr("gui.dialogs.manage_results_dialog._confirm_delete", lambda *a: True)
    critical = MagicMock()
    monkeypatch.setattr("gui.dialogs.manage_results_dialog.QMessageBox.critical", critical)

    dialog._delete_comparison_set(
        ComparisonSetInfo(id=100, name="COM1", result_set_ids=[1, 2], result_types=["Drifts"])
    )

    service.delete_comparison_set.assert_called_once_with(100)
    assert dialog.has_changes is True
    critical.assert_not_called()
    assert parent.result_service.method_calls == []


def test_open_manage_results_refreshes_the_window_after_changes(qt_app, monkeypatch):
    from gui.project_detail import management_actions

    for has_changes in (True, False):
        window = MagicMock()

        class _Dialog:
            def __init__(self, **kwargs):
                self.has_changes = has_changes

        monkeypatch.setattr(management_actions, "ManageResultsDialog", _Dialog)
        monkeypatch.setattr(management_actions, "show_dialog_with_blur", lambda d, w: 0)

        management_actions.open_manage_results(window)

        refreshed = [
            window.session.expire_all.called,
            window.result_service.invalidate_all.called,
            window.load_project_data.called,
        ]
        assert refreshed == [has_changes] * 3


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


def test_rename_dialog_enter_with_empty_name_warns_once(qt_app, monkeypatch, dispose_after):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    dialog = RenameDialog(current_name="")
    dispose_after(dialog)
    warnings = []
    monkeypatch.setattr(
        "gui.dialogs.rename_dialog.QMessageBox.warning", lambda *a, **k: warnings.append(a)
    )
    dialog.show()
    QTest.keyClick(dialog.name_input, Qt.Key.Key_Return)

    assert len(warnings) == 1
    assert dialog.result() != dialog.DialogCode.Accepted
