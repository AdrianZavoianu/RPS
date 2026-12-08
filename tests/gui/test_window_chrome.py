"""Custom window chrome: hit testing, controls state and platform gating.

The Win32 message path is exercised on the real platform only; these tests cover
the pure classification and the Qt-side behaviour on the offscreen platform.
"""

from __future__ import annotations

import pytest
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QPushButton, QWidget

from gui import window_chrome as chrome
from gui.icons.registry import default_registry
from gui.project_detail.header import ProjectHeader


@pytest.mark.parametrize(
    ("x", "y", "expected"),
    [
        (50, 50, chrome.HTCLIENT),
        (2, 50, chrome.HTLEFT),
        (97, 50, chrome.HTRIGHT),
        (50, 1, chrome.HTTOP),
        (50, 98, chrome.HTBOTTOM),
        (1, 1, chrome.HTTOPLEFT),
        (99, 0, chrome.HTTOPRIGHT),
        (0, 99, chrome.HTBOTTOMLEFT),
        (99, 99, chrome.HTBOTTOMRIGHT),
        (8, 8, chrome.HTCLIENT),  # first pixel inside an 8 px border
    ],
)
def test_classify_edge(x, y, expected):
    assert chrome.classify_edge(x, y, 100, 100, 8) == expected


def test_classify_edge_without_border_is_client():
    # Maximized or fixed-size windows pass a zero border: no resize zones at all.
    assert chrome.classify_edge(0, 0, 100, 100, 0) == chrome.HTCLIENT


@pytest.fixture
def header_row(qt_app):
    header = QWidget()
    layout = QHBoxLayout(header)
    layout.setContentsMargins(0, 0, 0, 0)
    label = QLabel("Project")
    button = QPushButton("NLTHA")
    layout.addWidget(label)
    layout.addStretch()
    layout.addWidget(button)
    header.resize(400, 36)
    header.show()
    qt_app.processEvents()
    yield header, label, button
    header.close()


def test_drag_area_excludes_interactive_children(header_row):
    header, label, button = header_row
    on_label = label.mapToGlobal(label.rect().center())
    on_stretch = header.mapToGlobal(QPoint(200, 18))
    on_button = button.mapToGlobal(button.rect().center())
    outside = header.mapToGlobal(QPoint(200, 60))

    assert chrome.is_drag_point(header, on_label)
    assert chrome.is_drag_point(header, on_stretch)
    assert not chrome.is_drag_point(header, on_button)
    assert not chrome.is_drag_point(header, outside)


def test_hidden_header_is_never_a_drag_area(header_row):
    header, _label, _button = header_row
    point = header.mapToGlobal(QPoint(200, 18))
    header.hide()
    assert not chrome.is_drag_point(header, point)


def test_window_control_icons_are_registered(qt_app):
    registry = default_registry()
    for semantic_id in ("window.minimize", "window.maximize", "window.restore", "core.close"):
        assert registry.get(semantic_id).variants


def test_controls_track_maximized_state(qt_app):
    window = QMainWindow()
    controls = chrome.WindowControls(window)
    window.setCentralWidget(controls)
    window.show()
    qt_app.processEvents()
    try:
        assert controls.maximize_button.toolTip() == "Maximize"
        assert controls.maximize_button.accessibleName() == "Maximize"
        assert controls.close_button.accessibleName() == "Close"

        controls.maximize_button.click()
        qt_app.processEvents()
        assert window.isMaximized()
        assert controls.maximize_button.toolTip() == "Restore Down"
        assert controls.maximize_button.icon().name() == "window.restore"

        controls.maximize_button.click()
        qt_app.processEvents()
        assert not window.isMaximized()
        assert controls.maximize_button.icon().name() == "window.maximize"
    finally:
        window.close()


def test_close_button_closes_window(qt_app):
    window = QMainWindow()
    controls = chrome.WindowControls(window)
    window.setCentralWidget(controls)
    window.show()
    qt_app.processEvents()
    controls.close_button.click()
    qt_app.processEvents()
    assert not window.isVisible()


