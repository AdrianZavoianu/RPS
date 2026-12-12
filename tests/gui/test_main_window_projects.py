"""Main window Projects page: filter/sort controls and visible feedback for project actions."""

from datetime import datetime
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton

from gui import main_window as main_window_module
from gui.controllers.project_controller import ProjectController
from gui.main_window import MainWindow
from gui.project_grid_widget import SORT_NAME

PROJECTS = [
    ("Tower A", "Hamilton retrofit", datetime(2026, 5, 1)),
    ("Boulcott St", None, datetime(2026, 3, 1)),
]


def _summary(name, description, created_at):
    context = SimpleNamespace(name=name, description=description, created_at=created_at)
    return SimpleNamespace(context=context, load_cases=2, stories=5, error=None)


@pytest.fixture
def catalog(monkeypatch):
    """The projects the controller lists; tests append to it to simulate a new project."""
    rows = list(PROJECTS)
    monkeypatch.setattr(
        ProjectController, "list_summaries", lambda self: [_summary(*row) for row in rows]
    )
    return rows


@pytest.fixture
def boxes(monkeypatch):
    """Record message boxes instead of showing them."""
    shown = []

    def recorder(kind, answer=None):
        def record(parent, title, text, *args, **kwargs):
            shown.append((kind, title, text))
            return answer

        return record

    box = main_window_module.QMessageBox
    monkeypatch.setattr(box, "information", recorder("information"))
    monkeypatch.setattr(box, "warning", recorder("warning"))
    monkeypatch.setattr(box, "critical", recorder("critical"))
    monkeypatch.setattr(box, "question", recorder("question", box.StandardButton.Yes))
    return shown


@pytest.fixture
def window(qt_app, isolated_application_storage, catalog):
    isolated_application_storage("main-window")
    win = MainWindow()
    win.resize(1200, 800)
    win.show()
    QTest.qWaitForWindowExposed(win)
    yield win
    win.close()
    win.deleteLater()


def _activate(widget):
    widget.activateWindow()
    assert QTest.qWaitForWindowActive(widget)
    QApplication.processEvents()


# ---------------------------------------------------------------------------
# Filter and sort controls
# ---------------------------------------------------------------------------


def test_ctrl_f_from_another_page_shows_projects_and_focuses_the_filter(window):
    window.project_filter_edit.setText("tower")
    window._show_home()
    _activate(window)

    QTest.keyClick(window, Qt.Key.Key_F, Qt.KeyboardModifier.ControlModifier)

    assert window.stack.currentWidget() is window.projects_page
    assert window.project_filter_edit.hasFocus()
    assert window.project_filter_edit.selectedText() == "tower"


def test_typing_filters_the_grid_and_escape_clears_it(window):
    _activate(window)
    window.project_filter_edit.setFocus()

    QTest.keyClicks(window.project_filter_edit, "hamilton")
    assert window.project_grid.visible_project_names() == ["Tower A"]

    QTest.keyClick(window.project_filter_edit, Qt.Key.Key_Escape)

    assert window.project_filter_edit.text() == ""
    assert window.project_grid.visible_project_names() == ["Tower A", "Boulcott St"]
    open_button = window.project_grid.findChildren(QPushButton, "cardPrimaryAction")[0]
    assert QApplication.focusWidget() is open_button


@pytest.mark.parametrize("key", [Qt.Key.Key_Down, Qt.Key.Key_Return])
def test_down_or_enter_in_the_filter_moves_to_the_first_card(window, key):
    _activate(window)
    window.project_filter_edit.setFocus()
    QTest.keyClicks(window.project_filter_edit, "tower")

    QTest.keyClick(window.project_filter_edit, key)

    focused = QApplication.focusWidget()
    assert focused.objectName() == "cardPrimaryAction"
    assert window.project_grid.isAncestorOf(focused)


def test_down_with_no_matches_keeps_focus_in_the_filter(window):
    _activate(window)
    window.project_filter_edit.setFocus()
    QTest.keyClicks(window.project_filter_edit, "zzz")

    QTest.keyClick(window.project_filter_edit, Qt.Key.Key_Down)

    assert window.project_filter_edit.hasFocus()


def test_sort_control_reorders_the_grid_and_survives_a_refresh(window, catalog):
    assert window.project_grid.visible_project_names() == ["Tower A", "Boulcott St"]
    index = window.project_sort_combo.findData(SORT_NAME)
    window.project_sort_combo.setCurrentIndex(index)
    assert window.project_grid.visible_project_names() == ["Boulcott St", "Tower A"]

    # Oldest project, so it is first only because the Name sort is still in force
    catalog.append(("Alpha", None, datetime(2025, 1, 1)))
    window._refresh_projects()

    assert window.project_grid.visible_project_names() == ["Alpha", "Boulcott St", "Tower A"]


# ---------------------------------------------------------------------------
# Feedback for project actions (the status bar is hidden, so nothing may rely on it)
# ---------------------------------------------------------------------------