def test_unsupported_platform_keeps_native_frame(qt_app):
    # The offscreen test platform is not the native Windows plugin.
    assert not chrome.native_chrome_supported()
    window = QMainWindow()
    header = QWidget()
    controls = chrome.install_window_chrome(window, header)
    assert controls.isHidden()
    assert not controls.chrome_active
    assert not window.windowFlags() & Qt.WindowType.FramelessWindowHint


def _project_header() -> ProjectHeader:
    noop = lambda *args: None  # noqa: E731
    return ProjectHeader(
        "Demo",
        on_switch_context=noop,
        on_load_nltha=noop,
        on_create_comparison=noop,
        on_export_nltha=noop,
        on_load_pushover_curves=noop,
        on_load_pushover_results=noop,
        on_export_pushover=noop,
        on_export_project=noop,
        on_settings=noop,
    )


def _window_with_header():
    # As in the app: the window owns the header that will hold its controls, so the
    # controls never outlive the window they filter events for.
    window = QMainWindow()
    header = _project_header()
    window.setCentralWidget(header)
    return window, header


def test_project_header_places_controls_last(qt_app):
    window, header = _window_with_header()
    controls = chrome.WindowControls(window)
    controls.chrome_active = True  # as install_window_chrome sets it on Windows
    # A new, never-shown widget reports isHidden(); placement must not depend on it.
    assert controls.isHidden()
    header.add_window_controls(controls)
    layout = header.layout()
    assert layout.itemAt(layout.count() - 1).widget() is controls
    assert layout.contentsMargins().right() == 4


def test_project_header_skips_hidden_controls(qt_app):
    window, header = _window_with_header()
    count = header.layout().count()
    controls = chrome.WindowControls(window)
    header.add_window_controls(controls)
    assert header.layout().count() == count


# ---------------------------------------------------------------------------
# Dialog chrome
# ---------------------------------------------------------------------------


def test_dialog_resizability(qt_app):
    from PyQt6.QtWidgets import QDialog, QVBoxLayout

    resizable = QDialog()
    resizable.setMinimumSize(700, 400)
    assert chrome.dialog_is_resizable(resizable)

    fixed = QDialog()
    fixed.setFixedSize(300, 200)
    assert not chrome.dialog_is_resizable(fixed)

    fixed_layout = QDialog()
    QVBoxLayout(fixed_layout).setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
    assert not chrome.dialog_is_resizable(fixed_layout)


def test_dialog_title_bar_tracks_title_and_width(qt_app):
    from PyQt6.QtWidgets import QDialog

    dialog = QDialog()
    dialog.setWindowTitle("Export Results")
    dialog.resize(640, 300)
    bar = chrome.DialogTitleBar(dialog, None, maximize=False)
    assert bar.title_label.text() == "Export Results"
    assert bar.geometry().width() == 640
    assert bar.height() == chrome.DIALOG_TITLE_HEIGHT
    assert bar.controls.minimize_button.isHidden()
    assert bar.controls.maximize_button.isHidden()
    assert not bar.controls.close_button.isHidden()

    # Resize events reach hidden widgets only when they are shown.
    dialog.show()
    dialog.setWindowTitle("Export Pushover Results")
    dialog.resize(800, 300)
    qt_app.processEvents()
    assert bar.title_label.text() == "Export Pushover Results"
    assert bar.geometry().width() == 800
    dialog.close()


def test_dialog_title_bar_close_rejects(qt_app):
    from PyQt6.QtWidgets import QDialog

    dialog = QDialog()
    bar = chrome.DialogTitleBar(dialog, None, maximize=True)
    assert not bar.controls.maximize_button.isHidden()
    dialog.show()
    qt_app.processEvents()
    bar.controls.close_button.click()
    qt_app.processEvents()
    assert not dialog.isVisible()
    assert dialog.result() == QDialog.DialogCode.Rejected


def test_dialog_chrome_is_a_no_op_off_windows(qt_app):
    from PyQt6.QtWidgets import QDialog

    dialog = QDialog()
    assert chrome.install_dialog_chrome(dialog) is None
    chrome.install_dialog_chrome_filter(qt_app)  # must not install anything offscreen
    dialog.show()
    qt_app.processEvents()
    assert dialog.findChild(chrome.DialogTitleBar) is None
    assert not dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
    dialog.close()


@pytest.fixture
def chrome_enabled(monkeypatch):
    """Run the install logic as on Windows; the hidden dialog never reaches the Win32 calls."""
    monkeypatch.setattr(chrome, "native_chrome_supported", lambda: True)


def _dialog_with_margins(width: int, height: int, margin: int = 24):
    from PyQt6.QtWidgets import QDialog, QLabel, QVBoxLayout

    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.addWidget(QLabel("content"))
    dialog.setMinimumHeight(200)
    dialog.resize(width, height)
    return dialog


def test_dialog_chrome_aligns_title_and_keeps_content_area(qt_app, chrome_enabled):
    dialog = _dialog_with_margins(700, 520)
    bar = chrome.install_dialog_chrome(dialog)

    top = chrome.DIALOG_TITLE_HEIGHT + chrome.DIALOG_CONTENT_GAP
    assert dialog.layout().contentsMargins().top() == top
    # The title row is added on top of the size the dialog asked for.
    grow = top - 24
    assert dialog.height() == 520 + grow
    assert dialog.minimumHeight() == 200 + grow
    # The title starts where the content starts.
    assert bar.layout().contentsMargins().left() == 24
    assert dialog.property("rpsDialogChrome") is True
    assert not bar.controls.maximize_button.isHidden()
    dialog.deleteLater()


def test_narrow_dialog_offers_close_only(qt_app, chrome_enabled):
    dialog = _dialog_with_margins(420, 240)
    bar = chrome.install_dialog_chrome(dialog)
    assert bar.controls.maximize_button.isHidden()
    assert bar.controls.minimize_button.isHidden()
    assert not bar.controls.close_button.isHidden()
    dialog.deleteLater()


def test_window_chrome_on_a_dialog_skips_the_dialog_title_row(qt_app, chrome_enabled):
    from PyQt6.QtWidgets import QDialog, QWidget

    dialog = QDialog()
    header = QWidget(dialog)
    controls = chrome.install_window_chrome(dialog, header, minimize=False)
    assert controls.chrome_active
    assert controls.minimize_button.isHidden()
    assert dialog.property("rpsDialogChrome") is True
    dialog.deleteLater()


def test_short_form_gets_no_maximize(qt_app, chrome_enabled):
    dialog = _dialog_with_margins(760, 300)
    bar = chrome.install_dialog_chrome(dialog)
    assert bar.controls.maximize_button.isHidden()
    dialog.deleteLater()


def test_caption_buttons_keep_their_size_under_dialog_button_rules(qt_app):
    # Regression: the app rule giving QMessageBox buttons a min-width stretched the
    # close button of message boxes to 88px.
    from PyQt6.QtWidgets import QMessageBox

    box = QMessageBox(QMessageBox.Icon.Information, "Saved", "Done.")
    box.setStyleSheet("QMessageBox QPushButton { min-width: 88px; }")
    bar = chrome.DialogTitleBar(box, None, maximize=False)
    box.show()
    qt_app.processEvents()
    assert bar.controls.close_button.size() == chrome.CAPTION_BUTTON_SIZE
    box.close()


def test_maximize_is_decided_at_show_for_dialogs_sized_after_polish(qt_app, chrome_enabled):
    # A dialog that measures its content while it is built is polished (and gets its
    # chrome) before it has its final size.
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QDialog, QLabel, QVBoxLayout

    dialog = QDialog()
    QVBoxLayout(dialog).addWidget(QLabel("content"))
    bar = chrome.install_dialog_chrome(dialog)
    assert bar.controls.maximize_button.isHidden()

    dialog.resize(900, 640)
    # Deliver Show to the bar's filter only: showing for real would reach Win32.
    bar.eventFilter(dialog, QEvent(QEvent.Type.Show))
    assert not bar.controls.maximize_button.isHidden()
    dialog.deleteLater()