def test_creating_a_project_confirms_it_in_a_message_box(window, catalog, boxes, monkeypatch):
    monkeypatch.setattr(main_window_module.CreateProjectDialog, "exec", lambda self: 1)
    monkeypatch.setattr(
        main_window_module.CreateProjectDialog,
        "get_project_data",
        lambda self: ("Podium", "Lower levels"),
    )
    monkeypatch.setattr(ProjectController, "get_context", lambda self, name: None)

    def ensure(self, name, description):
        catalog.append((name, description, datetime(2026, 7, 1)))
        return SimpleNamespace(name=name)

    monkeypatch.setattr(ProjectController, "ensure_context", ensure)

    window._on_create_project()

    assert boxes == [("information", "Project Created", "Project 'Podium' was created.")]
    assert "Podium" in window.project_grid.visible_project_names()
    assert window.statusBar().currentMessage() == ""


def test_creating_a_project_with_a_taken_name_says_so_and_creates_nothing(
    window, boxes, monkeypatch
):
    monkeypatch.setattr(main_window_module.CreateProjectDialog, "exec", lambda self: 1)
    monkeypatch.setattr(
        main_window_module.CreateProjectDialog,
        "get_project_data",
        lambda self: ("Tower A", None),
    )
    monkeypatch.setattr(
        ProjectController, "get_context", lambda self, name: SimpleNamespace(name=name)
    )
    ensured = []
    monkeypatch.setattr(
        ProjectController, "ensure_context", lambda self, *args: ensured.append(args)
    )

    window._on_create_project()

    assert ensured == []
    assert boxes == [
        (
            "warning",
            "Project Exists",
            "A project named 'Tower A' already exists. Nothing was created.",
        )
    ]
    assert window.statusBar().currentMessage() == ""


def test_deleting_a_project_reports_once_in_a_message_box(window, catalog, boxes, monkeypatch):
    def delete(self, name):
        catalog[:] = [row for row in catalog if row[0] != name]
        return True

    monkeypatch.setattr(ProjectController, "delete_project", delete)

    window._delete_project("Tower A")

    assert [kind for kind, _, _ in boxes] == ["question", "information"]
    assert boxes[1][1] == "Project Deleted"
    assert window.project_grid.visible_project_names() == ["Boulcott St"]
    assert window.statusBar().currentMessage() == ""


def test_importing_a_project_relies_on_the_dialogs_own_confirmation(window, monkeypatch):
    from PyQt6.QtWidgets import QFileDialog

    from gui.dialogs.import_ import import_project_dialog

    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", staticmethod(lambda *args: ("C:/x/project.xlsx", ""))
    )

    class FakeImportDialog:
        def __init__(self, path, parent):
            pass

        def exec(self):
            return 1

    monkeypatch.setattr(import_project_dialog, "ImportProjectDialog", FakeImportDialog)

    window._on_import_project()

    assert window.statusBar().currentMessage() == ""


def test_opening_a_project_shows_its_window_and_reopening_raises_it(window, monkeypatch):
    shown = []

    class FakeDetailWindow:
        def __init__(self, runtime, parent):
            self.destroyed = SimpleNamespace(connect=lambda slot: None)

        def show(self):
            shown.append("show")

        showMaximized = show

        def raise_(self):
            shown.append("raise")

        def activateWindow(self):
            shown.append("activate")

    monkeypatch.setattr(main_window_module, "ProjectDetailWindow", FakeDetailWindow)
    monkeypatch.setattr(
        ProjectController, "get_context", lambda self, name: SimpleNamespace(name=name)
    )
    monkeypatch.setattr(ProjectController, "build_runtime", lambda self, context: object())

    window._open_project_detail("Tower A")
    window._open_project_detail("Tower A")

    assert shown == ["show", "raise", "activate"]
    assert window.statusBar().currentMessage() == ""


# ---------------------------------------------------------------------------
# Copied project folders (docs/PLAN-portable-data.md P4)
# ---------------------------------------------------------------------------


def test_a_copied_folder_is_registered_from_its_card(
    qt_app, isolated_application_storage, boxes, tmp_path
):
    import shutil

    from database.session import dispose_project_engine
    from services.project_service import ensure_project_context

    isolated_application_storage("source")
    source = ensure_project_context("Willis St", "Copied from another machine")
    dispose_project_engine(source.db_path)
    root = isolated_application_storage("copy-target")
    shutil.copytree(source.db_path.parent, root / "projects" / source.slug)

    win = MainWindow()
    win.resize(1200, 800)
    win.show()
    try:
        win._show_projects()
        assert win.register_all_button.isVisible()
        assert win.register_all_button.text() == "Register all (1)"
        (register,) = [
            button
            for button in win.project_grid.findChildren(QPushButton)
            if button.text() == "Register"
        ]
        assert win.project_grid.findChildren(QPushButton, "cardDeleteAction") == []

        register.click()

        assert boxes == []
        assert not win.register_all_button.isVisible()
        assert win.project_grid.visible_project_names() == ["Willis St"]
        assert len(win.project_grid.findChildren(QPushButton, "cardDeleteAction")) == 1
    finally:
        win.close()
        win.deleteLater()
